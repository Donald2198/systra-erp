from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Account, Invoice, Partner, Payment
from ..services import invoicing
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(tags=["Facturación, CxC y CxP"])


class InvLineIn(BaseModel):
    description: str | None = None
    account_id: int
    cost_center_id: int | None = None
    quantity: Decimal = Field(Decimal(1), gt=0)
    unit_price: Decimal = Field(Decimal(0), ge=0)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    tax_codes: list[str] = []
    product_ref: str | None = None


class InvoiceIn(BaseModel):
    move_type: str
    partner_id: int
    date: date
    due_date: date | None = None
    currency_code: str = "NIO"
    branch_id: int | None = None
    supplier_reference: str | None = None
    withholding_codes: list[str] = []
    expense_category: str | None = None
    notes: str | None = None
    refund_of_id: int | None = None
    lines: list[InvLineIn]
    post: bool = False


def inv_dict(ctx: Ctx, inv: Invoice, full=True):
    d = to_dict(inv, partner_name=inv.partner.name, partner_ruc=inv.partner.ruc, type_label=invoicing.TYPE_LABELS[inv.move_type],
                days_overdue=max((date.today() - inv.due_date).days, 0) if inv.state == "posted" and inv.amount_residual else 0)
    if full:
        accs = {a.id: a for a in ctx.db.scalars(select(Account).where(Account.id.in_([l.account_id for l in inv.lines])))}
        d["lines"] = [to_dict(l, account_code=accs[l.account_id].code, account_name=accs[l.account_id].name) for l in inv.lines]
        pays = ctx.db.scalars(select(Payment).where(Payment.allocations.any(invoice_id=inv.id))).all()
        d["payments"] = [{"id": p.id, "number": p.number, "date": p.date, "state": p.state,
                          "amount": sum(a.amount for a in p.allocations if a.invoice_id == inv.id),
                          "withholding": sum(a.withholding_amount for a in p.allocations if a.invoice_id == inv.id)} for p in pays]
        wh, detail = invoicing.compute_withholdings(ctx.db, ctx.company, inv, inv.amount_residual) if inv.state == "posted" else (0, {})
        d["pending_withholdings"] = {"total": wh, "detail": detail}
    return d


def _get_inv(ctx, iid) -> Invoice:
    inv = ctx.db.get(Invoice, iid)
    if not inv or inv.company_id != ctx.company_id:
        raise NotFound("Factura")
    return inv


