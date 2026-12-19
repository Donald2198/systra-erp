"""Finanzas: indicadores financieros, flujo de caja proyectado, líneas de crédito, préstamos e inversiones.

Todo se calcula desde la contabilidad: los indicadores salen del balance y del estado de resultados, el flujo
proyectado parte del saldo real de cajas y bancos y de los vencimientos de facturas abiertas, y cada movimiento de
un crédito o una inversión genera su asiento contable (partida doble) contra una caja o banco.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, BankAccount, CashPlanItem, Company, FinInstrument, FinMovement, Invoice, JournalEntry
from . import ledger, reports
from .setup import account_by_code

# Cuentas que el catálogo original no trae; SyStra las crea la primera vez que se necesitan (marcadas en notas)
EXTRA_ACCOUNTS = {
    "short_investment": ("11507000", "Inversiones temporales y depósitos a plazo C/P", "115", "asset_current", "asset", "debit"),
    "cash_shortage": ("64109000", "Faltantes de caja", "641", "expense_other", "expense", "debit"),
    "custody": ("21406000", "Fondos recibidos en custodia", "214", "liability_current", "liability", "credit"),
}
DEFAULTS = {  # kind -> (cuenta del instrumento, cuenta de intereses)
    "credit_line": ("21301000", "64101000"),
    "loan": ("21301000", "64101000"),
    "investment": ("11507000", "71101000"),
}
KIND_LABELS = {"credit_line": "Línea de crédito", "loan": "Préstamo", "investment": "Inversión"}
MOVE_KINDS = {
    "credit_line": {"draw": "Desembolso", "repay": "Abono a capital", "interest": "Pago de intereses"},
    "loan": {"draw": "Desembolso", "repay": "Abono a capital", "interest": "Pago de intereses"},
    "investment": {"invest": "Aporte / apertura", "withdraw": "Retiro / vencimiento", "interest": "Rendimiento cobrado"},
}


def ensure_account(db: Session, cid: int, key: str) -> Account:
    code, name, parent_code, atype, aclass, nature = EXTRA_ACCOUNTS[key]
    a = account_by_code(db, cid, code)
    if a:
        return a
    parent = account_by_code(db, cid, parent_code)
    if not parent:
        raise BusinessError(f"No existe el grupo {parent_code} para crear la cuenta {code} {name}")
    a = Account(company_id=cid, code=code, name=name, level=4, parent_id=parent.id, is_group=False, account_type=atype,
                account_class=aclass, nature=nature, notes="Cuenta agregada por SyStra (no estaba en el catálogo original)")
    db.add(a)
    db.flush()
    return a


def _acc(db, cid, aid: int | None, code: str, label: str) -> Account:
    a = db.get(Account, aid) if aid else account_by_code(db, cid, code)
    if not a and code == "11507000":
        a = ensure_account(db, cid, "short_investment")
    if not a or a.company_id != cid or a.is_group:
        raise BusinessError(f"Cuenta de {label} inválida (debe ser una cuenta de detalle de la empresa)")
    return a


# ------------------------------------------------------------------ instrumentos
def save_instrument(db: Session, cid: int, data: dict, inst: FinInstrument | None = None, is_demo=False) -> FinInstrument:
    kind = data.get("kind") or (inst.kind if inst else None)
    if kind not in DEFAULTS:
        raise BusinessError("Tipo de instrumento inválido (credit_line, loan o investment)")
    acc_code, int_code = DEFAULTS[kind]
    acc = _acc(db, cid, data.get("account_id"), acc_code, "capital")
    iacc = _acc(db, cid, data.get("interest_account_id"), int_code, "intereses")
    if kind == "investment" and acc.account_class != "asset":
        raise BusinessError("La cuenta de una inversión debe ser de activo")
    if kind != "investment" and acc.account_class != "liability":
        raise BusinessError("La cuenta de un crédito o préstamo debe ser de pasivo")
    if kind == "investment" and iacc.account_class != "income":
        raise BusinessError("La cuenta de rendimientos debe ser de ingresos")
    if kind != "investment" and iacc.account_class != "expense":
        raise BusinessError("La cuenta de intereses debe ser de gastos")
    if D(data.get("limit_amount") or 0) < 0 or D(data.get("rate") or 0) < 0:
        raise BusinessError("El monto y la tasa no pueden ser negativos")
    if kind == "credit_line" and D(data.get("limit_amount") or 0) <= 0:
        raise BusinessError("Indique el cupo autorizado de la línea de crédito")
    if not data.get("name"):
        raise BusinessError("Indique el nombre del instrumento")
    if inst is None:
        inst = FinInstrument(company_id=cid, kind=kind, is_demo=is_demo)
        db.add(inst)
    elif inst.movements and inst.currency_code != (data.get("currency_code") or "NIO"):
        raise BusinessError("No se puede cambiar la moneda de un instrumento con movimientos")
    inst.name = data["name"]
    inst.institution = data.get("institution")
    inst.reference = data.get("reference")
    inst.currency_code = data.get("currency_code") or "NIO"
    inst.limit_amount = money(data.get("limit_amount") or 0)
    inst.rate = D(data.get("rate") or 0)
    inst.start_date = data.get("start_date") or date.today()
    inst.maturity_date = data.get("maturity_date")
    inst.account_id, inst.interest_account_id = acc.id, iacc.id
    inst.notes = data.get("notes")
    if inst.maturity_date and inst.maturity_date < inst.start_date:
        raise BusinessError("El vencimiento no puede ser anterior a la fecha de inicio")
    db.flush()
    return inst


def _valid_movements(db: Session, inst: FinInstrument):
    for m in inst.movements:
        e = db.get(JournalEntry, m.entry_id) if m.entry_id else None
        if e and e.state == "posted" and not e.reversed_entry_id:
            yield m


def instrument_balance(db: Session, inst: FinInstrument) -> Decimal:
    """Capital vigente en moneda del instrumento (desembolsos − abonos, o aportes − retiros)."""
    bal = ZERO
    for m in _valid_movements(db, inst):
        if m.kind in ("draw", "invest"):
            bal += D(m.amount)
        elif m.kind in ("repay", "withdraw"):
            bal -= D(m.amount)
    return money(bal)


def instrument_summary(db: Session, inst: FinInstrument, as_of: date | None = None) -> dict:
    as_of = as_of or date.today()
    bal = instrument_balance(db, inst)
    interest = sum((D(m.amount) for m in _valid_movements(db, inst) if m.kind == "interest"), ZERO)
    monthly_interest = money(bal * D(inst.rate) / 100 / 12)
    out = {"balance": bal, "interest_total": money(interest), "monthly_interest_estimate": monthly_interest,
           "available": money(D(inst.limit_amount) - bal) if inst.kind == "credit_line" else None,
           "usage_pct": float(bal / D(inst.limit_amount) * 100) if inst.kind == "credit_line" and D(inst.limit_amount) else None,
           "days_to_maturity": (inst.maturity_date - as_of).days if inst.maturity_date else None,
           "kind_label": KIND_LABELS[inst.kind], "account_code": inst.account.code, "account_name": inst.account.name}
    return out


def register_movement(db: Session, company: Company, inst: FinInstrument, data: dict, user_id=None, is_demo=False) -> FinMovement:
    kind = data.get("kind")
    if kind not in MOVE_KINDS[inst.kind]:
        raise BusinessError(f"Movimiento inválido para {KIND_LABELS[inst.kind].lower()}: use {', '.join(MOVE_KINDS[inst.kind])}")
    if inst.state != "active":
        raise BusinessError("El instrumento está cerrado")
    amount = money(data.get("amount") or 0)
    if amount <= 0:
        raise BusinessError("El monto debe ser mayor que cero")
    d = data.get("date") or date.today()
    if d < inst.start_date:
        raise BusinessError("La fecha es anterior al inicio del instrumento")
    bank = db.get(BankAccount, data.get("bank_account_id"))
    if not bank or bank.company_id != company.id:
        raise NotFound("Caja o banco")
    if bank.currency_code != inst.currency_code:
        raise BusinessError(f"La caja/banco debe estar en {inst.currency_code}, la moneda del instrumento")
    bal = instrument_balance(db, inst)
    if kind == "draw" and inst.kind == "credit_line" and amount > D(inst.limit_amount) - bal:
        raise BusinessError(f"El desembolso excede el disponible de la línea ({money(D(inst.limit_amount) - bal):,.2f})")
    if kind in ("repay", "withdraw") and amount > bal:
        raise BusinessError(f"El monto excede el capital vigente ({bal:,.2f})")
    label = MOVE_KINDS[inst.kind][kind]
    desc = data.get("description") or f"{label} — {inst.name}"
    cash, principal, interest = bank.account_id, inst.account_id, inst.interest_account_id
    pairs = {"draw": (cash, principal), "repay": (principal, cash), "invest": (principal, cash),
             "withdraw": (cash, principal), "interest": (interest, cash) if inst.kind != "investment" else (cash, interest)}
    dr, cr = pairs[kind]
    entry = ledger.create_and_post(db, company.id, date_=d, description=desc, journal_type="bank", journal_id=bank.journal_id,
                                   reference=inst.reference, currency_code=inst.currency_code, branch_id=bank.branch_id,
                                   origin="finance", origin_model="FinInstrument", origin_id=inst.id, is_demo=is_demo,
                                   user_id=user_id, company_currency=company.currency_code,
                                   lines=[{"account_id": dr, "debit": amount, "description": desc},
                                          {"account_id": cr, "credit": amount, "description": desc}])
    m = FinMovement(company_id=company.id, instrument_id=inst.id, date=d, kind=kind, amount=amount, bank_account_id=bank.id,
                    description=desc, entry_id=entry.id, is_demo=is_demo)
    inst.movements.append(m)
    db.flush()
    audit.log(db, "create", "FinMovement", m.id, f"{label} {inst.name}: {amount:,.2f} {inst.currency_code}", company_id=company.id)
    return m


# ------------------------------------------------------------------ indicadores
def _ratio(a, b):
    a, b = D(a), D(b)
    return float(a / b) if b else None


def analysis(db: Session, cid: int, as_of: date, date_from: date | None = None) -> dict:
    """Razones financieras: balance a la fecha de corte y estado de resultados del período elegido (por defecto, los
    últimos 12 meses). Los días de cobro, pago e inventario se calculan sobre los días del período."""
    accs = reports._accounts(db, cid)
    b = reports.balances(db, cid, date_to=as_of)

    def by_types(types, cls=None):
        return money(sum((dr - cr for aid, (dr, cr) in b.items()
                          if accs[aid].account_type in types and (cls is None or accs[aid].account_class == cls)), ZERO))

    cash = by_types({"asset_cash"})
    receivable = by_types({"asset_receivable"})
    inventory = by_types({"asset_inventory"})
    current_assets = by_types({"asset_cash", "asset_receivable", "asset_current", "asset_inventory"})
    current_liab = -by_types({"liability_payable", "liability_credit_card", "liability_current"})
    payable = -by_types({"liability_payable"})
    bs = reports.balance_sheet(db, cid, as_of)
    d1 = date(as_of.year - 1, as_of.month, 1) + timedelta(days=calendar.monthrange(as_of.year - 1, as_of.month)[1])
    if date_from and date_from <= as_of:
        d1 = date_from
    period_days = (as_of - d1).days + 1
    pl = reports.income_statement(db, cid, d1, as_of)
    sales, cost = D(pl["net_sales"]), D(pl["sections"][1]["total"])
    ta, tl, te = D(bs["total_assets"]), D(bs["total_liabilities"]), D(bs["total_equity"])
    ebitda = D(pl["operating_income"]) + money(sum((D(dr) - D(cr) for aid, (dr, cr) in reports.balances(
        db, cid, date_from=d1, date_to=as_of, exclude_closing=True).items() if accs[aid].account_type == "expense_depreciation"), ZERO))

    def days(x, base):
        r = _ratio(x, base)
        return round(r * period_days, 1) if r is not None else None

    groups = [
        {"key": "liquidez", "title": "Liquidez", "items": [
            {"key": "current_ratio", "label": "Razón corriente", "value": _ratio(current_assets, current_liab), "fmt": "x",
             "help": "Activo corriente ÷ pasivo corriente. Mayor a 1.5 suele considerarse sano.", "good": 1.5},
            {"key": "quick_ratio", "label": "Prueba ácida", "value": _ratio(current_assets - inventory, current_liab), "fmt": "x",
             "help": "(Activo corriente − inventarios) ÷ pasivo corriente.", "good": 1.0},
            {"key": "cash_ratio", "label": "Razón de efectivo", "value": _ratio(cash, current_liab), "fmt": "x",
             "help": "Efectivo y bancos ÷ pasivo corriente.", "good": 0.3},
            {"key": "working_capital", "label": "Capital de trabajo", "value": float(current_assets - current_liab), "fmt": "money",
             "help": "Activo corriente − pasivo corriente."},
        ]},
        {"key": "endeudamiento", "title": "Endeudamiento", "items": [
            {"key": "debt_ratio", "label": "Endeudamiento total", "value": _ratio(tl * 100, ta), "fmt": "%",
             "help": "Pasivo total ÷ activo total.", "good_max": 60},
            {"key": "debt_equity", "label": "Pasivo / patrimonio", "value": _ratio(tl, te), "fmt": "x",
             "help": "Cuánto de deuda hay por cada córdoba de patrimonio.", "good_max": 1.5},
        ]},
        {"key": "rentabilidad", "title": "Rentabilidad del período", "items": [
            {"key": "gross_margin", "label": "Margen bruto", "value": pl["gross_margin"] if sales else None, "fmt": "%",
             "help": "Utilidad bruta ÷ ventas netas."},
            {"key": "operating_margin", "label": "Margen operativo", "value": _ratio(D(pl["operating_income"]) * 100, sales), "fmt": "%",
             "help": "Utilidad de operación ÷ ventas netas."},
            {"key": "net_margin", "label": "Margen neto", "value": pl["net_margin"] if sales else None, "fmt": "%",
             "help": "Utilidad neta ÷ ventas netas."},
            {"key": "roa", "label": "ROA", "value": _ratio(D(pl["net_income"]) * 100, ta), "fmt": "%", "help": "Utilidad neta ÷ activo total."},
            {"key": "roe", "label": "ROE", "value": _ratio(D(pl["net_income"]) * 100, te), "fmt": "%", "help": "Utilidad neta ÷ patrimonio."},
            {"key": "ebitda", "label": "EBITDA", "value": float(ebitda), "fmt": "money", "help": "Utilidad de operación + depreciaciones."},
        ]},
        {"key": "actividad", "title": "Actividad", "items": [
            {"key": "dso", "label": "Días de cobro", "value": days(receivable, sales), "fmt": "d",
             "help": "Cuentas por cobrar ÷ ventas × días del período."},
            {"key": "dpo", "label": "Días de pago", "value": days(payable, cost) if cost else None, "fmt": "d",
             "help": "Cuentas por pagar ÷ costo de ventas × días del período."},
            {"key": "dio", "label": "Días de inventario", "value": days(inventory, cost) if cost else None, "fmt": "d",
             "help": "Inventario ÷ costo de ventas × días del período."},
            {"key": "asset_turnover", "label": "Rotación de activos", "value": _ratio(sales, ta), "fmt": "x", "help": "Ventas ÷ activo total."},
        ]},
    ]
    return {"as_of": as_of, "period_from": d1, "groups": groups,
            "base": {"cash": cash, "receivable": receivable, "inventory": inventory, "current_assets": current_assets,
                     "current_liabilities": current_liab, "total_assets": ta, "total_liabilities": tl, "total_equity": te,
                     "net_sales": sales, "net_income": pl["net_income"]}}


# ------------------------------------------------------------------ flujo proyectado
def _expand_plan(items, d1: date, d2: date):
    for it in items:
        if it.recurrence == "monthly":
            y, m = it.date.year, it.date.month
            while True:
                day = min(it.date.day, calendar.monthrange(y, m)[1])
                d = date(y, m, day)
                if d > d2:
                    break
                if d >= d1:
                    yield d, it
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        elif d1 <= it.date <= d2:
            yield it.date, it


def forecast(db: Session, cid: int, start: date, weeks: int = 13) -> dict:
    """Flujo de caja proyectado semanal: saldo real de cajas y bancos + cobros esperados (CxC por vencimiento)
    − pagos esperados (CxP por vencimiento) ± partidas planificadas. Documentos vencidos se proyectan en la primera semana."""
    weeks = max(1, min(int(weeks), 52))
    end = start + timedelta(days=7 * weeks - 1)
    accs = reports._accounts(db, cid)
    b = reports.balances(db, cid, date_to=start - timedelta(days=1))
    opening = money(sum((dr - cr for aid, (dr, cr) in b.items() if accs[aid].account_type == "asset_cash" and not accs[aid].is_group), ZERO))
    buckets = [{"week": i + 1, "from": start + timedelta(days=7 * i), "to": start + timedelta(days=7 * i + 6),
                "collections": ZERO, "payments": ZERO, "plan_in": ZERO, "plan_out": ZERO, "details": []} for i in range(weeks)]

    def idx(d: date) -> int | None:
        if d < start:
            return 0
        i = (d - start).days // 7
        return i if i < weeks else None

    invs = db.scalars(select(Invoice).where(Invoice.company_id == cid, Invoice.state == "posted", Invoice.amount_residual != 0))
    for inv in invs:
        i = idx(inv.due_date)
        if i is None:
            continue
        sign = -1 if inv.move_type.endswith("refund") else 1
        amt = money(D(inv.amount_residual) * D(inv.exchange_rate) * sign)
        key = "collections" if inv.move_type.startswith("out") else "payments"
        buckets[i][key] += amt
        buckets[i]["details"].append({"type": key, "date": inv.due_date, "label": f"{inv.number} · {inv.partner.name}", "amount": amt,
                                      "overdue": inv.due_date < start, "invoice_id": inv.id})
    items = db.scalars(select(CashPlanItem).where(CashPlanItem.company_id == cid, CashPlanItem.active.is_(True)))
    for d, it in _expand_plan(list(items), start, end):
        i = idx(d)
        key = "plan_in" if it.direction == "in" else "plan_out"
        buckets[i][key] += D(it.amount)
        buckets[i]["details"].append({"type": key, "date": d, "label": it.description, "amount": money(it.amount), "plan_id": it.id})
    bal = opening
    min_bal, min_week = opening, None
    for w in buckets:
        w["net"] = money(w["collections"] + w["plan_in"] - w["payments"] - w["plan_out"])
        w["opening"] = bal
        bal = money(bal + w["net"])
        w["closing"] = bal
        w["details"].sort(key=lambda x: x["date"])
        if bal < min_bal:
            min_bal, min_week = bal, w["week"]
    tot = {k: money(sum((w[k] for w in buckets), ZERO)) for k in ("collections", "payments", "plan_in", "plan_out", "net")}
    return {"start": start, "end": end, "weeks": buckets, "opening": opening, "closing": bal, "totals": tot,
            "min_balance": min_bal, "min_week": min_week, "shortfall": min_bal < 0}
