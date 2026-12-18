"""Reportes de planilla para instituciones: INSS (SIE) y DGI (VET, retenciones IR de rentas del trabajo).

* Reporte mensual al INSS: por trabajador, salario reportado (base de cotización), días/semanas cotizadas, aporte
  laboral y patronal, y las novedades del mes (altas, bajas, subsidios, permisos sin goce). Sirve para revisar y
  transcribir/cargar en el SIE del INSS (https://www.inss.gob.ni). El INSS no publica una plantilla de carga abierta:
  el orden de columnas debe validarse con la plantilla vigente del SIE de la empresa antes de cargarlo.
* Retenciones IR rentas del trabajo para la VET de la DGI: una fila por trabajador con IR retenido en el mes, en el
  mismo formato del archivo de retenciones de services/dgi.py (A cédula/RUC 14 caracteres, B nombre, C ingreso
  bruto, D INSS laboral, E fondo de pensiones, F base imponible, G valor retenido, H alícuota, I código de renglón).
  El código de renglón se configura en DGI > Configuración (clave IR-SALARIOS).
"""
import io
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.money import ZERO, D, money
from ..models import Company
from ..models.hr import Employee, Leave, PayrollRun, Payslip
from .payroll import LEAVE_TYPES, MONTHS, config

VET_CODE = "IR-SALARIOS"
HEADER_FILL = PatternFill("solid", fgColor="1E3A8A")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _slips(db: Session, cid: int, year: int, month: int, types=("monthly", "biweekly", "settlement", "aguinaldo")):
    q = (select(Payslip, PayrollRun).join(PayrollRun).where(PayrollRun.company_id == cid, PayrollRun.year == year,
                                                            PayrollRun.month == month, PayrollRun.state.in_(("posted", "paid")),
                                                            PayrollRun.run_type.in_(types)))
    return list(db.execute(q))


def inss_report(db: Session, company: Company, year: int, month: int) -> dict:
    d1, d2 = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    rows: dict[int, dict] = {}
    runs = set()
    for s, run in _slips(db, company.id, year, month, ("monthly", "biweekly", "settlement")):
        runs.add(run.number)
        e = s.employee
        r = rows.setdefault(e.id, {"employee_id": e.id, "code": e.code, "inss_number": e.inss_number or "", "identification": e.identification or "",
                                   "name": e.full_name, "hire_date": e.hire_date, "termination_date": e.termination_date,
                                   "monthly_salary": D(e.monthly_salary), "days": ZERO, "inss_base": ZERO, "inss_employee": ZERO,
                                   "inss_employer": ZERO, "inatec": ZERO})
        r["days"] += D(s.days_worked)
        for k in ("inss_base", "inss_employee", "inss_employer", "inatec"):
            r[k] += D(getattr(s, k))
    warnings, out = [], []
    for r in sorted(rows.values(), key=lambda x: x["name"]):
        r["days"] = min(r["days"], Decimal(30))
        r["weeks"] = money(r["days"] / Decimal("7.5"))  # 30 días comerciales = 4 semanas cotizadas
        for k in ("inss_base", "inss_employee", "inss_employer", "inatec"):
            r[k] = money(r[k])
        r["total_inss"] = money(r["inss_employee"] + r["inss_employer"])
        if not r["inss_number"]:
            warnings.append(f"{r['name']}: falta el número de seguro social (INSS)")
        out.append(r)
    # novedades del mes
    news = []
    for e in db.scalars(select(Employee).where(Employee.company_id == company.id, Employee.hire_date >= d1, Employee.hire_date <= d2)):
        news.append({"type": "Alta (ingreso)", "name": e.full_name, "inss_number": e.inss_number or "", "date": e.hire_date,
                     "detail": f"Salario C$ {D(e.monthly_salary):,.2f} · {e.job_title or ''}".strip(" ·")})
    for e in db.scalars(select(Employee).where(Employee.company_id == company.id, Employee.termination_date >= d1,
                                               Employee.termination_date <= d2)):
        news.append({"type": "Baja (salida)", "name": e.full_name, "inss_number": e.inss_number or "", "date": e.termination_date,
                     "detail": e.termination_reason or ""})
    for lv in db.scalars(select(Leave).where(Leave.company_id == company.id, Leave.state == "approved",
                                             Leave.leave_type.in_(("sick", "maternity", "unpaid")), Leave.date_from <= d2, Leave.date_to >= d1)):
        news.append({"type": LEAVE_TYPES[lv.leave_type], "name": lv.employee.full_name, "inss_number": lv.employee.inss_number or "",
                     "date": lv.date_from, "detail": f"Del {lv.date_from:%d/%m/%Y} al {lv.date_to:%d/%m/%Y} ({D(lv.days):g} días)"})
    news.sort(key=lambda n: (n["date"], n["name"]))
    if not out:
        warnings.append("No hay planillas contabilizadas en el mes: contabilice la planilla antes de generar el reporte")
    tot = {k: money(sum((r[k] for r in out), ZERO)) for k in ("inss_base", "inss_employee", "inss_employer", "inatec", "total_inss")}
    return {"year": year, "month": month, "period_label": f"{MONTHS[month - 1]} {year}", "employer_number": (company.settings or {}).get("inss_employer_number"),
            "rows": out, "news": news, "totals": tot, "runs": sorted(runs), "warnings": warnings,
            "note": "Formato de revisión para el SIE del INSS: valide el orden de columnas con la plantilla vigente de su empresa en el SIE."}


