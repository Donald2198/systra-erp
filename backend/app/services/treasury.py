"""Tesorería (v0.7): transferencias entre cajas y bancos, depósitos, ingresos y egresos varios, tablero de disponibilidad,
vencimientos y reportes. Cobros y pagos a terceros siguen registrándose con invoicing.register_payment.

Todos los movimientos generan su asiento contable con la moneda de cada caja/banco (córdobas o dólares) y, si las tasas
difieren, el diferencial cambiario.
"""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import (Account, BankAccount, Company, Invoice, JournalEntry, JournalLine, Partner, Payment, TreasuryMove)
from . import ledger
from .banking import book_balance
from .setup import setting_account

KINDS = {"transfer": "Transferencia entre cuentas", "deposit": "Depósito de efectivo en banco", "income": "Ingreso varios",
         "expense": "Egreso varios"}
PREFIX = {"transfer": "TR", "deposit": "DEP", "income": "ING", "expense": "EGR"}


def _bank(db: Session, cid: int, bid) -> BankAccount:
    b = db.get(BankAccount, bid) if bid else None
    if not b or b.company_id != cid:
        raise NotFound("Caja/banco")
    if not b.active:
        raise BusinessError(f"La cuenta {b.name} está inactiva")
    return b


def _number(db: Session, cid: int, kind: str, d: date) -> str:
    p = f"{PREFIX[kind]}/{d.year}/"
    n = db.scalar(select(func.count()).select_from(TreasuryMove).where(TreasuryMove.company_id == cid, TreasuryMove.number.like(f"{p}%"))) + 1
    while db.scalar(select(TreasuryMove.id).where(TreasuryMove.company_id == cid, TreasuryMove.number == f"{p}{n:05d}")):
        n += 1
    return f"{p}{n:05d}"


def _line(account_id, nio, desc, currency="NIO", amount_cur=None, partner_id=None):
    nio = money(nio)
    return {"account_id": account_id, "partner_id": partner_id, "description": desc, "debit": nio if nio > 0 else ZERO,
            "credit": -nio if nio < 0 else ZERO, "currency_code": currency,
            "amount_currency": money(amount_cur) if amount_cur is not None else nio}


