"""API de devoluciones de ventas y de compras (v0.7)."""
from datetime import date
from datetime import date as _Date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from ..core.deps import Ctx, require
from ..core.errors import NotFound
from ..models import Invoice, Partner, Picking, ReturnOrder, User, Warehouse
from ..services import returns as svc
from .common import to_dict

router = APIRouter(tags=["Devoluciones"])


def ret_dict(ctx: Ctx, r: ReturnOrder, full=False):
    inv = ctx.db.get(Invoice, r.invoice_id)
    note = ctx.db.get(Invoice, r.credit_note_id) if r.credit_note_id else None
    reasons = svc.SALE_REASONS if r.kind == "sale" else svc.PURCHASE_REASONS
    d = to_dict(r, partner_name=r.partner.name, partner_ruc=r.partner.ruc, invoice_number=inv.number if inv else None,
                credit_note_number=note.number if note else None, credit_note_total=note.amount_total if note else None,
                credit_note_residual=note.amount_residual if note else None, currency_code=inv.currency_code if inv else "NIO",
                reason_label=reasons.get(r.reason, r.reason))
    if full:
        wh = ctx.db.get(Warehouse, r.warehouse_id)
        pk = ctx.db.get(Picking, r.picking_id) if r.picking_id else None
        u = ctx.db.get(User, r.created_by) if r.created_by else None
        whs = {w.id: w.name for w in ctx.db.scalars(select(Warehouse).where(Warehouse.company_id == ctx.company_id))}
        d.update(warehouse_name=wh.name if wh else None, picking_number=pk.number if pk else None, created_by_name=u.full_name if u else None,
                 lines=[{**l, "warehouse_name": whs.get(l.get("warehouse_id"))} for l in (r.lines or [])])
    return d


@router.get("/returns")
def list_returns(kind: str = Query("sale", pattern="^(sale|purchase)$"), q: str | None = None, state: str | None = None,
                 invoice_id: int | None = None, date_from: date | None = None, date_to: date | None = None,
                 ctx: Ctx = Depends(require("invoices.read"))):
    s = select(ReturnOrder).where(ReturnOrder.company_id == ctx.company_id, ReturnOrder.kind == kind)
    if q:
        s = s.join(Partner, ReturnOrder.partner_id == Partner.id).where(or_(ReturnOrder.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%")))
    if state:
        s = s.where(ReturnOrder.state == state)
    if invoice_id:
        s = s.where(ReturnOrder.invoice_id == invoice_id)
    if date_from:
        s = s.where(ReturnOrder.date >= date_from)
    if date_to:
        s = s.where(ReturnOrder.date <= date_to)
    if ctx.branch_id:
        s = s.where(ReturnOrder.branch_id == ctx.branch_id)
    return [ret_dict(ctx, r) for r in ctx.db.scalars(s.order_by(ReturnOrder.date.desc(), ReturnOrder.id.desc()).limit(500))]


@router.get("/returns/reasons")
def reasons(ctx: Ctx = Depends(require("invoices.read"))):
    return {"sale": svc.SALE_REASONS, "purchase": svc.PURCHASE_REASONS}


def _get(ctx, rid) -> ReturnOrder:
    r = ctx.db.get(ReturnOrder, rid)
    if not r or r.company_id != ctx.company_id:
        raise NotFound("Devolución")
    return ctx.check_branch(r, "Devolución")


@router.get("/returns/{rid}")
def get_return(rid: int, ctx: Ctx = Depends(require("invoices.read"))):
    return ret_dict(ctx, _get(ctx, rid), True)


class RetLine(BaseModel):
    invoice_line_id: int
    quantity: Decimal = Field(gt=0)
    condition: str = "good"


class RefundIn(BaseModel):
    bank_account_id: int
    method: str = "cash"
    reference: str | None = None


class ReturnIn(BaseModel):
    kind: str = Field(pattern="^(sale|purchase)$")
    invoice_id: int
    date: _Date | None = None
    reason: str = "return"
    notes: str | None = None
    warehouse_id: int | None = None
    lines: list[RetLine]
    refund: RefundIn | None = None


@router.post("/returns")
def create_return(data: ReturnIn, ctx: Ctx = Depends(require("returns.write"))):
    inv = ctx.db.get(Invoice, data.invoice_id)
    if not inv or inv.company_id != ctx.company_id:
        raise NotFound("Factura")
    ctx.check_branch(inv, "Factura")
    payload = {**data.model_dump(exclude={"lines", "refund"}), "lines": [l.model_dump() for l in data.lines],
               "refund": data.refund.model_dump() if data.refund else None}
    if data.refund:
        ctx.require("payments.write")
    r = (svc.sale_return if data.kind == "sale" else svc.purchase_return)(ctx.db, ctx.company, payload, ctx.user.id)
    ctx.db.commit()
    return ret_dict(ctx, r, True)


@router.post("/returns/{rid}/cancel")
def cancel_return(rid: int, ctx: Ctx = Depends(require("returns.write"))):
    ctx.require("invoices.post")
    r = _get(ctx, rid)
    svc.cancel_return(ctx.db, ctx.company, r, ctx.user.id)
    ctx.db.commit()
    return ret_dict(ctx, r, True)
