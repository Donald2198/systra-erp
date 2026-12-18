"""Nómina Nicaragua: cálculo de planillas, aguinaldo, liquidaciones, vacaciones y asientos contables automáticos.

Normativa de referencia (verificada en diciembre de 2026; todas las tasas son configurables por empresa en
Ajustes > Nómina y se guardan en cada planilla para trazabilidad):
  * INSS laboral 7% y patronal 21.5% (menos de 50 trabajadores) o 22.5% (50 o más) — Decreto 06-2019,
    Régimen integral; sin techo salarial de cotización desde esa reforma (configurable si cambia).
  * INATEC 2% sobre la planilla bruta, a cargo del empleador — Decreto 40-94.
  * IR rentas del trabajo — Ley 822 (LCT) art. 23, tarifa progresiva anual sobre salario neto de INSS:
    0–100,000 exento; 15% hasta 200,000; 20% (+15,000) hasta 350,000; 25% (+45,000) hasta 500,000;
    30% (+82,500) sobre el exceso. Ingresos variables: método de promedio acumulado (Reglamento LCT art. 19).
  * Décimo tercer mes (aguinaldo) — Código del Trabajo (Ley 185) arts. 93–97: un mes de salario por año
    (1 de diciembre al 30 de noviembre), proporcional, exento de INSS e IR hasta un mes (LCT art. 19).
  * Vacaciones — Ley 185 art. 76: 15 días por cada 6 meses (2.5 días por mes).
  * Indemnización por antigüedad — Ley 185 art. 45: un mes por cada uno de los primeros 3 años y 20 días por
    cada año a partir del cuarto, máximo 5 meses; exenta de IR hasta 5 meses (LCT art. 19).
  * Horas extra — Ley 185 art. 62: se pagan al doble.
  * Feriados nacionales — Ley 185 art. 66 (reformado por Ley 1272, 2026): descanso con goce de salario; las horas
    laboradas en feriado se pagan como extraordinarias (factor configurable, doble por defecto). No se descuentan de
    las vacaciones (services/holidays.py).
  * Planilla quincenal: cada quincena paga 15 días comerciales (medio salario); INSS e INATEC sobre lo devengado en la
    quincena; IR por promedio acumulado mensual: la 2.ª quincena liquida el IR del mes completo restando el de la 1.ª.
"""
import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..core.money import ZERO, D, money
from ..models import Account, BankAccount, Company, JournalEntry, JournalLine, Partner
from ..models.hr import Attendance, Department, Employee, Leave, PayrollRun, Payslip
from . import ledger

DEFAULTS = {
    "inss_employee": 7, "inss_employer": 21.5, "inss_employer_50plus": 22.5, "large_employer_threshold": 50,
    "inatec": 2, "inss_ceiling": 0,  # 0 = sin techo
    "ir_brackets": [[0, 100000, 0, 0], [100000, 200000, 15, 0], [200000, 350000, 20, 15000],
                    [350000, 500000, 25, 45000], [500000, None, 30, 82500]],
    "overtime_factor": 2, "holiday_factor": 2, "hours_per_day": 8, "break_hours": 1, "days_per_month": 30, "vacation_days_per_month": 2.5,
    "leave_count_sundays": False, "allow_vacation_advance": False,
    "severance_first_years": 3, "severance_days_first": 30, "severance_days_after": 20, "severance_max_days": 150,
    "aguinaldo_exempt_months": 1, "severance_exempt_months": 5,
    "provisions": True,
    "accounts": {"inss_payable": "21601000", "inatec_payable": "21602000", "vacation_payable": "21603000",
                 "aguinaldo_payable": "21604000", "severance_payable": "21605000", "salaries_payable": "21606000",
                 "ir_payable": "21502000", "employee_advances": "11203000"},
    "legal_note": "Tasas verificadas en dic-2026 (Decreto 06-2019, Decreto 40-94, Ley 822 art. 23, Ley 185 arts. 45, 62, 76, 93). "
                  "Confirme con su contador ante reformas.",
}
# Sufijos de cuenta de gasto dentro del grupo (611 administración, 621 operaciones, 631 ventas)
EXPENSE_SUFFIX = {"salary": "01", "commissions": "02", "bonuses": "04", "overtime": "05", "inss_employer": "08", "inatec": "09",
                  "aguinaldo": "11", "vacation": "12", "severance": "13"}
MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre',
          'diciembre']
RUN_TYPES = {"monthly": "Planilla mensual", "biweekly": "Planilla quincenal", "aguinaldo": "Décimo tercer mes", "settlement": "Liquidación final"}
PERIODIC = ("monthly", "biweekly")  # planillas ordinarias
LEAVE_TYPES = {"vacation": "Vacaciones", "paid": "Permiso con goce de salario", "unpaid": "Permiso sin goce de salario",
               "sick": "Subsidio por enfermedad (INSS)", "maternity": "Subsidio por maternidad"}