def register(db: Session, company: Company, data: dict, user_id=None, is_demo=False) -> TreasuryMove:
    """data: kind, date, from_account_id, to_account_id, amount, amount_to (opcional, otra moneda), counterpart_account_id,
    partner_id, reference, description, branch_id."""
    kind = data.get("kind")
    if kind not in KINDS:
        raise BusinessError("Tipo de movimiento de tesorería inválido")
    d = data.get("date") or date.today()
    amount = money(data.get("amount") or 0)
    if amount <= 0:
        raise BusinessError("El monto debe ser mayor que cero")
    src = _bank(db, company.id, data.get("from_account_id")) if kind in ("transfer", "deposit", "expense") else None
    dst = _bank(db, company.id, data.get("to_account_id")) if kind in ("transfer", "deposit", "income") else None
    if src and dst and src.id == dst.id:
        raise BusinessError("La cuenta de origen y la de destino deben ser distintas")
    if kind == "deposit" and (src.kind != "cash" or dst.kind != "bank"):
        raise BusinessError("Un depósito va de una caja a una cuenta bancaria")
    cp = None
    if kind in ("income", "expense"):
        cp = db.get(Account, data.get("counterpart_account_id")) if data.get("counterpart_account_id") else None
        if not cp or cp.company_id != company.id or cp.is_group:
            raise BusinessError("Indique la cuenta contable de contrapartida (de detalle)")
        if cp.account_type == "asset_cash":
            raise BusinessError("Para mover dinero entre cajas o bancos use una transferencia")
    partner_id = data.get("partner_id")
    if partner_id:
        p = db.get(Partner, partner_id)
        if not p or p.company_id != company.id:
            raise NotFound("Tercero")
    desc = (data.get("description") or "").strip() or KINDS[kind]
    lines = []
    if src:
        r_src = ledger.get_rate(db, company.id, src.currency_code, d)
        if src.kind == "cash" or kind != "income":
            bal = book_balance(db, src, d)
            if bal < amount:
                raise BusinessError(f"Saldo insuficiente en {src.name}: disponible {bal:,.2f} {src.currency_code}, "
                                    f"se requieren {amount:,.2f}")
        src_nio = money(amount * r_src)
        lines.append(_line(src.account_id, -src_nio, desc, src.currency_code, -amount, partner_id))
    if dst:
        r_dst = ledger.get_rate(db, company.id, dst.currency_code, d)
        if src:
            if data.get("amount_to"):
                amount_to = money(data["amount_to"])
            elif src.currency_code == dst.currency_code:
                amount_to = amount
            else:
                amount_to = money(amount * r_src / r_dst)
        else:
            amount_to = amount
        if amount_to <= 0:
            raise BusinessError("El monto recibido debe ser mayor que cero")
        dst_nio = money(amount_to * r_dst)
        lines.append(_line(dst.account_id, dst_nio, desc, dst.currency_code, amount_to, partner_id))
    else:
        amount_to = ZERO
    if kind == "income":
        lines.append(_line(cp.id, -money(amount * r_dst), desc, partner_id=partner_id))
    elif kind == "expense":
        lines.append(_line(cp.id, money(amount * r_src), desc, partner_id=partner_id))
    else:  # transferencia/depósito: diferencia de cambio entre lo que sale y lo que entra
        diff = money(sum((D(l["debit"]) - D(l["credit"]) for l in lines), ZERO))
        if diff:
            acc = setting_account(db, company, "fx_gain" if diff > 0 else "fx_loss")
            lines.append(_line(acc.id, -diff, f"Diferencial cambiario {desc}"))
    bank_for_journal = dst if kind in ("income", "deposit") else src
    jtype = "cash" if bank_for_journal.kind == "cash" else "bank"
    branch = data.get("branch_id") or (bank_for_journal.branch_id)
    entry = ledger.create_and_post(db, company.id, date_=d, description=f"{KINDS[kind]}: {desc}" if desc != KINDS[kind] else desc,
                                   lines=lines, journal_id=bank_for_journal.journal_id, journal_type=jtype,
                                   reference=data.get("reference"), branch_id=branch, origin="treasury", origin_model="TreasuryMove",
                                   is_demo=is_demo, user_id=user_id)
    m = TreasuryMove(company_id=company.id, number=_number(db, company.id, kind, d), kind=kind, date=d,
                     from_account_id=src.id if src else None, to_account_id=dst.id if dst else None,
                     counterpart_account_id=cp.id if cp else None, partner_id=partner_id, amount=amount, amount_to=amount_to,
                     currency_code=(src or dst).currency_code, exchange_rate=ledger.get_rate(db, company.id, (src or dst).currency_code, d),
                     reference=data.get("reference"), description=desc, branch_id=branch, entry_id=entry.id, created_by=user_id,
                     is_demo=is_demo)
    db.add(m)
    db.flush()
    entry.origin_id = m.id
    audit.log(db, "create", "TreasuryMove", m.id, f"{KINDS[kind]} {m.number} por {amount:,.2f} {m.currency_code}", company_id=company.id)
    return m


def cancel(db: Session, m: TreasuryMove, user_id=None, reason=""):
    if m.state != "posted":
        raise BusinessError("El movimiento ya está anulado")
    ledger.reverse_entry(db, db.get(JournalEntry, m.entry_id), None, f"Anulación {m.number}. {reason}".strip(), user_id)
    m.state = "cancelled"
    db.flush()


# ------------------------------------------------------------------ consultas
def _residual_nio(db, cid, types, **flt):
    s = select(func.coalesce(func.sum(Invoice.amount_residual * Invoice.exchange_rate), 0)).where(
        Invoice.company_id == cid, Invoice.state == "posted", Invoice.move_type.in_(types), Invoice.amount_residual > 0)
    if flt.get("due_before"):
        s = s.where(Invoice.due_date < flt["due_before"])
    if flt.get("due_from"):
        s = s.where(Invoice.due_date >= flt["due_from"])
    if flt.get("due_to"):
        s = s.where(Invoice.due_date <= flt["due_to"])
    return money(db.scalar(s))


