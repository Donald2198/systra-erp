from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from ..core.deps import Ctx, require, require_app
from ..models import Account, BankStatementLine, BankStatement, CostCenter, FixedAsset, Invoice, JournalEntry, Period, Tax
from ..services import assets as asset_svc
from ..services import reports as R
from ..services.excel import to_xlsx
from .common import xlsx_response

router = APIRouter(prefix="/reports", tags=["Reportes"])


def _range(date_from, date_to):
    date_to = date_to or date.today()
    return date_from or date(date_to.year, 1, 1), date_to


def _xlsx(ctx, title, cols, rows, sub, fname):
    return xlsx_response(to_xlsx(title, cols, rows, ctx.company.name, sub), f"{fname}_{date.today()}.xlsx")


@router.get("/dashboard", dependencies=[Depends(require_app("tableros"))])
def dashboard(as_of: date | None = None, ctx: Ctx = Depends(require("dashboard.read"))):
    return R.dashboard(ctx.db, ctx.company_id, as_of or date.today())


@router.get("/trial-balance")
def trial_balance(date_from: date | None = None, date_to: date | None = None, level: int = Query(4, ge=1, le=4),
                  branch_id: int | None = None, cost_center_id: int | None = None, format: str | None = None,
                  ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    r = R.trial_balance(ctx.db, ctx.company_id, df, dt, level, ctx.scope(branch_id), cost_center_id)
    if format == "xlsx":
        cols = [("code", "Código"), ("name", "Cuenta"), ("opening_debit", "Saldo inicial deudor"), ("opening_credit", "Saldo inicial acreedor"),
                ("debit", "Debe"), ("credit", "Haber"), ("closing_debit", "Saldo final deudor"), ("closing_credit", "Saldo final acreedor")]
        rows = [{**x, "_bold": x["is_group"]} for x in r["rows"]] + [{"name": "TOTALES (cuentas de detalle)", **r["totals"], "_bold": True}]
        return _xlsx(ctx, "Balanza de comprobación", cols, rows, f"Del {df:%d/%m/%Y} al {dt:%d/%m/%Y}", "balanza")
    return r


@router.get("/general-ledger")
def general_ledger(date_from: date | None = None, date_to: date | None = None, account_ids: str | None = None,
                   partner_id: int | None = None, branch_id: int | None = None, cost_center_id: int | None = None,
                   format: str | None = None, ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    ids = [int(x) for x in account_ids.split(",")] if account_ids else None
    r = R.general_ledger(ctx.db, ctx.company_id, df, dt, ids, partner_id, ctx.scope(branch_id), cost_center_id)
    if format == "xlsx":
        rows = []
        for a in r["accounts"]:
            rows.append({"date": None, "number": a["code"], "description": a["name"], "balance": a["opening"], "_bold": True})
            rows += a["lines"]
            rows.append({"description": "Total cuenta", "debit": a["debit"], "credit": a["credit"], "balance": a["closing"], "_bold": True})
        cols = [("date", "Fecha"), ("number", "Asiento"), ("description", "Descripción"), ("partner", "Tercero"), ("debit", "Debe"),
                ("credit", "Haber"), ("balance", "Saldo"), ("currency_code", "Moneda"), ("amount_currency", "Monto moneda")]
        return _xlsx(ctx, "Libro mayor", cols, rows, f"Del {df:%d/%m/%Y} al {dt:%d/%m/%Y}", "libro_mayor")
    return r


@router.get("/journal")
def journal(date_from: date | None = None, date_to: date | None = None, journal_id: int | None = None, branch_id: int | None = None,
            format: str | None = None, ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    r = R.journal_book(ctx.db, ctx.company_id, df, dt, journal_id, ctx.scope(branch_id))
    if format == "xlsx":
        rows = []
        for e in r["entries"]:
            rows.append({"date": e["date"], "number": e["number"], "description": e["description"], "_bold": True})
            rows += [{"code": l["code"], "account": l["account"], "description": l["description"], "debit": l["debit"], "credit": l["credit"]} for l in e["lines"]]
        rows.append({"description": "TOTALES", "debit": r["total_debit"], "credit": r["total_credit"], "_bold": True})
        cols = [("date", "Fecha"), ("number", "Asiento"), ("code", "Código"), ("account", "Cuenta"), ("description", "Descripción"),
                ("debit", "Debe"), ("credit", "Haber")]
        return _xlsx(ctx, "Libro diario", cols, rows, f"Del {df:%d/%m/%Y} al {dt:%d/%m/%Y}", "libro_diario")
    return r


def _fs_rows(sections):
    rows = []
    for title, items, total in sections:
        rows.append({"name": title.upper(), "_bold": True})
        rows += [{"code": x["code"], "name": ("   " * (x["level"] - 1)) + x["name"], "amount": x["amount"], "_bold": x["is_group"]} for x in items]
        rows.append({"name": f"Total {title.lower()}", "amount": total, "_bold": True})
        rows.append({})
    return rows


@router.get("/balance-sheet")
def balance_sheet(as_of: date | None = None, branch_id: int | None = None, level: int = Query(4, ge=1, le=4), format: str | None = None,
                  ctx: Ctx = Depends(require("reports.read"))):
    as_of = as_of or date.today()
    r = R.balance_sheet(ctx.db, ctx.company_id, as_of, ctx.scope(branch_id), level)
    if format == "xlsx":
        rows = _fs_rows([("Activo", r["assets"], r["total_assets"]), ("Pasivo", r["liabilities"], r["total_liabilities"]),
                         ("Capital", r["equity"], r["total_equity"])])
        rows.append({"name": "TOTAL PASIVO + CAPITAL", "amount": r["total_liabilities_equity"], "_bold": True})
        return _xlsx(ctx, "Balance general", [("code", "Código"), ("name", "Cuenta"), ("amount", "Monto C$")], rows,
                     f"Al {as_of:%d/%m/%Y}", "balance_general")
    return r


@router.get("/income-statement")
def income_statement(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
                     cost_center_id: int | None = None, level: int = Query(4, ge=1, le=4), format: str | None = None,
                     ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    r = R.income_statement(ctx.db, ctx.company_id, df, dt, ctx.scope(branch_id), cost_center_id, level)
    if format == "xlsx":
        rows = _fs_rows([(s["title"], s["rows"], s["total"]) for s in r["sections"]])
        rows += [{"name": "Utilidad bruta", "amount": r["gross_profit"], "_bold": True},
                 {"name": "Utilidad de operación", "amount": r["operating_income"], "_bold": True},
                 {"name": "Resultado antes de IR", "amount": r["result_before_tax"], "_bold": True},
                 {"name": "RESULTADO NETO DEL PERÍODO", "amount": r["net_income"], "_bold": True}]
        return _xlsx(ctx, "Estado de resultados", [("code", "Código"), ("name", "Concepto"), ("amount", "Monto C$")], rows,
                     f"Del {df:%d/%m/%Y} al {dt:%d/%m/%Y}", "estado_resultados")
    return r


@router.get("/cash-flow")
def cash_flow(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None, format: str | None = None,
              ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    r = R.cash_flow(ctx.db, ctx.company_id, df, dt, ctx.scope(branch_id))
    if format == "xlsx":
        rows = [{"name": "Efectivo al inicio", "amount": r["opening_cash"], "_bold": True}, {}]
        for s in r["sections"]:
            rows.append({"name": s["title"].upper(), "_bold": True})
            rows += s["rows"]
            rows.append({"name": f"Flujo neto de {s['title'].lower()}", "amount": s["total"], "_bold": True})
            rows.append({})
        rows += [{"name": "Variación neta del efectivo", "amount": r["net_change"], "_bold": True},
                 {"name": "Efectivo al final", "amount": r["closing_cash"], "_bold": True}]
        return _xlsx(ctx, "Estado de flujo de efectivo (método directo)", [("name", "Concepto"), ("amount", "Monto C$")], rows,
                     f"Del {df:%d/%m/%Y} al {dt:%d/%m/%Y}", "flujo_efectivo")
    return r


@router.get("/aging")
def aging(kind: str = Query("receivable", pattern="^(receivable|payable)$"), as_of: date | None = None, format: str | None = None,
          ctx: Ctx = Depends(require("reports.read"))):
    as_of = as_of or date.today()
    r = R.aging(ctx.db, ctx.company_id, kind, as_of)
    if format == "xlsx":
        cols = [("partner", "Tercero"), ("current", "Por vencer"), ("d1_30", "1-30 días"), ("d31_60", "31-60"), ("d61_90", "61-90"),
                ("d90_plus", "Más de 90"), ("total", "Total C$")]
        rows = r["rows"] + [{"partner": "TOTAL", **r["totals"], "_bold": True}]
        return _xlsx(ctx, "Antigüedad de " + ("cuentas por cobrar" if kind == "receivable" else "cuentas por pagar"), cols, rows,
                     f"Al {as_of:%d/%m/%Y}", f"antiguedad_{kind}")
    return r


@router.get("/partner-statement/{partner_id}")
def partner_statement(partner_id: int, date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    return R.partner_statement(ctx.db, ctx.company_id, partner_id, df, dt)


@router.get("/cost-centers")
def cost_center_report(date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("reports.read"))):
    df, dt = _range(date_from, date_to)
    out = []
    for cc in ctx.db.scalars(select(CostCenter).where(CostCenter.company_id == ctx.company_id).order_by(CostCenter.code)):
        r = R.income_statement(ctx.db, ctx.company_id, df, dt, cost_center_id=cc.id, max_level=2)
        out.append({"id": cc.id, "code": cc.code, "name": cc.name, "income": r["net_sales"] + sum(
            s["total"] for s in r["sections"] if s["key"] == "other_income"),
            "cost": r["sections"][1]["total"], "expenses": r["sections"][2]["total"] + r["sections"][4]["total"], "result": r["net_income"]})
    return {"date_from": df, "date_to": dt, "rows": out}


@router.get("/tax-summary")
def tax_summary(date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("reports.read"))):
    """Resumen de saldos de cuentas fiscales del período (base para declaraciones mensuales DGI/alcaldía)."""
    df, dt = _range(date_from, date_to)
    b = R.balances(ctx.db, ctx.company_id, date_from=df, date_to=dt)
    rows = []
    for t in ctx.db.scalars(select(Tax).where(Tax.company_id == ctx.company_id, Tax.account_id.isnot(None))):
        dr, cr = b.get(t.account_id, (0, 0))
        rows.append({"code": t.code, "name": t.name, "account": f"{t.account.code} {t.account.name}", "debit": dr, "credit": cr,
                     "net": cr - dr, "verified": t.verified})
    return {"date_from": df, "date_to": dt, "rows": rows}