TERMINATION_REASONS = {"resignation": "Renuncia voluntaria", "dismissal": "Despido sin causa justificada (art. 45)",
                       "just_cause": "Despido con causa justificada (art. 48)", "mutual": "Mutuo acuerdo",
                       "contract_end": "Fin de contrato por tiempo determinado"}
SEVERANCE_REASONS = {"resignation", "dismissal", "mutual"}


def config(company: Company) -> dict:
    s = company.settings or {}
    cfg = {**DEFAULTS, **{k: v for k, v in (s.get("fiscal") or {}).items() if k in ("inss_employee", "inss_employer", "inss_employer_50plus", "inatec")}}
    cfg.update(s.get("payroll") or {})
    cfg["accounts"] = {**DEFAULTS["accounts"], **((s.get("payroll") or {}).get("accounts") or {})}
    return cfg


def validate_config(cfg: dict):
    for k in ("inss_employee", "inss_employer", "inss_employer_50plus", "inatec"):
        if not 0 <= float(cfg[k]) <= 50:
            raise BusinessError(f"Tasa inválida para {k}")
    prev = None
    for b in cfg["ir_brackets"]:
        if len(b) != 4 or (prev is not None and D(b[0]) != D(prev)):
            raise BusinessError("La tabla de IR debe tener tramos continuos [desde, hasta, %, impuesto base]")
        prev = b[1]
    if prev is not None:
        raise BusinessError("El último tramo de IR debe quedar abierto (hasta = vacío)")


# ---------------------------------------------------------------- utilidades de fechas
def days360(d1: date, d2: date) -> int:
    """Días comerciales (mes de 30 días) entre dos fechas, ambas inclusive."""
    if d2 < d1:
        return 0
    e1 = 30 if d1.day == 31 else d1.day
    e2 = 30 if d2.day == calendar.monthrange(d2.year, d2.month)[1] else min(d2.day, 30)
    return max(0, (d2.year - d1.year) * 360 + (d2.month - d1.month) * 30 + (e2 - e1) + 1)


