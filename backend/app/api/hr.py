"""API de Recursos humanos: Empleados, Nómina, Asistencias y Vacaciones/permisos (cada una es una app desactivable)."""
import io
from datetime import date, datetime, time
from decimal import Decimal

from fastapi import APIRouter, Depends, File, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import BankAccount, Branch, Company, CostCenter
from ..models.hr import EXPENSE_GROUPS, Attendance, Department, Employee, Holiday, Leave, PayrollRun, Payslip
from ..services import holidays as hol_svc
from ..services import payroll as svc
from ..services import payroll_reports as rep_svc
from ..services.excel import to_xlsx
from .common import parse_date, to_dict, xlsx_response

employees_router = APIRouter(prefix="/hr", tags=["Empleados"])
payroll_router = APIRouter(prefix="/payroll", tags=["Nómina"])
attendance_router = APIRouter(prefix="/attendance", tags=["Asistencias"])
leaves_router = APIRouter(prefix="/leaves", tags=["Vacaciones y permisos"])

SALARY_FIELDS = {"monthly_salary", "bank_account", "bank_name", "vacation_opening_days", "vacation_opening_date"}


def _get(ctx: Ctx, model, oid, label):
    o = ctx.db.get(model, oid) if oid else None
    if not o or o.company_id != ctx.company_id:
        raise NotFound(label)
    return o


def _emp(ctx: Ctx, eid) -> Employee:
    e = _get(ctx, Employee, eid, "Empleado")
    return ctx.check_branch(e, "Empleado") if ctx.branch_id else e


# =================================================================== EMPLEADOS
class DepartmentIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2)
    expense_group: str = "611"
    cost_center_id: int | None = None
    active: bool = True


class EmployeeIn(BaseModel):
    code: str | None = None
    full_name: str = Field(min_length=3)
    identification: str | None = None
    inss_number: str | None = None
    birth_date: date | None = None
    gender: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    job_title: str | None = None
    department_id: int | None = None
    branch_id: int | None = None
    manager_id: int | None = None
    contract_type: str = "indefinite"
    hire_date: date
    contract_end: date | None = None
    monthly_salary: Decimal = Field(ge=0)
    pay_method: str = "transfer"
    bank_name: str | None = None
    bank_account: str | None = None
    vacation_opening_days: Decimal = Decimal(0)
    vacation_opening_date: date | None = None
    notes: str | None = None


def employee_dict(ctx: Ctx, e: Employee, full=False) -> dict:
    d = to_dict(e)
    if not ctx.can("payroll.read"):
        for f in SALARY_FIELDS:
            d.pop(f, None)
    d["department_name"] = e.department.name if e.department else None
    d["years_of_service"] = round(svc.service_days(e, e.termination_date or date.today()) / 360, 2)
    if full:
        cfg = svc.config(ctx.company)
        d["vacations"] = svc.vacation_balance(ctx.db, e, cfg=cfg)
        d["leaves"] = [to_dict(l) for l in ctx.db.scalars(select(Leave).where(Leave.employee_id == e.id).order_by(Leave.date_from.desc()).limit(50))]
        if ctx.can("payroll.read"):
            d["payslips"] = [{"id": s.id, "run_id": s.run_id, "number": s.run.number, "name": s.run.name, "state": s.run.state,
                              "gross": s.gross, "net": s.net, "date": s.run.date_to}
                             for s in ctx.db.scalars(select(Payslip).join(PayrollRun).where(Payslip.employee_id == e.id,
                                                     PayrollRun.state != "cancelled").order_by(PayrollRun.date_to.desc()).limit(36))]
            if e.state == "active" and e.contract_type == "indefinite":
                d["severance_days_today"] = svc.severance_days(e, date.today(), cfg)
    return d


@employees_router.get("/departments")
def list_departments(ctx: Ctx = Depends(require("hr.read"))):
    rows = ctx.db.scalars(select(Department).where(Department.company_id == ctx.company_id).order_by(Department.code))
    counts = dict(ctx.db.execute(select(Employee.department_id, func.count()).where(Employee.company_id == ctx.company_id,
                                 Employee.state == "active").group_by(Employee.department_id)).all())
    return [to_dict(d, employees=counts.get(d.id, 0), expense_group_name=EXPENSE_GROUPS.get(d.expense_group)) for d in rows]


def _check_dept(ctx, data: DepartmentIn, did=None):
    if data.expense_group not in EXPENSE_GROUPS:
        raise BusinessError("Grupo de gasto inválido (611 administración, 621 operaciones, 631 ventas)")
    if data.cost_center_id:
        _get(ctx, CostCenter, data.cost_center_id, "Centro de costo")
    if ctx.db.scalar(select(Department.id).where(Department.company_id == ctx.company_id, Department.code == data.code, Department.id != (did or 0))):
        raise BusinessError(f"Ya existe un departamento con el código {data.code}")


@employees_router.post("/departments")
def create_department(data: DepartmentIn, ctx: Ctx = Depends(require("hr.write"))):
    _check_dept(ctx, data)
    d = Department(company_id=ctx.company_id, **data.model_dump())
    ctx.db.add(d)
    ctx.db.commit()
    return to_dict(d)