@router.get("/invoices")
def list_invoices(kind: str = Query("sale", pattern="^(sale|purchase|all)$"), q: str | None = None, state: str | None = None,
                  payment_state: str | None = None, partner_id: int | None = None, date_from: date | None = None,
                  date_to: date | None = None, overdue: bool = False, format: str | None = None, limit: int = Query(200, le=2000),
                  offset: int = 0, ctx: Ctx = Depends(require("invoices.read"))):
    s = select(Invoice).where(Invoice.company_id == ctx.company_id)
    if kind == "sale":
        s = s.where(Invoice.move_type.in_(invoicing.OUT_TYPES))
    elif kind == "purchase":
        s = s.where(Invoice.move_type.in_(invoicing.IN_TYPES))
    if q:
        s = s.join(Partner).where(or_(Invoice.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%"), Invoice.supplier_reference.ilike(f"%{q}%")))
    if state:
        s = s.where(Invoice.state == state)
    if payment_state:
        s = s.where(Invoice.payment_state == payment_state, Invoice.state == "posted")
    if partner_id:
        s = s.where(Invoice.partner_id == partner_id)
    if ctx.branch_id:
        s = s.where(Invoice.branch_id == ctx.branch_id)
    if date_from:
        s = s.where(Invoice.date >= date_from)
    if date_to:
        s = s.where(Invoice.date <= date_to)
    if overdue:
        s = s.where(Invoice.state == "posted", Invoice.amount_residual > 0, Invoice.due_date < date.today())
    total = ctx.db.scalar(select(func.count()).select_from(s.subquery()))
    sums = ctx.db.execute(select(func.coalesce(func.sum(Invoice.amount_total * Invoice.exchange_rate), 0),
                                 func.coalesce(func.sum(Invoice.amount_residual * Invoice.exchange_rate), 0))
                          .where(Invoice.id.in_(select(s.subquery().c.id)), Invoice.state == "posted")).one()
    rows = ctx.db.scalars(s.order_by(Invoice.date.desc(), Invoice.id.desc()).limit(limit if not format else 100000).offset(offset))
    items = [inv_dict(ctx, i, False) for i in rows]
    if format == "xlsx":
        cols = [("number", "Número"), ("type_label", "Tipo"), ("date", "Fecha"), ("due_date", "Vence"), ("partner_name", "Tercero"),
                ("partner_ruc", "RUC"), ("currency_code", "Moneda"), ("amount_untaxed", "Subtotal"), ("amount_tax", "IVA"),
                ("amount_total", "Total"), ("amount_residual", "Saldo"), ("state", "Estado"), ("payment_state", "Pago")]
        return xlsx_response(to_xlsx("Facturas " + ("de venta" if kind == "sale" else "de compra/gasto"), cols, items, ctx.company.name),
                             f"facturas_{kind}_{date.today()}.xlsx")
    return {"total": total, "sum_total_nio": round(float(sums[0]), 2), "sum_residual_nio": round(float(sums[1]), 2), "items": items}


@router.get("/invoices/{iid}")
def get_invoice(iid: int, ctx: Ctx = Depends(require("invoices.read"))):
    return inv_dict(ctx, ctx.check_branch(_get_inv(ctx, iid), "Factura"))


@router.post("/invoices")
def create_invoice(data: InvoiceIn, ctx: Ctx = Depends(require("invoices.write"))):
    if data.post:
        ctx.require("invoices.post")
    inv = invoicing.save_invoice(ctx.db, ctx.company, {**data.model_dump(exclude={"post"}), "branch_id": ctx.scope(data.branch_id)}, user_id=ctx.user.id)
    if data.post:
        invoicing.post_invoice(ctx.db, ctx.company, inv, ctx.user.id)
    ctx.db.commit()
    return inv_dict(ctx, inv)


@router.put("/invoices/{iid}")
def update_invoice(iid: int, data: InvoiceIn, ctx: Ctx = Depends(require("invoices.write"))):
    inv = ctx.check_branch(_get_inv(ctx, iid), "Factura")
    invoicing.save_invoice(ctx.db, ctx.company, {**data.model_dump(exclude={"post"}), "branch_id": ctx.scope(data.branch_id)}, inv, ctx.user.id)
    if data.post:
        ctx.require("invoices.post")
        invoicing.post_invoice(ctx.db, ctx.company, inv, ctx.user.id)
    ctx.db.commit()
    return inv_dict(ctx, inv)


@router.post("/invoices/{iid}/post")
def post_invoice(iid: int, ctx: Ctx = Depends(require("invoices.post"))):
    inv = _get_inv(ctx, iid)
    invoicing.post_invoice(ctx.db, ctx.company, inv, ctx.user.id)
    ctx.db.commit()
    return inv_dict(ctx, inv)


@router.post("/invoices/{iid}/cancel")
def cancel_invoice(iid: int, data: dict | None = None, ctx: Ctx = Depends(require("invoices.post"))):
    inv = _get_inv(ctx, iid)
    invoicing.cancel_invoice(ctx.db, inv, ctx.user.id, (data or {}).get("reason", ""))
    ctx.db.commit()
    return inv_dict(ctx, inv)


@router.delete("/invoices/{iid}")
def delete_invoice(iid: int, ctx: Ctx = Depends(require("invoices.write"))):
    inv = _get_inv(ctx, iid)
    if inv.state != "draft":
        raise BusinessError("Solo se pueden eliminar borradores; anule la factura validada")
    ctx.db.delete(inv)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ pagos
class AllocIn(BaseModel):
    invoice_id: int
    amount: Decimal = Field(gt=0)


class PaymentIn(BaseModel):
    payment_type: str = Field(pattern="^(inbound|outbound)$")
    partner_id: int
    bank_account_id: int
    date: date
    allocations: list[AllocIn] = []
    advance_amount: Decimal = Decimal(0)
    apply_withholdings: bool = True
    method: str = "transfer"
    reference: str | None = None
    notes: str | None = None
    branch_id: int | None = None


def pay_dict(p: Payment):
    return to_dict(p, partner_name=p.partner.name,
                   allocations=[to_dict(a, invoice_number=a.invoice.number) for a in p.allocations])


@router.get("/payments")
def list_payments(payment_type: str | None = None, partner_id: int | None = None, bank_account_id: int | None = None,
                  date_from: date | None = None, date_to: date | None = None, q: str | None = None, limit: int = Query(200, le=2000),
                  ctx: Ctx = Depends(require("payments.read"))):
    s = select(Payment).where(Payment.company_id == ctx.company_id)
    if payment_type:
        s = s.where(Payment.payment_type == payment_type)
    if partner_id:
        s = s.where(Payment.partner_id == partner_id)
    if bank_account_id:
        s = s.where(Payment.bank_account_id == bank_account_id)
    if date_from:
        s = s.where(Payment.date >= date_from)
    if date_to:
        s = s.where(Payment.date <= date_to)
    if q:
        s = s.join(Partner).where(or_(Payment.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%"), Payment.reference.ilike(f"%{q}%")))
    return [pay_dict(p) for p in ctx.db.scalars(s.order_by(Payment.date.desc(), Payment.id.desc()).limit(limit))]


@router.get("/payments/{pid}")
def get_payment(pid: int, ctx: Ctx = Depends(require("payments.read"))):
    p = ctx.db.get(Payment, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Pago")
    return pay_dict(p)


@router.post("/payments")
def create_payment(data: PaymentIn, ctx: Ctx = Depends(require("payments.write"))):
    p = invoicing.register_payment(ctx.db, ctx.company, {**data.model_dump(), "branch_id": ctx.scope(data.branch_id)}, ctx.user.id)
    ctx.db.commit()
    return pay_dict(p)


@router.post("/payments/{pid}/cancel")
def cancel_payment(pid: int, data: dict | None = None, ctx: Ctx = Depends(require("payments.write"))):
    ctx.require("entries.reverse") if not ctx.can("invoices.post") else None
    p = ctx.db.get(Payment, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Pago")
    invoicing.cancel_payment(ctx.db, p, ctx.user.id, (data or {}).get("reason", ""))
    ctx.db.commit()
    return pay_dict(p)