def month_bounds(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def count_leave_days(d1: date, d2: date, count_sundays=False, holidays: set | None = None) -> Decimal:
    """Días hábiles entre dos fechas: excluye domingos (salvo configuración) y feriados."""
    n, d = 0, d1
    while d <= d2:
        if (count_sundays or d.weekday() != 6) and d not in (holidays or ()):
            n += 1
        d += timedelta(days=1)
    return Decimal(n)


def annual_ir(annual_base: Decimal, brackets) -> Decimal:
    base = D(annual_base)
    for lo, hi, rate, fixed in brackets:
        if hi is None or base <= D(hi):
            return money(D(fixed) + (base - D(lo)) * D(rate) / 100) if D(rate) else ZERO
    return ZERO


def employer_rate(db: Session, company: Company, cfg: dict) -> Decimal:
    n = db.scalar(select(func.count()).select_from(Employee).where(Employee.company_id == company.id, Employee.state == "active")) or 0
    return D(cfg["inss_employer_50plus"] if n >= int(cfg["large_employer_threshold"]) else cfg["inss_employer"])


def service_days(emp: Employee, as_of: date) -> int:
    return days360(emp.hire_date, as_of)


# ---------------------------------------------------------------- vacaciones
def vacation_balance(db: Session, emp: Employee, as_of: date | None = None, cfg: dict | None = None) -> dict:
    as_of = as_of or date.today()
    if emp.termination_date and emp.termination_date < as_of:
        as_of = emp.termination_date
    per_month = D((cfg or DEFAULTS)["vacation_days_per_month"])
    start = max(emp.hire_date, emp.vacation_opening_date) if emp.vacation_opening_date else emp.hire_date
    accrued = money(D(days360(start, as_of)) / 30 * per_month) if as_of >= start else ZERO
    taken = D(db.scalar(select(func.coalesce(func.sum(Leave.days), 0)).where(
        Leave.employee_id == emp.id, Leave.leave_type == "vacation", Leave.state == "approved",
        Leave.date_from >= (emp.vacation_opening_date or emp.hire_date))))
    paid_days = ZERO
    for sl in db.scalars(select(Payslip).join(PayrollRun).where(Payslip.employee_id == emp.id, PayrollRun.run_type == "settlement",
                                                                PayrollRun.state.in_(("posted", "paid")))):
        paid_days += D((sl.detail or {}).get("vacation_days", 0))
    opening = D(emp.vacation_opening_days)
    return {"as_of": as_of, "accrued": accrued, "opening": opening, "taken": money(taken), "paid": money(paid_days),
            "balance": money(accrued + opening - taken - paid_days)}


def severance_days(emp: Employee, end: date, cfg: dict) -> Decimal:
    """Ley 185 art. 45: 30 días por año en los primeros 3 años, 20 días por año desde el cuarto, máximo 150 días.
    Las fracciones de año se pagan proporcionalmente."""
    years = D(service_days(emp, end)) / 360
    first = min(years, D(cfg["severance_first_years"]))
    rest = max(ZERO, years - D(cfg["severance_first_years"]))
    days = first * D(cfg["severance_days_first"]) + rest * D(cfg["severance_days_after"])
    return money(min(days, D(cfg["severance_max_days"])))


# ---------------------------------------------------------------- número y planillas
def _next_number(db: Session, cid: int, year: int) -> str:
    n = db.scalar(select(func.count()).select_from(PayrollRun).where(PayrollRun.company_id == cid, PayrollRun.year == year)) or 0
    return f"NOM/{year}/{n + 1:04d}"


def create_run(db: Session, company: Company, *, run_type="monthly", year: int, month: int, payment_date: date | None = None,
               employee_id: int | None = None, termination_date: date | None = None, termination_reason: str | None = None,
               branch_id=None, user_id=None, is_demo=False, notes=None, period: int | None = None) -> PayrollRun:
    if run_type not in RUN_TYPES:
        raise BusinessError("Tipo de planilla inválido")
    if not 1 <= int(month) <= 12:
        raise BusinessError("Mes inválido")
    d1, d2 = month_bounds(year, month)
    if run_type == "biweekly":
        if period not in (1, 2):
            raise BusinessError("Indique la quincena: 1 (del 1 al 15) o 2 (del 16 al fin de mes)")
        d1, d2 = (d1, date(year, month, 15)) if period == 1 else (date(year, month, 16), d2)
    else:
        period = None
    if run_type == "aguinaldo":
        d1, d2 = date(year - 1, 12, 1), date(year, 11, 30)
        month = 12
    if run_type == "settlement":
        emp = _employee(db, company.id, employee_id)
        if emp.state != "active":
            raise BusinessError("El empleado ya fue liquidado")
        if termination_reason not in TERMINATION_REASONS:
            raise BusinessError("Indique el motivo de la terminación")
        termination_date = termination_date or date.today()
        if termination_date < emp.hire_date:
            raise BusinessError("La fecha de terminación es anterior a la contratación")
        year, month = termination_date.year, termination_date.month
        d1, d2 = month_bounds(year, month)[0], termination_date
    if run_type in PERIODIC:
        same = select(PayrollRun).where(PayrollRun.company_id == company.id, PayrollRun.run_type.in_(PERIODIC),
                                        PayrollRun.year == year, PayrollRun.month == month, PayrollRun.state != "cancelled",
                                        PayrollRun.branch_id.is_(branch_id) if branch_id is None else PayrollRun.branch_id == branch_id)
        for dup in db.scalars(same):
            if dup.run_type != run_type:
                raise BusinessError(f"El mes {month:02d}/{year} ya tiene la {RUN_TYPES[dup.run_type].lower()} {dup.number}: "
                                    "no se pueden mezclar planilla mensual y quincenal en el mismo mes")
            if dup.run_type == "monthly" or dup.period == period:
                raise BusinessError(f"Ya existe la planilla {dup.number} de {month:02d}/{year}; anúlela antes de crear otra")
            if period == 2 and dup.period == 1 and dup.state == "draft":
                raise BusinessError(f"Contabilice primero la 1.ª quincena ({dup.number}): el IR de la 2.ª se calcula sobre ella")
    cfg = config(company)
    run = PayrollRun(company_id=company.id, number=_next_number(db, company.id, year), run_type=run_type, year=year, month=month, period=period,
                     date_from=d1, date_to=d2, payment_date=payment_date or d2, branch_id=branch_id, created_by=user_id,
                     is_demo=is_demo, notes=notes, config_snapshot={k: v for k, v in cfg.items() if k != "legal_note"})
    if run_type == "settlement":
        run.name = f"Liquidación final — {emp.full_name}"
        run.config_snapshot = {**run.config_snapshot, "employee_id": emp.id, "termination_date": termination_date.isoformat(),
                               "termination_reason": termination_reason}
    elif run_type == "aguinaldo":
        run.name = f"Décimo tercer mes {year} (dic {year - 1} – nov {year})"
    elif run_type == "biweekly":
        run.name = f"Planilla {'1.ª' if period == 1 else '2.ª'} quincena de {MONTHS[month - 1]} {year}"
    else:
        run.name = f"Planilla de {MONTHS[month - 1]} {year}"
    db.add(run)
    db.flush()
    compute_run(db, company, run)
    return run


def _employee(db, cid, eid) -> Employee:
    e = db.get(Employee, eid) if eid else None
    if not e or e.company_id != cid:
        raise BusinessError("Empleado no encontrado")
    return e


def _eligible(db: Session, run: PayrollRun) -> list[Employee]:
    if run.run_type == "settlement":
        return [db.get(Employee, run.config_snapshot["employee_id"])]
    q = select(Employee).where(Employee.company_id == run.company_id, Employee.hire_date <= run.date_to)
    q = q.where((Employee.termination_date.is_(None)) | (Employee.termination_date >= run.date_from))
    if run.run_type in PERIODIC:
        # el mes de la liquidación lo paga la liquidación final
        q = q.where((Employee.termination_date.is_(None)) | (Employee.termination_date > run.date_to))
    if run.branch_id:
        q = q.where(Employee.branch_id == run.branch_id)
    return list(db.scalars(q.order_by(Employee.code)))


def compute_run(db: Session, company: Company, run: PayrollRun) -> PayrollRun:
    """(Re)calcula todas las colillas de una planilla en borrador conservando las entradas variables editadas."""
    if run.state != "draft":
        raise BusinessError("Solo se pueden recalcular planillas en borrador")
    cfg = {**DEFAULTS, **(run.config_snapshot or {})}
    rate_pat = employer_rate(db, company, cfg)
    existing = {s.employee_id: s for s in run.slips}
    keep = set()
    for emp in _eligible(db, run):
        slip = existing.get(emp.id)
        fresh = slip is None
        if fresh:
            slip = Payslip(company_id=run.company_id, employee_id=emp.id, year=run.year, is_demo=run.is_demo)
            run.slips.append(slip)
        keep.add(emp.id)
        _compute_slip(db, run, emp, slip, cfg, rate_pat, fresh)
    for eid, s in existing.items():
        if eid not in keep:
            run.slips.remove(s)
    db.flush()
    return run


def _overlap_leave_days(db, emp, d1, d2, types, cfg) -> Decimal:
    from .holidays import holiday_dates

    tot = ZERO
    hol = holiday_dates(db, emp.company_id, d1, d2)
    for lv in db.scalars(select(Leave).where(Leave.employee_id == emp.id, Leave.state == "approved", Leave.leave_type.in_(types),
                                             Leave.date_from <= d2, Leave.date_to >= d1)):
        tot += count_leave_days(max(lv.date_from, d1), min(lv.date_to, d2), cfg.get("leave_count_sundays", False), hol)
    return tot


def _prior_ir(db, emp, run) -> tuple[Decimal, Decimal, int]:
    """Base e IR ya retenidos en el año y número de meses distintos que cubren (las quincenas de un mes cuentan una vez;
    el mes de la planilla actual se cuenta aparte)."""
    q = select(Payslip, PayrollRun.month).join(PayrollRun).where(
        Payslip.employee_id == emp.id, Payslip.year == run.year, PayrollRun.state.in_(("posted", "paid")), PayrollRun.id != run.id,
        PayrollRun.run_type.in_(("monthly", "biweekly", "settlement")))
    base = tax = ZERO
    months = set()
    for s, m in db.execute(q):
        base += D(s.ir_base)
        tax += D(s.ir)
        if m != run.month:
            months.add(m)
    return base, tax, len(months)


def _compute_slip(db, run, emp: Employee, slip: Payslip, cfg, rate_pat, fresh):
    salary = D(emp.monthly_salary)
    daily = salary / 30
    hourly = daily / D(cfg["hours_per_day"])
    dept = emp.department
    slip.expense_group = dept.expense_group if dept else "611"
    slip.cost_center_id = dept.cost_center_id if dept else None
    slip.monthly_salary = salary
    for f in ("salary", "overtime_pay", "vacation_pay", "aguinaldo", "severance"):
        setattr(slip, f, ZERO)
    detail: dict = {}
    slip.holiday_hours = slip.holiday_pay = ZERO
    if run.run_type in ("monthly", "biweekly", "settlement"):
        from .holidays import holiday_dates

        start = max(run.date_from, emp.hire_date)
        days = Decimal(days360(start, run.date_to))
        full = Decimal(15) if run.run_type == "biweekly" else Decimal(30)
        if run.run_type in PERIODIC:
            days = min(days, full)
        unpaid = _overlap_leave_days(db, emp, start, run.date_to, ("unpaid",), cfg)
        subsidy = _overlap_leave_days(db, emp, start, run.date_to, ("sick", "maternity"), cfg)
        slip.unpaid_days = unpaid + subsidy
        slip.days_worked = max(ZERO, days - slip.unpaid_days)
        if run.run_type == "biweekly":
            slip.salary = money(salary / 2) if slip.days_worked >= 15 else money(daily * slip.days_worked)
        else:
            slip.salary = salary if slip.days_worked >= 30 else money(daily * slip.days_worked)
        hol = holiday_dates(db, run.company_id, start, run.date_to)
        atts = list(db.scalars(select(Attendance).where(Attendance.employee_id == emp.id, Attendance.date >= start,
                                                         Attendance.date <= run.date_to)))
        if fresh:
            slip.overtime_hours = sum((D(a.overtime_hours) for a in atts if a.date not in hol), ZERO)
        # horas laboradas en feriado (jornada y extras de ese día): se pagan como extraordinarias, además del salario
        slip.holiday_hours = sum((D(a.worked_hours) + D(a.overtime_hours) for a in atts if a.date in hol and a.status != "absent"), ZERO)
        slip.holiday_pay = money(hourly * D(slip.holiday_hours) * D(cfg.get("holiday_factor", cfg["overtime_factor"])))
        slip.overtime_pay = money(hourly * D(slip.overtime_hours) * D(cfg["overtime_factor"]))
        detail.update(daily_salary=money(daily), hourly_salary=money(hourly), subsidy_days=subsidy,
                      holidays=[h.isoformat() for h in sorted(hol)])
    if run.run_type == "settlement":
        snap = run.config_snapshot
        end = date.fromisoformat(snap["termination_date"])
        reason = snap["termination_reason"]
        vb = vacation_balance(db, emp, end, cfg)
        vac_days = max(ZERO, vb["balance"])
        slip.vacation_pay = money(daily * vac_days)
        ag_start = date(end.year if end.month == 12 else end.year - 1, 12, 1)
        ag_days = Decimal(days360(max(ag_start, emp.hire_date), end))
        slip.aguinaldo = money(salary * ag_days / 360)
        sev_days = severance_days(emp, end, cfg) if reason in SEVERANCE_REASONS and emp.contract_type == "indefinite" else ZERO
        slip.severance = money(daily * sev_days)
        detail.update(vacation_days=vac_days, aguinaldo_days=ag_days, severance_days=sev_days, termination_reason=reason,
                      termination_label=TERMINATION_REASONS[reason], service_days=service_days(emp, end))
    if run.run_type == "aguinaldo":
        start = max(run.date_from, emp.hire_date)
        end = min(run.date_to, emp.termination_date or run.date_to)
        ag_days = Decimal(days360(start, end))
        # art. 93: salario ordinario más alto de los últimos seis meses cuando es variable
        best = salary
        for s in db.scalars(select(Payslip).join(PayrollRun).where(
                Payslip.employee_id == emp.id, PayrollRun.run_type == "monthly", PayrollRun.state.in_(("posted", "paid")),
                PayrollRun.date_from >= date(run.year, 6, 1), PayrollRun.date_to <= run.date_to)):
            if s.days_worked >= 30:
                best = max(best, D(s.salary) + D(s.overtime_pay) + D(s.commissions))
        slip.days_worked = ag_days
        slip.aguinaldo = money(best * min(ag_days, Decimal(360)) / 360)
        slip.overtime_hours = ZERO
        detail.update(aguinaldo_days=ag_days, aguinaldo_salary=money(best))
    ordinary = D(slip.salary) + D(slip.overtime_pay) + D(slip.holiday_pay or 0) + D(slip.commissions) + D(slip.bonuses)
    slip.gross = money(ordinary + D(slip.vacation_pay) + D(slip.aguinaldo) + D(slip.severance))
    # INSS: salario ordinario y vacaciones; aguinaldo e indemnización no cotizan
    inss_base = ordinary + D(slip.vacation_pay)
    if D(cfg.get("inss_ceiling") or 0) > 0:
        inss_base = min(inss_base, D(cfg["inss_ceiling"]))
    slip.inss_base = money(inss_base)
    slip.inss_employee = money(inss_base * D(cfg["inss_employee"]) / 100)
    slip.inss_employer = money(inss_base * rate_pat / 100)
    slip.inatec = money(inss_base * D(cfg["inatec"]) / 100)
    # IR: aguinaldo exento hasta 1 mes; indemnización exenta hasta 5 meses
    ag_taxable = max(ZERO, D(slip.aguinaldo) - salary * D(cfg["aguinaldo_exempt_months"]))
    sev_taxable = max(ZERO, D(slip.severance) - salary * D(cfg["severance_exempt_months"]))
    slip.ir_base = money(inss_base - D(slip.inss_employee) + ag_taxable + sev_taxable)
    if run.run_type == "aguinaldo":
        slip.ir = money(annual_ir(slip.ir_base * 12, cfg["ir_brackets"]) / 12) if slip.ir_base > 0 else ZERO
        detail["ir_method"] = "Parte gravable del aguinaldo (exceso de un mes de salario)"
    else:
        pbase, ptax, months = _prior_ir(db, emp, run)
        n = months + 1
        first_half = run.run_type == "biweekly" and run.period == 1
        cur = D(slip.ir_base) * (2 if first_half else 1)  # 1.ª quincena: se proyecta el mes completo
        projected = (pbase + cur) / n * 12
        due = annual_ir(projected, cfg["ir_brackets"]) / 12 * n
        slip.ir = money(max(ZERO, (due - ptax) / 2 if first_half else due - ptax))
        detail.update(ir_method="Promedio acumulado (Reglamento LCT art. 19)", ir_months=n, ir_projected_annual=money(projected),
                      ir_prior=money(ptax))
    slip.net = money(D(slip.gross) - D(slip.inss_employee) - D(slip.ir) - D(slip.other_deductions))
    if slip.net < 0:
        raise BusinessError(f"El neto de {emp.full_name} queda negativo; revise las deducciones")
    # Provisiones mensuales de prestaciones (8.33% vacaciones y aguinaldo; indemnización según antigüedad)
    slip.prov_vacation = slip.prov_aguinaldo = slip.prov_severance = ZERO
    if run.run_type in PERIODIC and cfg.get("provisions", True):
        base = D(slip.salary) + D(slip.overtime_pay) + D(slip.holiday_pay or 0) + D(slip.commissions)
        slip.prov_vacation = money(base * D(cfg["vacation_days_per_month"]) / 30)
        slip.prov_aguinaldo = money(base / 12)
        years = D(service_days(emp, run.date_to)) / 360
        if years < D(cfg["severance_first_years"]):
            slip.prov_severance = money(base * D(cfg["severance_days_first"]) / 360)
        elif severance_days(emp, run.date_to, cfg) < D(cfg["severance_max_days"]):
            slip.prov_severance = money(base * D(cfg["severance_days_after"]) / 360)
    detail["employer_rate"] = rate_pat
    slip.detail = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in detail.items()}


