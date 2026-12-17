"""IR de rentas de actividades económicas (Nicaragua, Ley 822 y reformas): anticipos mensuales (pago mínimo)
y liquidación anual. Las tasas son configurables por empresa (settings.fiscal) y deben verificarse con el contador.

Regla aplicada: IR anual = el MAYOR entre (tasa IR × renta neta gravable) y la suma de anticipos del año
(pago mínimo definitivo). Al resultado se acreditan los anticipos y las retenciones IR que nos efectuaron.
"""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..core.money import ZERO, D, money
from ..models import Account, Company, JournalEntry
from . import ledger, reports
from .setup import account_by_code

# Cuentas que el catálogo GRUPO CASA no trae; SyStra las agrega (marcadas en notas) la primera vez que se usan
IR_ACCOUNTS = {
    "advance": ("11403000", "Anticipos de IR (pago mínimo)", "114", "asset_current", "asset", "debit"),
    "advance_payable": ("21508000", "Anticipo de IR por pagar", "215", "liability_current", "liability", "credit"),
    "annual_payable": ("21507000", "IR anual por pagar", "215", "liability_current", "liability", "credit"),
    "expense": ("64108000", "Gasto por impuesto sobre la renta", "641", "expense_income_tax", "expense", "debit"),
}
WITHHELD_CODE = "11402000"  # Retenciones a favor 2% (catálogo original)


def ensure_accounts(db: Session, cid: int) -> dict[str, Account]:
    out = {}
    for key, (code, name, parent_code, atype, aclass, nature) in IR_ACCOUNTS.items():
        a = account_by_code(db, cid, code)
        if not a:
            parent = account_by_code(db, cid, parent_code)
            if not parent:
                raise BusinessError(f"No existe el grupo {parent_code} para crear la cuenta {code}")
            a = Account(company_id=cid, code=code, name=name, level=4, parent_id=parent.id, is_group=False, account_type=atype,
                        account_class=aclass, nature=nature, notes="Cuenta agregada por SyStra para el cálculo del IR (no estaba en el catálogo original)")
            db.add(a)
            db.flush()
        out[key] = a
    return out


def _fiscal(company: Company) -> dict:
    f = (company.settings or {}).get("fiscal", {})
    return {"ir_rate": D(f.get("ir_rate", 30)), "advance_rate": D(f.get("minimum_payment_rate", 1))}


def _gross_income(db: Session, cid: int, d1: date, d2: date) -> Decimal:
    """Ingresos brutos del período (ventas + otros ingresos, netos de devoluciones), base del anticipo."""
    accs = reports._accounts(db, cid)
    b = reports.balances(db, cid, date_from=d1, date_to=d2, exclude_closing=True)
    return money(sum((cr - dr for aid, (dr, cr) in b.items() if accs[aid].account_type in ("income", "income_other", "income_contra")), ZERO))


def _existing(db: Session, cid: int, ref: str):
    return db.scalar(select(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.reference == ref,
                                                JournalEntry.state == "posted"))


def advance_preview(db: Session, company: Company, year: int, month: int) -> dict:
    d1, d2 = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    base = _gross_income(db, company.id, d1, d2)
    rate = _fiscal(company)["advance_rate"]
    ref = f"ANT-IR-{year}-{month:02d}"
    e = _existing(db, company.id, ref)
    return {"year": year, "month": month, "date": d2, "base": base, "rate": rate, "amount": money(max(base, ZERO) * rate / 100),
            "reference": ref, "entry_id": e.id if e else None, "entry_number": e.number if e else None}


def post_advance(db: Session, company: Company, year: int, month: int, user_id=None, is_demo: bool = False) -> JournalEntry:
    p = advance_preview(db, company, year, month)
    if p["entry_id"]:
        raise BusinessError(f"El anticipo de {month:02d}/{year} ya está registrado ({p['entry_number']})")
    if p["amount"] <= 0:
        raise BusinessError("No hay ingresos en el mes: el anticipo es cero")
    acc = ensure_accounts(db, company.id)
    return ledger.create_and_post(db, company.id, date_=p["date"], description=f"Anticipo IR {p['rate']}% sobre ingresos brutos {month:02d}/{year}",
                                  reference=p["reference"], user_id=user_id, origin="manual", is_demo=is_demo,
                                  lines=[{"account_id": acc["advance"].id, "debit": p["amount"]},
                                         {"account_id": acc["advance_payable"].id, "credit": p["amount"]}])