@employees_router.put("/departments/{did}")
def update_department(did: int, data: DepartmentIn, ctx: Ctx = Depends(require("hr.write"))):
    d = _get(ctx, Department, did, "Departamento")
    _check_dept(ctx, data, did)
    for k, v in data.model_dump().items():
        setattr(d, k, v)
    ctx.db.commit()
    return to_dict(d)


@employees_router.get("/employees")
def list_employees(state: str | None = "active", department_id: int | None = None, q: str | None = None,
                   ctx: Ctx = Depends(require("hr.read"))):
    s = select(Employee).where(Employee.company_id == ctx.company_id)
    if state and state != "all":
        s = s.where(Employee.state == state)
    if department_id:
        s = s.where(Employee.department_id == department_id)
    if ctx.branch_id:
        s = s.where(Employee.branch_id == ctx.branch_id)
    if q:
        like = f"%{q}%"
        s = s.where(or_(Employee.full_name.ilike(like), Employee.code.ilike(like), Employee.identification.ilike(like)))
    return [employee_dict(ctx, e) for e in ctx.db.scalars(s.order_by(Employee.code))]


@employees_router.get("/employees/export")
def export_employees(ctx: Ctx = Depends(require("data.export"))):
    ctx.require("hr.read")
    cols = [("code", "Código"), ("full_name", "Nombre"), ("identification", "Cédula"), ("inss_number", "No. INSS"), ("job_title", "Cargo"),
            ("department_name", "Departamento"), ("hire_date", "Ingreso"), ("contract_type", "Contrato"), ("email", "Correo"),
            ("phone", "Teléfono"), ("state", "Estado")]
    if ctx.can("payroll.read"):
        cols.append(("monthly_salary", "Salario mensual"))
    rows = list_employees(state="all", ctx=ctx)
    return xlsx_response(to_xlsx("Empleados", cols, rows, ctx.company.name), "empleados.xlsx")