# ---------------------------------------------------------------- contabilización
def _acc(db, cid, code) -> int:
    a = db.scalar(select(Account).where(Account.company_id == cid, Account.code == code))
    if not a or a.is_group:
        raise BusinessError(f"La cuenta {code} no existe o es de grupo; revise la configuración de nómina")
    return a.id


def _liability_balance(db, cid, account_id, up_to: date) -> Decimal:
    dr, cr = db.execute(select(func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
                        .where(JournalLine.company_id == cid, JournalLine.account_id == account_id, JournalLine.posted.is_(True),
                               JournalLine.date <= up_to)).one()
    return money(D(cr) - D(dr))


def journal_lines(db: Session, run: PayrollRun) -> list[dict]:
    cid = run.company_id
    cfg = {**DEFAULTS, **(run.config_snapshot or {})}
    accs = cfg["accounts"]
    exp = defaultdict(Decimal)  # (grupo, concepto, centro) -> monto
    tot = defaultdict(Decimal)
    for s in run.slips:
        g, cc = s.expense_group, s.cost_center_id
        for concept, val in (("salary", s.salary), ("overtime", D(s.overtime_pay) + D(s.holiday_pay or 0)), ("commissions", s.commissions), ("bonuses", s.bonuses),
                             ("inss_employer", s.inss_employer), ("inatec", s.inatec), ("vacation", s.prov_vacation),
                             ("aguinaldo", s.prov_aguinaldo), ("severance", s.prov_severance)):
            exp[(g, concept, cc)] += D(val)
        for k in ("inss_employee", "inss_employer", "inatec", "ir", "net", "other_deductions", "prov_vacation", "prov_aguinaldo",
                  "prov_severance", "vacation_pay", "aguinaldo", "severance"):
            tot[k] += D(getattr(s, k))
        for k in ("vacation_pay", "aguinaldo", "severance"):
            tot[(k, g, cc)] += D(getattr(s, k))
    labels = {"salary": "Salarios", "overtime": "Horas extra y feriados laborados", "commissions": "Comisiones", "bonuses": "Bonificaciones",
              "inss_employer": "INSS patronal", "inatec": "INATEC 2%", "vacation": "Provisión vacaciones",
              "aguinaldo": "Provisión aguinaldo", "severance": "Provisión indemnización"}
    lines = []
    for (g, concept, cc), amt in sorted(exp.items(), key=lambda x: (x[0][0], x[0][1], x[0][2] or 0)):
        if amt > 0:
            lines.append({"account_id": _acc(db, cid, f"{g}{EXPENSE_SUFFIX[concept]}000"), "debit": money(amt), "cost_center_id": cc,
                          "description": labels[concept]})
    # Prestaciones pagadas (aguinaldo, vacaciones, indemnización): se cargan al pasivo provisionado y el exceso al gasto
    for key, liab, concept in (("vacation_pay", "vacation_payable", "vacation"), ("aguinaldo", "aguinaldo_payable", "aguinaldo"),
                               ("severance", "severance_payable", "severance")):
        total = money(tot[key])
        if total <= 0:
            continue
        liab_id = _acc(db, cid, accs[liab])
        available = max(ZERO, _liability_balance(db, cid, liab_id, run.payment_date)) if cfg.get("provisions", True) else ZERO
        use = min(total, available)
        if use > 0:
            lines.append({"account_id": liab_id, "debit": use, "description": f"Pago {labels[concept].lower().replace('provisión ', '')} (provisión)"})
        rest = total - use
        if rest > 0:
            groups = [(k[1], k[2], v) for k, v in tot.items() if isinstance(k, tuple) and k[0] == key and v > 0]
            gsum = sum((v for *_, v in groups), ZERO)
            acc_rest = ZERO
            for i, (g, cc, v) in enumerate(groups):
                part = rest - acc_rest if i == len(groups) - 1 else money(rest * v / gsum)
                acc_rest += part
                lines.append({"account_id": _acc(db, cid, f"{g}{EXPENSE_SUFFIX[concept]}000"), "debit": part, "cost_center_id": cc,
                              "description": f"{labels[concept].replace('Provisión ', '').capitalize()} no provisionado"})
    credits = [("inss_payable", tot["inss_employee"] + tot["inss_employer"], "INSS laboral y patronal por pagar"),
               ("inatec_payable", tot["inatec"], "INATEC por pagar"), ("ir_payable", tot["ir"], "IR rentas del trabajo retenido"),
               ("employee_advances", tot["other_deductions"], "Deducciones: adelantos y préstamos a empleados"),
               ("vacation_payable", tot["prov_vacation"], "Provisión vacaciones"), ("aguinaldo_payable", tot["prov_aguinaldo"], "Provisión aguinaldo"),
               ("severance_payable", tot["prov_severance"], "Provisión indemnización")]
    for key, amt, desc in credits:
        if money(amt) > 0:
            lines.append({"account_id": _acc(db, cid, accs[key]), "credit": money(amt), "description": desc})
    sal = _acc(db, cid, accs["salaries_payable"])
    for s in run.slips:
        if D(s.net) > 0:
            lines.append({"account_id": sal, "credit": money(s.net), "partner_id": s.employee.partner_id,
                          "description": f"Neto a pagar {s.employee.full_name}"})
    return lines


def post_run(db: Session, company: Company, run: PayrollRun, user_id=None) -> JournalEntry:
    if run.state != "draft":
        raise BusinessError("La planilla ya fue contabilizada o anulada")
    if not run.slips:
        raise BusinessError("La planilla no tiene empleados")
    compute_run(db, company, run)
    lines = journal_lines(db, run)
    e = ledger.create_and_post(db, company.id, date_=run.payment_date if run.run_type not in PERIODIC else run.date_to,
                               description=f"{run.name} ({run.number})", lines=lines, journal_type="payroll", reference=run.number,
                               branch_id=run.branch_id, origin="payroll", origin_model="PayrollRun", origin_id=run.id,
                               is_demo=run.is_demo, user_id=user_id)
    run.entry_id = e.id
    run.state = "posted"
    if run.run_type == "settlement":
        snap = run.config_snapshot
        emp = db.get(Employee, snap["employee_id"])
        emp.state = "terminated"
        emp.termination_date = date.fromisoformat(snap["termination_date"])
        emp.termination_reason = snap["termination_reason"]
        if emp.partner_id:
            p = db.get(Partner, emp.partner_id)
            if p:
                p.active = False
    db.flush()
    return e


def pay_run(db: Session, company: Company, run: PayrollRun, bank_account_id: int, d: date | None = None, user_id=None) -> JournalEntry:
    if run.state != "posted":
        raise BusinessError("Solo se pagan planillas contabilizadas y pendientes de pago")
    bank = db.get(BankAccount, bank_account_id) if bank_account_id else None
    if not bank or bank.company_id != company.id:
        raise BusinessError("Seleccione la cuenta de caja o banco desde donde se paga")
    if bank.currency_code != "NIO":
        raise BusinessError("La planilla se paga desde una cuenta en córdobas")
    cfg = {**DEFAULTS, **(run.config_snapshot or {})}
    net = money(sum((D(s.net) for s in run.slips), ZERO))
    liab = _acc(db, company.id, cfg["accounts"]["salaries_payable"])
    lines = []
    for s in run.slips:
        if D(s.net) > 0:
            lines.append({"account_id": liab, "debit": money(s.net), "partner_id": s.employee.partner_id,
                          "description": f"Pago neto {s.employee.full_name}"})
    lines.append({"account_id": bank.account_id, "credit": net, "description": f"Pago {run.name}"})
    e = ledger.create_and_post(db, company.id, date_=d or run.payment_date, description=f"Pago de {run.name} ({run.number})", lines=lines,
                               journal_type="bank" if bank.kind == "bank" else "cash", journal_id=bank.journal_id, reference=run.number,
                               origin="payroll_payment", origin_model="PayrollRun", origin_id=run.id, is_demo=run.is_demo, user_id=user_id)
    run.payment_entry_id = e.id
    run.bank_account_id = bank.id
    run.state = "paid"
    db.flush()
    return e


def cancel_run(db: Session, run: PayrollRun, reason: str = "", user_id=None):
    if run.state == "cancelled":
        raise BusinessError("La planilla ya está anulada")
    if run.state == "paid":
        raise BusinessError("La planilla ya fue pagada: revierta primero el asiento de pago desde Contabilidad")
    if run.state == "posted":
        later = db.scalar(select(PayrollRun).where(PayrollRun.company_id == run.company_id, PayrollRun.id != run.id,
                                                   PayrollRun.state.in_(("posted", "paid")), PayrollRun.year == run.year,
                                                   PayrollRun.date_from > run.date_from, PayrollRun.run_type != "aguinaldo"))
        if later:
            raise BusinessError(f"Hay planillas posteriores contabilizadas ({later.number}); el IR acumulado dependería de esta")
        ledger.reverse_entry(db, db.get(JournalEntry, run.entry_id), reason=reason or f"Anulación de {run.number}", user_id=user_id)
        if run.run_type == "settlement":
            emp = db.get(Employee, run.config_snapshot["employee_id"])
            emp.state, emp.termination_date, emp.termination_reason = "active", None, None
            if emp.partner_id and db.get(Partner, emp.partner_id):
                db.get(Partner, emp.partner_id).active = True
    run.state = "cancelled"
    db.flush()


# ---------------------------------------------------------------- empleados ↔ terceros
def ensure_partner(db: Session, emp: Employee) -> Partner:
    p = db.get(Partner, emp.partner_id) if emp.partner_id else None
    if not p:
        code = emp.code
        if db.scalar(select(Partner).where(Partner.company_id == emp.company_id, Partner.code == code)):
            code = f"EMP-{emp.code}"[:20]
        p = Partner(company_id=emp.company_id, code=code, name=emp.full_name, person_type="natural", is_employee=True, is_demo=emp.is_demo)
        db.add(p)
        db.flush()
        emp.partner_id = p.id
    p.name, p.ruc, p.email, p.phone, p.address = emp.full_name, emp.identification, emp.email, emp.phone, emp.address
    p.job_title, p.monthly_salary, p.is_employee = emp.job_title, emp.monthly_salary, True
    db.flush()
    return p


def compute_attendance(check_in, check_out, hours_per_day, break_hours=1) -> tuple[Decimal, Decimal]:
    """Horas trabajadas (descontando el almuerzo en jornadas de más de 5 horas) y horas extra en bloques de media hora."""
    if not check_in or not check_out:
        return ZERO, ZERO
    mins = (check_out.hour * 60 + check_out.minute) - (check_in.hour * 60 + check_in.minute)
    if mins <= 0:
        raise BusinessError("La hora de salida debe ser posterior a la de entrada")
    hours = Decimal(mins) / 60
    if hours > 5:
        hours -= D(break_hours)
    worked = money(hours)
    extra = max(ZERO, worked - D(hours_per_day))
    return worked, money((extra * 2).to_integral_value(rounding="ROUND_FLOOR") / 2)


def employees_dept_summary(db: Session, cid: int) -> list[dict]:
    rows = db.execute(select(Department.name, func.count(Employee.id), func.coalesce(func.sum(Employee.monthly_salary), 0))
                      .join(Employee, Employee.department_id == Department.id)
                      .where(Department.company_id == cid, Employee.state == "active").group_by(Department.name)).all()
    return [{"department": n, "employees": c, "salaries": money(s)} for n, c, s in rows]


def backfill_employees(db: Session) -> int:
    """Actualización v0.5: los empleados registrados antes en Contactos (terceros marcados como empleado) pasan a la app
    Empleados, una sola vez por empresa. En la empresa demo se crean también sus departamentos."""
    from ..models import CostCenter
    from .demo import EMPLOYEES

    created = 0
    hire_by_name = {e[0]: e[4] for e in EMPLOYEES}
    groups = {"ADM": "611", "OPE": "621", "VEN": "631", "LEO": "631"}
    for company in db.scalars(select(Company)):
        cid = company.id
        if db.scalar(select(Employee.id).where(Employee.company_id == cid).limit(1)):
            continue
        partners = list(db.scalars(select(Partner).where(Partner.company_id == cid, Partner.is_employee.is_(True))))
        depts: dict[str, Department] = {}
        for p in partners:
            cc_code = (p.notes or "").replace("Centro de costo", "").strip() if (p.notes or "").startswith("Centro de costo") else None
            dept = None
            if cc_code in groups:
                if cc_code not in depts:
                    cc = db.scalar(select(CostCenter).where(CostCenter.company_id == cid, CostCenter.code == cc_code))
                    depts[cc_code] = Department(company_id=cid, code=cc_code, name=f"{cc.name if cc else cc_code}{' (DEMO)' if p.is_demo else ''}",
                                                expense_group=groups[cc_code], cost_center_id=cc.id if cc else None, is_demo=p.is_demo)
                    db.add(depts[cc_code])
                    db.flush()
                dept = depts[cc_code]
            hire = hire_by_name.get(p.name) or (p.created_at.date() if p.created_at else date.today())
            db.add(Employee(company_id=cid, code=p.code, full_name=p.name, identification=p.ruc, job_title=p.job_title,
                            monthly_salary=p.monthly_salary or 0, hire_date=hire, partner_id=p.id,
                            vacation_opening_date=date(2025, 1, 1) if p.is_demo else None,
                            vacation_opening_days=Decimal(10) if p.is_demo and hire < date(2024, 7, 1) else ZERO, email=p.email, phone=p.phone,
                            department_id=dept.id if dept else None, is_demo=p.is_demo, state="active" if p.active else "terminated"))
            created += 1
    db.flush()
    return created