def annual_preview(db: Session, company: Company, year: int) -> dict:
    cid = company.id
    d1, d2 = date(year, 1, 1), date(year, 12, 31)
    acc = {k: account_by_code(db, cid, v[0]) for k, v in IR_ACCOUNTS.items()}
    ist = reports.income_statement(db, cid, d1, d2)
    # renta antes de IR: si ya existe gasto de IR registrado, se excluye para no calcular IR sobre IR
    profit = D(ist["result_before_tax"])
    f = _fiscal(company)
    ir_by_rate = money(max(profit, ZERO) * f["ir_rate"] / 100)
    adv_entries = list(db.scalars(select(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.reference.like(f"ANT-IR-{year}-%"),
                                                             JournalEntry.state == "posted")))
    advances = money(sum((D(l.debit) for e in adv_entries for l in e.lines if acc["advance"] and l.account_id == acc["advance"].id), ZERO))
    withheld_acc = account_by_code(db, cid, WITHHELD_CODE)
    wb = reports.balances(db, cid, date_to=d2)
    ref = f"IR-ANUAL-{year}"
    e = _existing(db, cid, ref)
    withheld = ZERO
    if withheld_acc:
        dr, cr = wb.get(withheld_acc.id, (ZERO, ZERO))
        withheld = D(dr) - D(cr)
        if e:  # si la liquidación ya existe, se suman de vuelta las retenciones que aplicó
            withheld += sum((D(l.credit) - D(l.debit) for l in e.lines if l.account_id == withheld_acc.id), ZERO)
        withheld = money(max(withheld, ZERO))
    ir = max(ir_by_rate, advances)
    credit_adv = min(advances, ir)
    credit_wh = min(withheld, ir - credit_adv)
    return {"year": year, "profit_before_tax": money(profit), "ir_rate": f["ir_rate"], "ir_by_rate": ir_by_rate,
            "advances": advances, "minimum_payment_applies": advances > ir_by_rate, "ir": ir,
            "credit_advances": credit_adv, "credit_withheld": credit_wh, "withheld_available": withheld,
            "payable": money(ir - credit_adv - credit_wh), "reference": ref,
            "entry_id": e.id if e else None, "entry_number": e.number if e else None}


def post_annual(db: Session, company: Company, year: int, user_id=None, is_demo: bool = False) -> JournalEntry:
    p = annual_preview(db, company, year)
    if p["entry_id"]:
        raise BusinessError(f"El IR anual {year} ya está registrado ({p['entry_number']}). Reviértalo para recalcular.")
    if p["ir"] <= 0:
        raise BusinessError("El IR calculado es cero (no hay renta gravable ni anticipos)")
    acc = ensure_accounts(db, company.id)
    lines = [{"account_id": acc["expense"].id, "debit": p["ir"], "description": "IR del ejercicio"}]
    if p["credit_advances"]:
        lines.append({"account_id": acc["advance"].id, "credit": p["credit_advances"], "description": "Aplicación de anticipos"})
    if p["credit_withheld"]:
        lines.append({"account_id": account_by_code(db, company.id, WITHHELD_CODE).id, "credit": p["credit_withheld"],
                      "description": "Aplicación de retenciones a favor"})
    if p["payable"]:
        lines.append({"account_id": acc["annual_payable"].id, "credit": p["payable"], "description": "Saldo de IR por pagar"})
    return ledger.create_and_post(db, company.id, date_=date(year, 12, 31), reference=p["reference"], user_id=user_id, origin="manual", is_demo=is_demo,
                                  description=f"Liquidación IR anual {year} ({'pago mínimo definitivo' if p['minimum_payment_applies'] else str(p['ir_rate']) + '% renta neta'})",
                                  lines=lines)