@employees_router.post("/employees/import")
def import_employees(file: UploadFile = File(...), ctx: Ctx = Depends(require("data.import"))):
    """Importa o actualiza empleados (por código) desde Excel con las columnas de la exportación."""
    ctx.require("hr.write")
    ws = load_workbook(io.BytesIO(file.file.read()), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    labels = {"código": "code", "nombre": "full_name", "cédula": "identification", "no. inss": "inss_number", "cargo": "job_title",
              "departamento": "department", "ingreso": "hire_date", "correo": "email", "teléfono": "phone", "salario mensual": "monthly_salary"}
    hrow = next((i for i, r in enumerate(rows[:10]) if r and any(str(c or "").strip().lower() == "nombre" for c in r)), None)
    if hrow is None:
        raise BusinessError("No se encontró la fila de encabezados (debe incluir 'Nombre')")
    cols = [labels.get(str(c or "").strip().lower()) for c in rows[hrow]]
    depts = {d.name.lower(): d.id for d in ctx.db.scalars(select(Department).where(Department.company_id == ctx.company_id))}
    created = updated = 0
    errors = []
    for n, r in enumerate(rows[hrow + 1:], hrow + 2):
        rec = {k: v for k, v in zip(cols, r) if k and v not in (None, "")}
        if not rec.get("full_name"):
            continue
        try:
            hire = rec.get("hire_date")
            hire = hire.date() if isinstance(hire, datetime) else (parse_date(str(hire)) if hire else date.today())
            e = ctx.db.scalar(select(Employee).where(Employee.company_id == ctx.company_id, Employee.code == str(rec.get("code") or "")))
            if e is None:
                e = Employee(company_id=ctx.company_id, code=str(rec.get("code") or _next_code(ctx)), hire_date=hire)
                ctx.db.add(e)
                created += 1
            else:
                updated += 1
            for k in ("full_name", "identification", "inss_number", "job_title", "email", "phone"):
                if k in rec:
                    setattr(e, k, str(rec[k]).strip())
            if "monthly_salary" in rec:
                if not ctx.can("payroll.write"):
                    raise BusinessError("Su rol no puede modificar salarios")
                e.monthly_salary = money(rec["monthly_salary"])
            if rec.get("department"):
                e.department_id = depts.get(str(rec["department"]).strip().lower())
            e.hire_date = hire
            ctx.db.flush()
            svc.ensure_partner(ctx.db, e)
        except Exception as ex:  # noqa
            errors.append(f"Fila {n}: {getattr(ex, 'message', ex)}")
    if errors:
        ctx.db.rollback()
        return {"ok": False, "errors": errors}
    ctx.db.commit()
    return {"ok": True, "created": created, "updated": updated}


@employees_router.get("/employees/{eid}")
def get_employee(eid: int, ctx: Ctx = Depends(require("hr.read"))):
    return employee_dict(ctx, _emp(ctx, eid), True)


def _next_code(ctx: Ctx) -> str:
    n = (ctx.db.scalar(select(func.count()).select_from(Employee).where(Employee.company_id == ctx.company_id)) or 0) + 1
    while ctx.db.scalar(select(Employee.id).where(Employee.company_id == ctx.company_id, Employee.code == f"E{n:04d}")):
        n += 1
    return f"E{n:04d}"


def _apply_employee(ctx: Ctx, e: Employee, data: EmployeeIn):
    if data.contract_type not in ("indefinite", "fixed_term", "service"):
        raise BusinessError("Tipo de contrato inválido")
    if data.contract_type == "fixed_term" and not data.contract_end:
        raise BusinessError("Indique la fecha de fin del contrato por tiempo determinado")
    if data.department_id:
        _get(ctx, Department, data.department_id, "Departamento")
    if data.branch_id:
        _get(ctx, Branch, data.branch_id, "Sucursal")
    if ctx.branch_id and data.branch_id != ctx.branch_id:
        raise BusinessError("Su usuario solo puede registrar empleados de su sucursal")
    if data.manager_id and (data.manager_id == e.id or _get(ctx, Employee, data.manager_id, "Jefe inmediato") is None):
        raise BusinessError("Jefe inmediato inválido")
    if data.identification:
        dup = ctx.db.scalar(select(Employee).where(Employee.company_id == ctx.company_id, Employee.identification == data.identification.strip(),
                                                   Employee.id != (e.id or 0)))
        if dup:
            raise BusinessError(f"La cédula ya está registrada para {dup.full_name}")
    vals = data.model_dump()
    vals["code"] = (vals.get("code") or "").strip() or e.code or _next_code(ctx)
    if ctx.db.scalar(select(Employee.id).where(Employee.company_id == ctx.company_id, Employee.code == vals["code"], Employee.id != (e.id or 0))):
        raise BusinessError(f"Ya existe un empleado con el código {vals['code']}")
    can_salary = ctx.can("payroll.write")
    for k, v in vals.items():
        if k in SALARY_FIELDS and not can_salary:
            if e.id is None and k == "monthly_salary" and v:
                raise BusinessError("Su rol no puede asignar salarios (requiere permiso de nómina)")
            continue
        setattr(e, k, v)


@employees_router.post("/employees")
def create_employee(data: EmployeeIn, ctx: Ctx = Depends(require("hr.write"))):
    e = Employee(company_id=ctx.company_id, hire_date=data.hire_date)
    _apply_employee(ctx, e, data)
    ctx.db.add(e)
    ctx.db.flush()
    svc.ensure_partner(ctx.db, e)
    ctx.db.commit()
    return employee_dict(ctx, e, True)


@employees_router.put("/employees/{eid}")
def update_employee(eid: int, data: EmployeeIn, ctx: Ctx = Depends(require("hr.write"))):
    e = _emp(ctx, eid)
    _apply_employee(ctx, e, data)
    ctx.db.flush()
    svc.ensure_partner(ctx.db, e)
    ctx.db.commit()
    return employee_dict(ctx, e, True)


@employees_router.get("/summary")
def hr_summary(ctx: Ctx = Depends(require("hr.read"))):
    cid = ctx.company_id
    active = ctx.db.scalar(select(func.count()).select_from(Employee).where(Employee.company_id == cid, Employee.state == "active")) or 0
    pending = ctx.db.scalar(select(func.count()).select_from(Leave).where(Leave.company_id == cid, Leave.state == "pending")) or 0
    today = date.today()
    away = ctx.db.scalar(select(func.count()).select_from(Leave).where(Leave.company_id == cid, Leave.state == "approved",
                                                                       Leave.date_from <= today, Leave.date_to >= today)) or 0
    out = {"active": active, "pending_leaves": pending, "on_leave_today": away}
    if ctx.can("payroll.read"):
        out["by_department"] = svc.employees_dept_summary(ctx.db, cid)
        out["monthly_salaries"] = money(ctx.db.scalar(select(func.coalesce(func.sum(Employee.monthly_salary), 0)).where(
            Employee.company_id == cid, Employee.state == "active")))
        last = ctx.db.scalar(select(PayrollRun).where(PayrollRun.company_id == cid, PayrollRun.run_type.in_(svc.PERIODIC),
                                                      PayrollRun.state.in_(("posted", "paid"))).order_by(PayrollRun.date_to.desc()))
        if last:
            out["last_run"] = {"id": last.id, "name": last.name, **_totals(last)}
    return out


# =================================================================== NÓMINA
class RunIn(BaseModel):
    run_type: str = "monthly"
    year: int = Field(ge=2000, le=2100)
    month: int = Field(1, ge=1, le=12)
    period: int | None = Field(None, ge=1, le=2)  # quincena (solo planilla quincenal)
    payment_date: date | None = None
    employee_id: int | None = None
    termination_date: date | None = None
    termination_reason: str | None = None
    branch_id: int | None = None
    notes: str | None = None


class SlipIn(BaseModel):
    overtime_hours: Decimal = Field(Decimal(0), ge=0, le=400)
    commissions: Decimal = Field(Decimal(0), ge=0)
    bonuses: Decimal = Field(Decimal(0), ge=0)
    other_deductions: Decimal = Field(Decimal(0), ge=0)


TOTAL_FIELDS = ("salary", "overtime_pay", "holiday_pay", "commissions", "bonuses", "vacation_pay", "aguinaldo", "severance", "gross", "inss_employee",
                "ir", "other_deductions", "net", "inss_employer", "inatec", "prov_vacation", "prov_aguinaldo", "prov_severance")


def _totals(run: PayrollRun) -> dict:
    t = {k: money(sum((D(getattr(s, k)) for s in run.slips), ZERO)) for k in TOTAL_FIELDS}
    t["employer_cost"] = money(t["gross"] + t["inss_employer"] + t["inatec"] + t["prov_vacation"] + t["prov_aguinaldo"] + t["prov_severance"])
    t["employees"] = len(run.slips)
    return t


def slip_dict(s: Payslip) -> dict:
    e = s.employee
    return to_dict(s, employee_code=e.code, employee_name=e.full_name, job_title=e.job_title, identification=e.identification,
                   inss_number=e.inss_number, department_name=e.department.name if e.department else None)


def run_dict(run: PayrollRun, full=False) -> dict:
    d = to_dict(run, type_label=svc.RUN_TYPES[run.run_type], **_totals(run))
    if full:
        d["slips"] = [slip_dict(s) for s in run.slips]
    return d


def _run(ctx: Ctx, rid) -> PayrollRun:
    r = _get(ctx, PayrollRun, rid, "Planilla")
    if ctx.branch_id and r.branch_id not in (None, ctx.branch_id):
        raise BusinessError("Planilla de otra sucursal", "forbidden", 403)
    return r


@payroll_router.get("/config")
def get_config(ctx: Ctx = Depends(require("payroll.read"))):
    cfg = svc.config(ctx.company)
    return {**cfg, "employer_rate_applied": svc.employer_rate(ctx.db, ctx.company, cfg), "run_types": svc.RUN_TYPES,
            "termination_reasons": svc.TERMINATION_REASONS, "expense_groups": EXPENSE_GROUPS}


@payroll_router.put("/config")
def update_config(data: dict, ctx: Ctx = Depends(require("payroll.post"))):
    ctx.require("settings.manage")
    cur = svc.config(ctx.company)
    allowed = set(svc.DEFAULTS) - {"legal_note"}
    new = {k: v for k, v in data.items() if k in allowed}
    merged = {**cur, **new, "accounts": {**cur["accounts"], **(new.get("accounts") or {})}}
    svc.validate_config(merged)
    for key in merged["accounts"].values():
        svc._acc(ctx.db, ctx.company_id, key)
    s = dict(ctx.company.settings or {})
    s["payroll"] = {k: merged[k] for k in allowed}
    ctx.company.settings = s
    ctx.db.commit()
    return get_config(ctx)


@payroll_router.get("/runs")
def list_runs(year: int | None = None, ctx: Ctx = Depends(require("payroll.read"))):
    s = select(PayrollRun).where(PayrollRun.company_id == ctx.company_id)
    if year:
        s = s.where(PayrollRun.year == year)
    if ctx.branch_id:
        s = s.where(or_(PayrollRun.branch_id.is_(None), PayrollRun.branch_id == ctx.branch_id))
    return [run_dict(r) for r in ctx.db.scalars(s.order_by(PayrollRun.date_to.desc(), PayrollRun.id.desc()))]


@payroll_router.post("/runs")
def create_run(data: RunIn, ctx: Ctx = Depends(require("payroll.write"))):
    if data.employee_id:
        _emp(ctx, data.employee_id)
    run = svc.create_run(ctx.db, ctx.company, user_id=ctx.user.id, branch_id=ctx.scope(data.branch_id),
                         **data.model_dump(exclude={"branch_id"}))
    ctx.db.commit()
    return run_dict(run, True)


@payroll_router.get("/runs/{rid}")
def get_run(rid: int, ctx: Ctx = Depends(require("payroll.read"))):
    return run_dict(_run(ctx, rid), True)


@payroll_router.post("/runs/{rid}/compute")
def compute_run(rid: int, ctx: Ctx = Depends(require("payroll.write"))):
    run = svc.compute_run(ctx.db, ctx.company, _run(ctx, rid))
    ctx.db.commit()
    return run_dict(run, True)


@payroll_router.put("/slips/{sid}")
def update_slip(sid: int, data: SlipIn, ctx: Ctx = Depends(require("payroll.write"))):
    s = _get(ctx, Payslip, sid, "Colilla")
    run = _run(ctx, s.run_id)
    if run.state != "draft":
        raise BusinessError("La planilla ya fue contabilizada; no se puede modificar")
    for k, v in data.model_dump().items():
        setattr(s, k, money(v))
    svc.compute_run(ctx.db, ctx.company, run)
    ctx.db.commit()
    return run_dict(run, True)


@payroll_router.get("/slips/{sid}")
def get_slip(sid: int, ctx: Ctx = Depends(require("payroll.read"))):
    s = _get(ctx, Payslip, sid, "Colilla")
    run = _run(ctx, s.run_id)
    c: Company = ctx.company
    return {**slip_dict(s), "run": to_dict(run, type_label=svc.RUN_TYPES[run.run_type]),
            "company": {"name": c.name, "legal_name": c.legal_name, "ruc": c.ruc, "address": c.address}}


@payroll_router.post("/runs/{rid}/post")
def post_run(rid: int, ctx: Ctx = Depends(require("payroll.post"))):
    ctx.require("entries.post")
    run = _run(ctx, rid)
    e = svc.post_run(ctx.db, ctx.company, run, ctx.user.id)
    ctx.db.commit()
    return {**run_dict(run, True), "entry_number": e.number}


@payroll_router.post("/runs/{rid}/pay")
def pay_run(rid: int, data: dict, ctx: Ctx = Depends(require("payroll.post"))):
    ctx.require("payments.write")
    run = _run(ctx, rid)
    e = svc.pay_run(ctx.db, ctx.company, run, data.get("bank_account_id"), parse_date(data.get("date")), ctx.user.id)
    ctx.db.commit()
    return {**run_dict(run), "entry_number": e.number}


@payroll_router.post("/runs/{rid}/cancel")
def cancel_run(rid: int, data: dict | None = None, ctx: Ctx = Depends(require("payroll.post"))):
    run = _run(ctx, rid)
    if run.state == "posted":
        ctx.require("entries.reverse")
    svc.cancel_run(ctx.db, run, (data or {}).get("reason", ""), ctx.user.id)
    ctx.db.commit()
    return run_dict(run)


@payroll_router.get("/runs/{rid}/export")
def export_run(rid: int, ctx: Ctx = Depends(require("payroll.read"))):
    ctx.require("data.export")
    run = _run(ctx, rid)
    cols = [("employee_code", "Código"), ("employee_name", "Empleado"), ("identification", "Cédula"), ("inss_number", "No. INSS"),
            ("department_name", "Departamento"), ("days_worked", "Días"), ("salary", "Salario"), ("overtime_hours", "Horas extra"),
            ("overtime_pay", "Pago horas extra"), ("holiday_hours", "Horas en feriado"), ("holiday_pay", "Pago feriados"), ("commissions", "Comisiones"), ("bonuses", "Bonificaciones"),
            ("vacation_pay", "Vacaciones"), ("aguinaldo", "Aguinaldo"), ("severance", "Indemnización"), ("gross", "Total devengado"),
            ("inss_employee", "INSS laboral"), ("ir", "IR"), ("other_deductions", "Otras deducciones"), ("net", "Neto a recibir"),
            ("inss_employer", "INSS patronal"), ("inatec", "INATEC")]
    rows = [slip_dict(s) for s in run.slips]
    rows.append({"employee_name": "TOTALES", "_bold": True, **_totals(run)})
    for r in rows:
        for k, v in list(r.items()):
            if isinstance(v, Decimal):
                r[k] = float(v)
    return xlsx_response(to_xlsx(run.name, cols, rows, ctx.company.name, f"{run.number} · {run.date_from:%d/%m/%Y} al {run.date_to:%d/%m/%Y}",
                                 "Planilla"), f"planilla-{run.number.replace('/', '-')}.xlsx")


@payroll_router.get("/employees/{eid}/settlement-preview")
def settlement_preview(eid: int, reason: str, date_: str | None = None, ctx: Ctx = Depends(require("payroll.read"))):
    """Estimación de liquidación sin guardar nada (vacaciones, aguinaldo proporcional e indemnización)."""
    e = _emp(ctx, eid)
    end = parse_date(date_, date.today())
    cfg = svc.config(ctx.company)
    daily = D(e.monthly_salary) / 30
    vb = svc.vacation_balance(ctx.db, e, end, cfg)
    sev = svc.severance_days(e, end, cfg) if reason in svc.SEVERANCE_REASONS and e.contract_type == "indefinite" else ZERO
    ag_start = date(end.year if end.month == 12 else end.year - 1, 12, 1)
    ag_days = svc.days360(max(ag_start, e.hire_date), end)
    return {"vacation_days": vb["balance"], "vacation_pay": money(daily * max(ZERO, vb["balance"])), "aguinaldo_days": ag_days,
            "aguinaldo": money(D(e.monthly_salary) * ag_days / 360), "severance_days": sev, "severance": money(daily * sev)}


# =================================================================== ASISTENCIAS
class AttendanceIn(BaseModel):
    employee_id: int
    date: date
    check_in: time | None = None
    check_out: time | None = None
    status: str = "present"
    overtime_hours: Decimal | None = Field(None, ge=0, le=12)
    notes: str | None = None


def _att_dict(a: Attendance, names: dict) -> dict:
    return to_dict(a, employee_name=names.get(a.employee_id))


@attendance_router.get("")
def list_attendance(date_from: str | None = None, date_to: str | None = None, employee_id: int | None = None,
                    ctx: Ctx = Depends(require("hr.read"))):
    d2 = parse_date(date_to, date.today())
    d1 = parse_date(date_from, d2.replace(day=1))
    s = select(Attendance).where(Attendance.company_id == ctx.company_id, Attendance.date >= d1, Attendance.date <= d2)
    if employee_id:
        s = s.where(Attendance.employee_id == employee_id)
    if ctx.branch_id:
        s = s.where(Attendance.employee_id.in_(select(Employee.id).where(Employee.branch_id == ctx.branch_id)))
    names = dict(ctx.db.execute(select(Employee.id, Employee.full_name).where(Employee.company_id == ctx.company_id)).all())
    # Integración con Vacaciones y permisos: cada marcación indica si el día está cubierto por una ausencia aprobada
    leaves = ctx.db.scalars(select(Leave).where(Leave.company_id == ctx.company_id, Leave.state == "approved",
                                                Leave.date_from <= d2, Leave.date_to >= d1)).all()
    out = []
    for a in ctx.db.scalars(s.order_by(Attendance.date.desc(), Attendance.employee_id)):
        d = _att_dict(a, names)
        lv = next((l for l in leaves if l.employee_id == a.employee_id and l.date_from <= a.date <= l.date_to), None)
        d["leave_label"] = svc.LEAVE_TYPES.get(lv.leave_type, lv.leave_type) if lv else None
        out.append(d)
    return out


def _save_attendance(ctx: Ctx, data: AttendanceIn) -> Attendance:
    e = _emp(ctx, data.employee_id)
    if data.status not in ("present", "absent", "late"):
        raise BusinessError("Estado de asistencia inválido")
    if data.date > date.today():
        raise BusinessError("No se pueden registrar asistencias futuras")
    if data.date < e.hire_date or (e.termination_date and data.date > e.termination_date):
        raise BusinessError(f"{e.full_name} no estaba contratado(a) en esa fecha")
    locked = ctx.db.scalar(select(PayrollRun.number).join(Payslip).where(
        Payslip.employee_id == e.id, PayrollRun.run_type.in_(svc.PERIODIC), PayrollRun.state.in_(("posted", "paid")),
        PayrollRun.date_from <= data.date, PayrollRun.date_to >= data.date))
    if locked:
        raise BusinessError(f"Ese día ya se pagó en la planilla {locked}; no se puede modificar la asistencia")
    if data.status != "absent":
        lv = ctx.db.scalar(select(Leave).where(Leave.employee_id == e.id, Leave.state == "approved", Leave.leave_type != "paid",
                                               Leave.date_from <= data.date, Leave.date_to >= data.date))
        if lv:
            raise BusinessError(f"{e.full_name} tiene {svc.LEAVE_TYPES.get(lv.leave_type, lv.leave_type).lower()} aprobada(s) ese día "
                                f"({lv.date_from:%d/%m/%Y} al {lv.date_to:%d/%m/%Y}); cancele la ausencia antes de registrar asistencia")
    cfg = svc.config(ctx.company)
    worked, ot = svc.compute_attendance(data.check_in, data.check_out, cfg["hours_per_day"], cfg.get("break_hours", 1))
    if data.overtime_hours is not None:
        ot = money(data.overtime_hours)
    a = ctx.db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.date == data.date))
    if not a:
        a = Attendance(company_id=ctx.company_id, employee_id=e.id, date=data.date)
        ctx.db.add(a)
    a.check_in, a.check_out, a.status, a.notes = data.check_in, data.check_out, data.status, data.notes
    a.worked_hours, a.overtime_hours = (ZERO, ZERO) if data.status == "absent" else (worked, ot)
    ctx.db.flush()
    return a