def ir_withholdings(db: Session, company: Company, year: int, month: int) -> list[dict]:
    """Retenciones IR de rentas del trabajo del mes, una fila por trabajador (formato del archivo VET)."""
    from .dgi import clean_name, clean_ruc, dgi_settings

    renglon = dgi_settings(company)["renglones"].get(VET_CODE, "")
    cfg = config(company)
    agg = defaultdict(lambda: {"gross": ZERO, "inss": ZERO, "base": ZERO, "withheld": ZERO})
    emps = {}
    for s, _run in _slips(db, company.id, year, month):
        if D(s.ir) <= 0 and D(s.ir_base) <= 0:
            continue
        a = agg[s.employee_id]
        emps[s.employee_id] = s.employee
        a["gross"] += D(s.gross)
        a["inss"] += D(s.inss_employee)
        a["base"] += D(s.ir_base)
        a["withheld"] += D(s.ir)
    rows = []
    for eid, a in agg.items():
        if a["withheld"] <= 0:
            continue
        e = emps[eid]
        # alícuota: tasa marginal de la tarifa progresiva según la base proyectada a 12 meses
        annual = a["base"] * 12
        rate = next((D(b[2]) for b in cfg["ir_brackets"] if b[1] is None or annual <= D(b[1])), ZERO)
        rows.append({"ruc": clean_ruc(e.identification), "name": clean_name(e.full_name), "partner": e.full_name, "code": VET_CODE,
                     "tax_name": "IR rentas del trabajo", "rate": rate, "gross": money(a["gross"]), "inss": money(a["inss"]),
                     "pension": ZERO, "base": money(a["base"]), "withheld": money(a["withheld"]), "renglon": renglon,
                     "date": date(year, month, monthrange(year, month)[1]), "payment": "Planilla", "invoice": e.code})
    return sorted(rows, key=lambda r: r["name"])


def _sheet(wb, title, headers, rows, widths):
    ws = wb.create_sheet(title[:31])
    if headers:
        ws.append(headers)
        for c in ws[1]:
            c.fill, c.font = HEADER_FILL, HEADER_FONT
    for r in rows:
        ws.append([float(v) if isinstance(v, Decimal) else v for v in r])
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    return ws


def inss_xlsx(company: Company, d: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    for line in (company.legal_name or company.name, f"RUC {company.ruc or '—'} · N.º patronal INSS {d['employer_number'] or '(configurar)'}",
                 f"Reporte mensual de salarios y novedades al INSS — {d['period_label']}", d["note"], ""):
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=13)
    for k, label in (("inss_base", "Salarios reportados"), ("inss_employee", "INSS laboral"), ("inss_employer", "INSS patronal"),
                     ("total_inss", "Total a pagar al INSS"), ("inatec", "INATEC (se paga aparte)")):
        ws.append([label, float(d["totals"][k])])
    for w in d["warnings"]:
        ws.append([f"⚠ {w}"])
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 18
    _sheet(wb, "Planilla INSS", ["N.º INSS", "Cédula", "Nombre completo", "Fecha ingreso", "Fecha baja", "Días cotizados", "Semanas",
                                 "Salario reportado", "INSS laboral", "INSS patronal", "Total INSS"],
           [[r["inss_number"], r["identification"], r["name"], r["hire_date"], r["termination_date"], r["days"], r["weeks"],
             r["inss_base"], r["inss_employee"], r["inss_employer"], r["total_inss"]] for r in d["rows"]],
           [14, 18, 36, 12, 12, 10, 10, 16, 14, 14, 14])
    _sheet(wb, "Novedades", ["Novedad", "N.º INSS", "Nombre", "Fecha", "Detalle"],
           [[n["type"], n["inss_number"], n["name"], n["date"], n["detail"]] for n in d["news"]], [28, 14, 36, 12, 50])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def vet_xlsx(company: Company, rows: list[dict], period_label: str) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    # Hoja de importación VET: sin encabezados, sin fórmulas, sin totales
    _sheet(wb, "VET IR salarios", None,
           [[r["ruc"], r["name"], r["gross"], r["inss"], r["pension"], r["base"], r["withheld"], r["rate"], r["renglon"]] for r in rows],
           [18, 40, 14, 12, 12, 14, 14, 10, 10])
    _sheet(wb, "Detalle", ["Cédula", "Trabajador", "Ingreso bruto", "INSS laboral", "Base imponible", "IR retenido", "Alícuota %", "Renglón VET"],
           [[r["ruc"], r["partner"], r["gross"], r["inss"], r["base"], r["withheld"], r["rate"], r["renglon"]] for r in rows],
           [18, 36, 14, 12, 14, 14, 10, 11])
    ws = wb["Detalle"]
    ws.append([])
    ws.append([f"{company.legal_name or company.name} · Retenciones IR rentas del trabajo · {period_label}"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