def dashboard(db: Session, company: Company, branch_id: int | None = None) -> dict:
    cid, today = company.id, date.today()
    accounts = []
    s = select(BankAccount).where(BankAccount.company_id == cid, BankAccount.active.is_(True)).order_by(BankAccount.kind, BankAccount.id)
    if branch_id:
        s = s.where((BankAccount.branch_id == branch_id) | BankAccount.branch_id.is_(None))
    for b in db.scalars(s):
        accounts.append({"id": b.id, "name": b.name, "kind": b.kind, "cash_type": b.cash_type, "currency_code": b.currency_code,
                         "branch_id": b.branch_id, "balance": book_balance(db, b, today), "balance_nio": book_balance(db, b, today, False)})
    cash_nio = money(sum((a["balance_nio"] for a in accounts if a["kind"] == "cash"), ZERO))
    bank_nio = money(sum((a["balance_nio"] for a in accounts if a["kind"] != "cash"), ZERO))
    from ..models import Vault

    vault_nio = ZERO
    try:
        for v in db.scalars(select(Vault).where(Vault.company_id == cid)):
            acc_id = getattr(v, "account_id", None)
            if acc_id:
                vault_nio += D(db.scalar(select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).where(
                    JournalLine.account_id == acc_id, JournalLine.posted.is_(True))))
    except Exception:  # la bóveda es opcional
        vault_nio = ZERO
    ar_types, ap_types = ("out_invoice", "out_debit"), ("in_invoice", "in_debit")
    ids = [a["id"] for a in accounts]
    acc_ids = [db.get(BankAccount, i).account_id for i in ids]
    flows = []
    for i in range(29, -1, -1):
        flows.append({"date": today - timedelta(days=i), "inflow": ZERO, "outflow": ZERO})
    if acc_ids:
        rows = db.execute(select(JournalLine.date, func.sum(JournalLine.debit), func.sum(JournalLine.credit)).where(
            JournalLine.account_id.in_(acc_ids), JournalLine.posted.is_(True), JournalLine.date >= today - timedelta(days=29),
            JournalLine.date <= today).group_by(JournalLine.date)).all()
        by = {r[0]: r for r in rows}
        for f in flows:
            r = by.get(f["date"])
            if r:
                f["inflow"], f["outflow"] = money(r[1]), money(r[2])
    due_ar = [_doc(i) for i in db.scalars(select(Invoice).where(
        Invoice.company_id == cid, Invoice.state == "posted", Invoice.move_type.in_(ar_types), Invoice.amount_residual > 0,
        Invoice.due_date <= today + timedelta(days=15)).order_by(Invoice.due_date).limit(10))]
    due_ap = [_doc(i) for i in db.scalars(select(Invoice).where(
        Invoice.company_id == cid, Invoice.state == "posted", Invoice.move_type.in_(ap_types), Invoice.amount_residual > 0,
        Invoice.due_date <= today + timedelta(days=15)).order_by(Invoice.due_date).limit(10))]
    credits_customers = _residual_nio(db, cid, ("out_refund",))
    credits_suppliers = _residual_nio(db, cid, ("in_refund",))
    advances = {}
    for key in ("customer_advance", "supplier_advance"):
        try:
            acc = setting_account(db, company, key)
            v = D(db.scalar(select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).where(
                JournalLine.account_id == acc.id, JournalLine.posted.is_(True))))
            advances[key] = money(abs(v))
        except Exception:
            advances[key] = ZERO
    return {
        "as_of": today, "accounts": accounts, "cash_nio": cash_nio, "bank_nio": bank_nio, "vault_nio": money(vault_nio),
        "available_nio": money(cash_nio + bank_nio),
        "receivable_nio": _residual_nio(db, cid, ar_types), "receivable_overdue_nio": _residual_nio(db, cid, ar_types, due_before=today),
        "payable_nio": _residual_nio(db, cid, ap_types), "payable_overdue_nio": _residual_nio(db, cid, ap_types, due_before=today),
        "receivable_next7_nio": _residual_nio(db, cid, ar_types, due_from=today, due_to=today + timedelta(days=7)),
        "payable_next7_nio": _residual_nio(db, cid, ap_types, due_from=today, due_to=today + timedelta(days=7)),
        "customer_credits_nio": credits_customers, "supplier_credits_nio": credits_suppliers,
        "customer_advances_nio": advances["customer_advance"], "supplier_advances_nio": advances["supplier_advance"],
        "flows": flows, "due_receivable": due_ar, "due_payable": due_ap,
    }


def _doc(i: Invoice) -> dict:
    return {"id": i.id, "number": i.number, "partner": i.partner.name, "due_date": i.due_date, "currency_code": i.currency_code,
            "residual": i.amount_residual, "residual_nio": money(D(i.amount_residual) * D(i.exchange_rate)),
            "days_overdue": max((date.today() - i.due_date).days, 0), "move_type": i.move_type}


