"""Facturación (ventas, compras, gastos, notas de crédito), cobros/pagos con retenciones y diferencial cambiario."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, BankAccount, Company, Invoice, InvoiceLine, Partner, Payment, PaymentAllocation, Tax
from . import ledger
from .setup import setting_account

OUT_TYPES = ("out_invoice", "out_refund")
IN_TYPES = ("in_invoice", "in_refund")
TYPE_LABELS = {"out_invoice": "Factura de venta", "out_refund": "Nota de crédito de venta",
               "in_invoice": "Factura de compra/gasto", "in_refund": "Nota de crédito de proveedor"}


def _taxes(db: Session, cid: int) -> dict[str, Tax]:
    return {t.code: t for t in db.scalars(select(Tax).where(Tax.company_id == cid))}


def compute_totals(db: Session, inv: Invoice):
    taxes = _taxes(db, inv.company_id)
    untaxed = tax_total = ZERO
    for i, l in enumerate(inv.lines):
        l.sequence = i
        qty, price, disc = D(l.quantity), D(l.unit_price), D(l.discount_pct)
        if qty <= 0:
            raise BusinessError(f"Línea {i + 1}: la cantidad debe ser mayor que cero")
        if price < 0 or not (0 <= disc <= 100):
            raise BusinessError(f"Línea {i + 1}: precio o descuento inválido")
        sub = money(qty * price * (1 - disc / 100))
        t = ZERO
        for code in l.tax_codes or []:
            tax = taxes.get(code)
            if not tax or not tax.active:
                raise BusinessError(f"Impuesto '{code}' no existe o está inactivo")
            if tax.is_withholding:
                raise BusinessError(f"'{code}' es una retención: se aplica al momento del pago, no en la línea")
            t += money(sub * D(tax.rate) / 100)
        l.subtotal, l.tax_amount, l.total = sub, t, sub + t
        untaxed += sub
        tax_total += t
    inv.amount_untaxed, inv.amount_tax = money(untaxed), money(tax_total)
    inv.amount_total = money(untaxed + tax_total)
    if inv.state == "draft":
        inv.amount_residual = inv.amount_total


def save_invoice(db: Session, company: Company, data: dict, inv: Invoice | None = None, user_id=None, is_demo=False) -> Invoice:
    if inv and inv.state != "draft":
        raise BusinessError("Solo se pueden modificar facturas en borrador")
    partner = db.get(Partner, data["partner_id"])
    if not partner or partner.company_id != company.id:
        raise NotFound("Tercero")
    mt = data.get("move_type") or (inv.move_type if inv else None)
    if mt not in TYPE_LABELS:
        raise BusinessError("Tipo de documento inválido")
    if mt in OUT_TYPES and not partner.is_customer:
        raise BusinessError(f"{partner.name} no está marcado como cliente")
    if mt in IN_TYPES and not partner.is_supplier:
        raise BusinessError(f"{partner.name} no está marcado como proveedor")
    if not data.get("lines"):
        raise BusinessError("La factura debe tener al menos una línea")
    d = data.get("date") or date.today()
    inv = inv or Invoice(company_id=company.id, move_type=mt, created_by=user_id, is_demo=is_demo)
    inv.partner_id = partner.id
    inv.date = d
    inv.due_date = data.get("due_date") or d + timedelta(days=partner.payment_terms_days or 0)
    if inv.due_date < d:
        raise BusinessError("La fecha de vencimiento no puede ser anterior a la fecha de la factura")
    inv.currency_code = data.get("currency_code") or "NIO"
    inv.exchange_rate = ledger.get_rate(db, company.id, inv.currency_code, d)
    inv.branch_id = data.get("branch_id")
    inv.supplier_reference = data.get("supplier_reference")
    inv.notes = data.get("notes")
    inv.expense_category = data.get("expense_category")
    inv.refund_of_id = data.get("refund_of_id")
    inv.withholding_codes = data.get("withholding_codes") or []
    taxes = _taxes(db, company.id)
    for c in inv.withholding_codes:
        t = taxes.get(c)
        if not t or not t.is_withholding:
            raise BusinessError(f"'{c}' no es una retención válida")
        if (mt in OUT_TYPES and t.scope not in ("sale", "both")) or (mt in IN_TYPES and t.scope not in ("purchase", "both")):
            raise BusinessError(f"La retención '{c}' no aplica a este tipo de documento")
    inv.lines.clear()
    db.flush()
    for l in data["lines"]:
        acc = db.get(Account, l["account_id"])
        if not acc or acc.company_id != company.id or acc.is_group:
            raise BusinessError(f"Cuenta inválida en la línea '{l.get('description')}'")
        inv.lines.append(InvoiceLine(description=l.get("description") or acc.name, account_id=acc.id,
                                     cost_center_id=l.get("cost_center_id"), quantity=D(l.get("quantity") or 1),
                                     unit_price=D(l.get("unit_price") or 0), discount_pct=D(l.get("discount_pct") or 0),
                                     tax_codes=l.get("tax_codes") or [], product_ref=l.get("product_ref")))
    compute_totals(db, inv)
    if inv.amount_total <= 0:
        raise BusinessError("El total de la factura debe ser mayor que cero")
    db.add(inv)
    db.flush()
    return inv


def _partner_account(db, company, partner: Partner, inv: Invoice) -> Account:
    if inv.move_type in OUT_TYPES:
        return db.get(Account, partner.receivable_account_id) if partner.receivable_account_id else setting_account(db, company, "receivable")
    if partner.payable_account_id:
        return db.get(Account, partner.payable_account_id)
    if inv.currency_code != "NIO" and partner.country != "NI":
        return setting_account(db, company, "payable_foreign")
    return setting_account(db, company, "payable")


def post_invoice(db: Session, company: Company, inv: Invoice, user_id=None) -> Invoice:
    if inv.state != "draft":
        raise BusinessError("La factura ya fue validada o anulada")
    compute_totals(db, inv)
    taxes = _taxes(db, company.id)
    partner = inv.partner
    sale = inv.move_type in OUT_TYPES
    refund = inv.move_type.endswith("refund")
    # sign: +1 = débito. Venta: CxC débito, ingresos crédito. Nota de crédito invierte.
    s = 1 if sale != refund else -1
    pacc = _partner_account(db, company, partner, inv)
    lines = []

    def add(account_id, amount, desc, cost_center_id=None):
        amount = money(amount)
        if amount == 0:
            return
        lines.append({"account_id": account_id, "partner_id": partner.id, "cost_center_id": cost_center_id, "description": desc,
                      "debit": amount if amount > 0 else ZERO, "credit": -amount if amount < 0 else ZERO})

    add(pacc.id, s * D(inv.amount_total), f"{TYPE_LABELS[inv.move_type]} {partner.name}")
    tax_acc: dict[int, Decimal] = {}
    for l in inv.lines:
        add(l.account_id, -s * D(l.subtotal), l.description, l.cost_center_id)
        for code in l.tax_codes or []:
            t = taxes[code]
            amt = money(D(l.subtotal) * D(t.rate) / 100)
            if amt and not t.account_id:
                raise BusinessError(f"El impuesto {code} no tiene cuenta contable configurada")
            if amt:
                tax_acc[t.account_id] = tax_acc.get(t.account_id, ZERO) + amt
    for acc_id, amt in tax_acc.items():
        add(acc_id, -s * amt, "Impuestos")
    journal_type = "sale" if sale else "purchase"
    entry = ledger.build_entry(db, company.id, date_=inv.date, description=f"{TYPE_LABELS[inv.move_type]} - {partner.name}",
                               lines=lines, journal_type=journal_type, reference=inv.supplier_reference, currency_code=inv.currency_code,
                               exchange_rate=inv.exchange_rate, branch_id=inv.branch_id, origin="invoice", origin_model="Invoice",
                               origin_id=inv.id, is_demo=inv.is_demo, user_id=user_id)
    ledger.post_entry(db, entry, user_id)
    inv.entry_id = entry.id
    inv.number = entry.number
    if inv.move_type == "out_invoice":
        inv.fiscal_number = next_fiscal_number(db, company)
    inv.state = "posted"
    inv.amount_residual = inv.amount_total
    inv.payment_state = "not_paid"
    db.flush()
    return inv


def next_fiscal_number(db: Session, company: Company) -> str | None:
    """Numeración fiscal DGI: correlativo dentro del rango autorizado (Ajustes > DGI). Sin rango configurado no se asigna."""
    cfg = dict((company.settings or {}).get("dgi") or {})
    lo, hi = cfg.get("range_from"), cfg.get("range_to")
    if not lo or not hi:
        return None
    nxt = int(cfg.get("next_number") or lo)
    if nxt > int(hi):
        raise BusinessError(f"Se agotó el rango de numeración autorizado por la DGI ({lo}–{hi}). Registre la nueva autorización en Impuestos > DGI.")
    cfg["next_number"] = nxt + 1
    settings = dict(company.settings or {})
    settings["dgi"] = cfg
    company.settings = settings
    width = max(len(str(hi)), 6)
    return f"{cfg.get('series') + '-' if cfg.get('series') else ''}{nxt:0{width}d}"


def cancel_invoice(db: Session, inv: Invoice, user_id=None, reason=""):
    if inv.state == "cancelled":
        raise BusinessError("La factura ya está anulada")
    if inv.state == "posted":
        if D(inv.amount_residual) != D(inv.amount_total):
            raise BusinessError("La factura tiene pagos aplicados; anule primero los pagos")
        from ..models import JournalEntry
        ledger.reverse_entry(db, db.get(JournalEntry, inv.entry_id), None, f"Anulación de factura {inv.number}. {reason}", user_id)
    inv.state = "cancelled"
    inv.amount_residual = ZERO
    db.flush()


# ------------------------------------------------------------------ cobros y pagos
def compute_withholdings(db: Session, company: Company, inv: Invoice, alloc: Decimal) -> tuple[Decimal, dict]:
    """Retenciones sobre la base imponible (sin IVA), proporcional al monto aplicado."""
    if not inv.withholding_codes or D(inv.amount_total) == 0:
        return ZERO, {}
    min_base = D((company.settings or {}).get("withholding_min_base", 0))
    if D(inv.amount_untaxed) * D(inv.exchange_rate) < min_base:
        return ZERO, {}
    taxes = _taxes(db, company.id)
    ratio = D(alloc) / D(inv.amount_total)
    detail, total = {}, ZERO
    for code in inv.withholding_codes:
        t = taxes[code]
        amt = money(D(inv.amount_untaxed) * ratio * D(t.rate) / 100)
        detail[code] = str(amt)
        total += amt
    return total, detail


def register_payment(db: Session, company: Company, data: dict, user_id=None, is_demo=False) -> Payment:
    """data: payment_type, partner_id, bank_account_id, date, allocations[{invoice_id, amount}],
    advance_amount (anticipo sin factura, en moneda de la cuenta), apply_withholdings, method, reference, notes."""
    ptype = data["payment_type"]
    if ptype not in ("inbound", "outbound"):
        raise BusinessError("Tipo de pago inválido")
    partner = db.get(Partner, data["partner_id"])
    bank = db.get(BankAccount, data["bank_account_id"])
    if not partner or partner.company_id != company.id:
        raise NotFound("Tercero")
    if not bank or bank.company_id != company.id or not bank.active:
        raise NotFound("Caja/banco")
    d = data.get("date") or date.today()
    pay_rate_bank = ledger.get_rate(db, company.id, bank.currency_code, d)
    taxes = _taxes(db, company.id)
    sign = 1 if ptype == "inbound" else -1  # inbound: efectivo al debe
    lines, allocations = [], []
    cash_nio = ZERO
    wh_total_nio = ZERO

    def add(account_id, amount_nio, desc, currency="NIO", amount_cur=None):
        amount_nio = money(amount_nio)
        if amount_nio == 0 and not amount_cur:
            return
        lines.append({"account_id": account_id, "partner_id": partner.id, "description": desc,
                      "debit": amount_nio if amount_nio > 0 else ZERO, "credit": -amount_nio if amount_nio < 0 else ZERO,
                      "currency_code": currency, "amount_currency": money(amount_cur) if amount_cur is not None else amount_nio})

    for a in data.get("allocations") or []:
        amt = money(a["amount"])
        if amt <= 0:
            continue
        inv = db.get(Invoice, a["invoice_id"])
        if not inv or inv.company_id != company.id or inv.state != "posted":
            raise BusinessError("Factura inválida o no validada")
        if inv.partner_id != partner.id:
            raise BusinessError(f"La factura {inv.number} pertenece a otro tercero")
        expected = "inbound" if inv.move_type in ("out_invoice", "in_refund") else "outbound"
        if expected != ptype:
            raise BusinessError(f"La factura {inv.number} no corresponde a un {'cobro' if ptype == 'inbound' else 'pago'}")
        if amt > D(inv.amount_residual):
            raise BusinessError(f"El monto aplicado a {inv.number} ({amt:,.2f}) excede su saldo ({D(inv.amount_residual):,.2f})")
        wh, detail = compute_withholdings(db, company, inv, amt) if data.get("apply_withholdings", True) else (ZERO, {})
        rate_now = ledger.get_rate(db, company.id, inv.currency_code, d)
        book_nio = money(amt * D(inv.exchange_rate))  # valor histórico en libros
        pacc = db.get(Account, _entry_partner_account(db, inv))
        add(pacc.id, -sign * book_nio, f"Aplicación a {inv.number}", inv.currency_code, -sign * amt)
        for code, v in detail.items():
            t = taxes[code]
            wnio = money(D(v) * rate_now)
            add(t.account_id, sign * wnio, f"{t.name} - {inv.number}")
            wh_total_nio += wnio
        net_nio = money((amt - wh) * rate_now)
        cash_nio += net_nio
        fx = book_nio - net_nio - sum((money(D(v) * rate_now) for v in detail.values()), ZERO)
        if fx != 0:  # diferencial cambiario realizado
            gain = (fx < 0) if sign == 1 else (fx > 0)
            acc = setting_account(db, company, "fx_gain" if gain else "fx_loss")
            add(acc.id, sign * fx, f"Diferencial cambiario {inv.number}")
        allocations.append((inv, amt, wh, detail))
    advance = money(data.get("advance_amount") or 0)
    if advance > 0:
        adv_acc = setting_account(db, company, "customer_advance" if ptype == "inbound" else "supplier_advance")
        adv_nio = money(advance * pay_rate_bank)
        add(adv_acc.id, -sign * adv_nio, "Anticipo")
        cash_nio += adv_nio
    if cash_nio <= 0:
        raise BusinessError("El pago no tiene montos: aplique facturas o indique un anticipo")
    cash_cur = money(cash_nio / pay_rate_bank) if bank.currency_code != "NIO" else cash_nio
    add(bank.account_id, sign * cash_nio, f"{'Cobro' if sign == 1 else 'Pago'} {partner.name}", bank.currency_code, sign * cash_cur)
    jtype = "cash" if bank.kind == "cash" else "bank"
    entry = ledger.build_entry(db, company.id, date_=d, description=f"{'Cobro a' if sign == 1 else 'Pago a'} {partner.name}",
                               lines=lines, journal_id=bank.journal_id, journal_type=jtype, reference=data.get("reference"),
                               branch_id=data.get("branch_id") or bank.branch_id, origin="payment", origin_model="Payment",
                               is_demo=is_demo, user_id=user_id)
    ledger.post_entry(db, entry, user_id)
    pay = Payment(company_id=company.id, number=entry.number, payment_type=ptype, partner_id=partner.id, bank_account_id=bank.id,
                  branch_id=entry.branch_id, date=d, currency_code=bank.currency_code, exchange_rate=pay_rate_bank, amount=cash_cur,
                  withholding_amount=money(wh_total_nio), method=data.get("method") or "transfer", reference=data.get("reference"),
                  notes=data.get("notes"), entry_id=entry.id, is_demo=is_demo)
    for inv, amt, wh, detail in allocations:
        pay.allocations.append(PaymentAllocation(invoice_id=inv.id, amount=amt, withholding_amount=wh, withholding_detail=detail))
        inv.amount_residual = money(D(inv.amount_residual) - amt)
        inv.payment_state = "paid" if inv.amount_residual == 0 else "partial"
    db.add(pay)
    db.flush()
    entry.origin_id = pay.id
    return pay


def _entry_partner_account(db: Session, inv: Invoice) -> int:
    """Cuenta de CxC/CxP usada al contabilizar la factura (la línea con el tercero y el total)."""
    from ..models import JournalEntry

    e = db.get(JournalEntry, inv.entry_id)
    target = money(D(inv.amount_total) * D(inv.exchange_rate))
    accs = {l.account_id: db.get(Account, l.account_id) for l in e.lines}
    for l in e.lines:
        a = accs[l.account_id]
        if a.account_type in ("asset_receivable", "liability_payable") and abs(money(D(l.debit) - D(l.credit))) == target:
            return a.id
    for l in e.lines:
        if accs[l.account_id].account_type in ("asset_receivable", "liability_payable"):
            return l.account_id
    raise BusinessError(f"No se encontró la cuenta por cobrar/pagar de {inv.number}")


def cancel_payment(db: Session, pay: Payment, user_id=None, reason=""):
    if pay.state == "cancelled":
        raise BusinessError("El pago ya está anulado")
    from ..models import JournalEntry

    ledger.reverse_entry(db, db.get(JournalEntry, pay.entry_id), None, f"Anulación de pago {pay.number}. {reason}", user_id)
    for a in pay.allocations:
        inv = a.invoice
        inv.amount_residual = money(D(inv.amount_residual) + D(a.amount))
        inv.payment_state = "not_paid" if inv.amount_residual == D(inv.amount_total) else "partial"
    pay.state = "cancelled"
    db.flush()