@attendance_router.post("")
def save_attendance(data: AttendanceIn, ctx: Ctx = Depends(require("attendance.write"))):
    a = _save_attendance(ctx, data)
    ctx.db.commit()
    return to_dict(a)


@attendance_router.delete("/{aid}")
def delete_attendance(aid: int, ctx: Ctx = Depends(require("attendance.write"))):
    a = _get(ctx, Attendance, aid, "Asistencia")
    _emp(ctx, a.employee_id)
    ctx.db.delete(a)
    ctx.db.commit()
    return {"ok": True}


@attendance_router.post("/import")
def import_attendance(file: UploadFile = File(...), ctx: Ctx = Depends(require("attendance.write"))):
    """Importa marcaciones (p. ej. exportadas de un reloj biométrico): columnas Código, Fecha, Entrada, Salida."""
    ws = load_workbook(io.BytesIO(file.file.read()), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hrow = next((i for i, r in enumerate(rows[:10]) if r and any(str(c or "").strip().lower() in ("código", "codigo") for c in r)), None)
    if hrow is None:
        raise BusinessError("No se encontró la fila de encabezados (Código, Fecha, Entrada, Salida)")
    idx = {str(c or "").strip().lower(): i for i, c in enumerate(rows[hrow])}
    codes = dict(ctx.db.execute(select(Employee.code, Employee.id).where(Employee.company_id == ctx.company_id)).all())

    def _t(v):
        if isinstance(v, datetime):
            return v.time()
        if isinstance(v, time) or v is None:
            return v
        return time.fromisoformat(str(v).strip()[:5].rjust(5, "0"))

    ok, errors = 0, []
    for n, r in enumerate(rows[hrow + 1:], hrow + 2):
        code = r[idx.get("código", idx.get("codigo", 0))]
        if not code:
            continue
        try:
            eid = codes.get(str(code).strip())
            if not eid:
                raise BusinessError(f"empleado {code} no existe")
            dv = r[idx["fecha"]]
            d = dv.date() if isinstance(dv, datetime) else (dv if isinstance(dv, date) else date.fromisoformat(str(dv)[:10]))
            _save_attendance(ctx, AttendanceIn(employee_id=eid, date=d, check_in=_t(r[idx["entrada"]]), check_out=_t(r[idx["salida"]])))
            ok += 1
        except Exception as ex:  # noqa
            errors.append(f"Fila {n}: {getattr(ex, 'message', ex)}")
    if errors:
        ctx.db.rollback()
        return {"ok": False, "errors": errors}
    ctx.db.commit()
    return {"ok": True, "imported": ok}


# =================================================================== VACACIONES Y PERMISOS
class LeaveIn(BaseModel):
    employee_id: int
    leave_type: str
    date_from: date
    date_to: date
    days: Decimal | None = Field(None, gt=0, le=366)
    reason: str | None = None


def _leave_dict(l: Leave) -> dict:
    return to_dict(l, employee_name=l.employee.full_name, type_label=svc.LEAVE_TYPES.get(l.leave_type, l.leave_type))


@leaves_router.get("")
def list_leaves(state: str | None = None, employee_id: int | None = None, ctx: Ctx = Depends(require("hr.read"))):
    s = select(Leave).where(Leave.company_id == ctx.company_id)
    if state:
        s = s.where(Leave.state == state)
    if employee_id:
        s = s.where(Leave.employee_id == employee_id)
    if ctx.branch_id:
        s = s.where(Leave.employee_id.in_(select(Employee.id).where(Employee.branch_id == ctx.branch_id)))
    return [_leave_dict(l) for l in ctx.db.scalars(s.order_by(Leave.date_from.desc()))]


@leaves_router.get("/balances")
def leave_balances(ctx: Ctx = Depends(require("hr.read"))):
    cfg = svc.config(ctx.company)
    s = select(Employee).where(Employee.company_id == ctx.company_id, Employee.state == "active")
    if ctx.branch_id:
        s = s.where(Employee.branch_id == ctx.branch_id)
    return [{"employee_id": e.id, "code": e.code, "employee_name": e.full_name, "hire_date": e.hire_date,
             **svc.vacation_balance(ctx.db, e, cfg=cfg)} for e in ctx.db.scalars(s.order_by(Employee.code))]


@leaves_router.post("")
def request_leave(data: LeaveIn, ctx: Ctx = Depends(require("leaves.request"))):
    e = _emp(ctx, data.employee_id)
    if data.leave_type not in svc.LEAVE_TYPES:
        raise BusinessError("Tipo de ausencia inválido")
    if data.date_to < data.date_from:
        raise BusinessError("La fecha final es anterior a la inicial")
    if e.state != "active":
        raise BusinessError("El empleado no está activo")
    overlap = ctx.db.scalar(select(Leave).where(Leave.employee_id == e.id, Leave.state.in_(("pending", "approved")),
                                                Leave.date_from <= data.date_to, Leave.date_to >= data.date_from))
    if overlap:
        raise BusinessError(f"Se cruza con otra ausencia del {overlap.date_from:%d/%m/%Y} al {overlap.date_to:%d/%m/%Y}")
    cfg = svc.config(ctx.company)
    days = money(data.days) if data.days else svc.count_leave_days(
        data.date_from, data.date_to, cfg.get("leave_count_sundays", False),
        hol_svc.holiday_dates(ctx.db, ctx.company_id, data.date_from, data.date_to))
    if days <= 0:
        raise BusinessError("El rango no contiene días laborables")
    l = Leave(company_id=ctx.company_id, employee_id=e.id, leave_type=data.leave_type, date_from=data.date_from, date_to=data.date_to,
              days=days, reason=data.reason, state="pending", requested_by=ctx.user.id)
    ctx.db.add(l)
    ctx.db.commit()
    return _leave_dict(l)


def _locked_by_payroll(ctx, l: Leave):
    if l.leave_type in ("unpaid", "sick", "maternity"):
        n = ctx.db.scalar(select(PayrollRun.number).join(Payslip).where(
            Payslip.employee_id == l.employee_id, PayrollRun.state.in_(("posted", "paid")), PayrollRun.run_type.in_(svc.PERIODIC),
            PayrollRun.date_from <= l.date_to, PayrollRun.date_to >= l.date_from))
        if n:
            raise BusinessError(f"El período ya se pagó en la planilla {n}; registre el ajuste en la próxima planilla")


@leaves_router.post("/{lid}/approve")
def approve_leave(lid: int, ctx: Ctx = Depends(require("leaves.approve"))):
    l = _get(ctx, Leave, lid, "Solicitud")
    _emp(ctx, l.employee_id)
    if l.state != "pending":
        raise BusinessError("Solo se aprueban solicitudes pendientes")
    _locked_by_payroll(ctx, l)
    if l.leave_type == "vacation":
        cfg = svc.config(ctx.company)
        bal = svc.vacation_balance(ctx.db, l.employee, l.date_to, cfg)["balance"]
        if D(l.days) > bal and not cfg.get("allow_vacation_advance"):
            raise BusinessError(f"Saldo insuficiente: {l.employee.full_name} tendrá {bal} días acumulados al {l.date_to:%d/%m/%Y}")
    l.state, l.approved_by = "approved", ctx.user.id
    # Asistencias: las faltas registradas dentro del período quedan justificadas por la ausencia aprobada
    for a in ctx.db.scalars(select(Attendance).where(Attendance.employee_id == l.employee_id, Attendance.status == "absent",
                                                     Attendance.date >= l.date_from, Attendance.date <= l.date_to)):
        a.notes = f"Justificada: {svc.LEAVE_TYPES.get(l.leave_type, l.leave_type)} aprobada"
    ctx.db.commit()
    return _leave_dict(l)


@leaves_router.post("/{lid}/reject")
def reject_leave(lid: int, ctx: Ctx = Depends(require("leaves.approve"))):
    l = _get(ctx, Leave, lid, "Solicitud")
    _emp(ctx, l.employee_id)
    if l.state != "pending":
        raise BusinessError("Solo se rechazan solicitudes pendientes")
    l.state, l.approved_by = "rejected", ctx.user.id
    ctx.db.commit()
    return _leave_dict(l)


@leaves_router.post("/{lid}/cancel")
def cancel_leave(lid: int, ctx: Ctx = Depends(require("leaves.request"))):
    l = _get(ctx, Leave, lid, "Solicitud")
    _emp(ctx, l.employee_id)
    if l.state not in ("pending", "approved"):
        raise BusinessError("La solicitud ya está cerrada")
    if l.state == "approved":
        ctx.require("leaves.approve")
        _locked_by_payroll(ctx, l)
    l.state = "cancelled"
    ctx.db.commit()
    return _leave_dict(l)



# =================================================================== FERIADOS
class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=2, max_length=160)
    scope: str = "local"
    paid: bool = True