def cash_report(db: Session, company: Company, date_from: date, date_to: date, bank_account_id: int | None = None) -> dict:
    """Ingresos y egresos por caja/banco en el período, clasificados por origen (cobros, pagos, transferencias, POS, nómina…)."""
    cid = company.id
    s = select(BankAccount).where(BankAccount.company_id == cid)
    if bank_account_id:
        s = s.where(BankAccount.id == bank_account_id)
    rows = []
    totals = {"opening_nio": ZERO, "inflow_nio": ZERO, "outflow_nio": ZERO, "closing_nio": ZERO}
    by_origin: dict[str, dict] = {}
    labels = {"payment": "Cobros y pagos", "treasury": "Transferencias, ingresos y egresos", "pos": "Punto de venta",
              "payroll": "Nómina", "vault": "Caja de resguardo", "manual": "Asientos manuales", "invoice": "Facturas de contado",
              "stock": "Inventario", "bank": "Conciliación bancaria", "finance": "Créditos e inversiones"}
    for b in db.scalars(s.order_by(BankAccount.kind, BankAccount.id)):
        opening = book_balance(db, b, date_from - timedelta(days=1), False)
        q = select(JournalEntry.origin, func.sum(JournalLine.debit), func.sum(JournalLine.credit)).join(
            JournalEntry, JournalLine.entry_id == JournalEntry.id).where(
            JournalLine.account_id == b.account_id, JournalLine.posted.is_(True), JournalLine.date >= date_from,
            JournalLine.date <= date_to).group_by(JournalEntry.origin)
        inflow = outflow = ZERO
        for origin, dr, cr in db.execute(q):
            o = by_origin.setdefault(origin or "manual", {"origin": origin or "manual", "label": labels.get(origin or "manual", origin),
                                                          "inflow_nio": ZERO, "outflow_nio": ZERO})
            o["inflow_nio"] += money(dr)
            o["outflow_nio"] += money(cr)
            inflow += money(dr)
            outflow += money(cr)
        closing = money(opening + inflow - outflow)
        rows.append({"id": b.id, "name": b.name, "kind": b.kind, "currency_code": b.currency_code, "opening_nio": opening,
                     "inflow_nio": inflow, "outflow_nio": outflow, "closing_nio": closing,
                     "closing": book_balance(db, b, date_to)})
        for k, v in (("opening_nio", opening), ("inflow_nio", inflow), ("outflow_nio", outflow), ("closing_nio", closing)):
            totals[k] += v
    return {"date_from": date_from, "date_to": date_to, "accounts": rows, "totals": {k: money(v) for k, v in totals.items()},
            "by_origin": sorted(by_origin.values(), key=lambda x: -(x["inflow_nio"] + x["outflow_nio"]))}


def receipts(db: Session, cid: int, date_from: date | None = None, date_to: date | None = None, q: str | None = None,
             branch_id: int | None = None, limit: int = 300) -> list[dict]:
    """Recibos de caja (cobros) y comprobantes de egreso (pagos y egresos varios), en un solo listado."""
    out = []
    s = select(Payment).where(Payment.company_id == cid)
    if date_from:
        s = s.where(Payment.date >= date_from)
    if date_to:
        s = s.where(Payment.date <= date_to)
    if branch_id:
        s = s.where(Payment.branch_id == branch_id)
    for p in db.scalars(s.order_by(Payment.date.desc(), Payment.id.desc()).limit(limit)):
        out.append({"model": "payment", "id": p.id, "number": p.number, "date": p.date, "kind": "receipt" if p.payment_type == "inbound" else "voucher",
                    "partner": p.partner.name, "amount": p.amount, "currency_code": p.currency_code, "method": p.method, "state": p.state,
                    "reference": p.reference})
    t = select(TreasuryMove).where(TreasuryMove.company_id == cid)
    if date_from:
        t = t.where(TreasuryMove.date >= date_from)
    if date_to:
        t = t.where(TreasuryMove.date <= date_to)
    if branch_id:
        t = t.where(TreasuryMove.branch_id == branch_id)
    for m in db.scalars(t.order_by(TreasuryMove.date.desc()).limit(limit)):
        partner = db.get(Partner, m.partner_id).name if m.partner_id else None
        out.append({"model": "treasury", "id": m.id, "number": m.number, "date": m.date,
                    "kind": "receipt" if m.kind == "income" else "voucher" if m.kind == "expense" else "transfer",
                    "partner": partner or m.description, "amount": m.amount, "currency_code": m.currency_code, "method": m.kind,
                    "state": m.state, "reference": m.reference})
    if q:
        ql = q.lower()
        out = [r for r in out if ql in (r["number"] or "").lower() or ql in (r["partner"] or "").lower() or ql in (r["reference"] or "").lower()]
    return sorted(out, key=lambda r: (r["date"], r["number"] or ""), reverse=True)[:limit]