def _holiday_dict(h: Holiday) -> dict:
    return {"id": h.id, "date": h.date, "name": h.name, "scope": h.scope, "scope_label": hol_svc.SCOPES.get(h.scope, h.scope),
            "paid": h.paid, "weekday": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"][h.date.weekday()]}


@employees_router.get("/holidays")
def list_holidays(year: int | None = None, ctx: Ctx = Depends(require("hr.read"))):
    y = year or date.today().year
    if hol_svc.ensure_year(ctx.db, ctx.company_id, y):
        ctx.db.commit()
    rows = ctx.db.scalars(select(Holiday).where(Holiday.company_id == ctx.company_id, Holiday.date >= date(y, 1, 1),
                                                Holiday.date <= date(y, 12, 31)).order_by(Holiday.date))
    return {"year": y, "items": [_holiday_dict(h) for h in rows], "scopes": hol_svc.SCOPES,
            "legal_note": "Feriados nacionales: Código del Trabajo art. 66 reformado por Ley 1272 (vigente 20/01/2026) y 30 de mayo. "
                          "Las horas laboradas en feriado se pagan como extraordinarias. Agregue los feriados locales de su municipio."}


@employees_router.post("/holidays")
def create_holiday(data: HolidayIn, ctx: Ctx = Depends(require("hr.write"))):
    h = hol_svc.save(ctx.db, ctx.company_id, data.model_dump())
    ctx.db.commit()
    return _holiday_dict(h)


@employees_router.put("/holidays/{hid}")
def update_holiday(hid: int, data: HolidayIn, ctx: Ctx = Depends(require("hr.write"))):
    h = _get(ctx, Holiday, hid, "Feriado")
    hol_svc.save(ctx.db, ctx.company_id, data.model_dump(), h)
    ctx.db.commit()
    return _holiday_dict(h)


@employees_router.delete("/holidays/{hid}")
def delete_holiday(hid: int, ctx: Ctx = Depends(require("hr.write"))):
    h = _get(ctx, Holiday, hid, "Feriado")
    ctx.db.delete(h)
    ctx.db.commit()
    return {"ok": True}


# =================================================================== REPORTES INSS (SIE) Y DGI (VET)
def _ym(year, month):
    t = date.today()
    y, m = year or t.year, month or t.month
    if not 1 <= m <= 12:
        raise BusinessError("Mes inválido")
    return y, m


@payroll_router.get("/reports/inss")
def inss_report(year: int | None = None, month: int | None = None, format: str | None = None,
                ctx: Ctx = Depends(require("payroll.read"))):
    y, m = _ym(year, month)
    d = rep_svc.inss_report(ctx.db, ctx.company, y, m)
    if format == "xlsx":
        ctx.require("data.export")
        return xlsx_response(rep_svc.inss_xlsx(ctx.company, d), f"INSS_SIE_{y}_{m:02d}.xlsx")
    return d


@payroll_router.get("/reports/vet")
def vet_report(year: int | None = None, month: int | None = None, format: str | None = None,
               ctx: Ctx = Depends(require("payroll.read"))):
    y, m = _ym(year, month)
    rows = rep_svc.ir_withholdings(ctx.db, ctx.company, y, m)
    label = f"{svc.MONTHS[m - 1]} {y}"
    if format == "xlsx":
        ctx.require("data.export")
        return xlsx_response(rep_svc.vet_xlsx(ctx.company, rows, label), f"VET_IR_salarios_{y}_{m:02d}.xlsx")
    warnings = [f"{r['partner']}: la cédula debe tener 14 caracteres para la VET (tiene {len(r['ruc'])})" for r in rows if len(r["ruc"]) != 14]
    if rows and not rows[0]["renglon"]:
        warnings.append(f"Configure el código de renglón VET para {rep_svc.VET_CODE} en DGI > Configuración")
    return {"year": y, "month": m, "period_label": label, "rows": rows, "warnings": warnings,
            "total": money(sum((r["withheld"] for r in rows), ZERO))}
