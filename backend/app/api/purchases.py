"""API de Compras: solicitudes de cotización, órdenes, recepción y facturación de proveedores."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Invoice, Partner, Picking, Product, PurchaseOrder, User, Warehouse
from ..services import purchases as svc
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(tags=["Compras"])


class LineIn(BaseModel):
    product_id: int
    description: str | None = None
    quantity: Decimal = Field(Decimal(1), gt=0)
    unit_price: Decimal | None = Field(None, ge=0)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    tax_codes: list[str] | None = None


class OrderIn(BaseModel):
    partner_id: int
    date: Date
    expected_date: Date | None = None
    currency_code: str = "NIO"
    warehouse_id: int | None = None
    branch_id: int | None = None
    tender_ref: str | None = None
    supplier_reference: str | None = None
    withholding_codes: list[str] = []
    notes: str | None = None
    lines: list[LineIn]
    confirm: bool = False


def order_dict(ctx: Ctx, po: PurchaseOrder, full=True):
    names = {u.id: u.full_name for u in ctx.db.scalars(select(User).where(User.id.in_([x for x in (po.buyer_id, po.approved_by) if x])))}
    d = to_dict(po, partner_name=po.partner.name, partner_ruc=po.partner.ruc, buyer_name=names.get(po.buyer_id),
                approved_by_name=names.get(po.approved_by))
    if full:
        prods = {p.id: p for p in ctx.db.scalars(select(Product).where(Product.id.in_([l.product_id for l in po.lines])))}
        d["lines"] = [to_dict(l, product_code=prods[l.product_id].code, product_kind=prods[l.product_id].kind, uom=prods[l.product_id].uom,
                              tracking=prods[l.product_id].tracking, use_expiry=prods[l.product_id].use_expiry) for l in po.lines]
        d["invoices"] = [{"id": i.id, "number": i.number, "date": i.date, "state": i.state, "payment_state": i.payment_state,
                          "amount_total": i.amount_total, "amount_residual": i.amount_residual}
                         for i in ctx.db.scalars(select(Invoice).where(Invoice.id.in_(po.invoice_ids or [0])))]
        d["pickings"] = [to_dict(p) for p in ctx.db.scalars(select(Picking).where(Picking.company_id == ctx.company_id,
                                                                                  Picking.origin_model == "PurchaseOrder", Picking.origin_id == po.id))]
        d["amount_nio"] = svc.amount_nio(ctx.db, ctx.company_id, po)
        w = ctx.db.get(Warehouse, po.warehouse_id) if po.warehouse_id else None
        d["warehouse"] = w.name if w else None
    return d


def _get(ctx, oid) -> PurchaseOrder:
    po = ctx.db.get(PurchaseOrder, oid)
    if not po or po.company_id != ctx.company_id:
        raise NotFound("Orden de compra")
    return ctx.check_branch(po, "Orden") if po.branch_id else po


@router.get("/purchase-orders")
def list_orders(q: str | None = None, state: str | None = None, partner_id: int | None = None, to_receive: bool = False,
                to_bill: bool = False, tender_ref: str | None = None, date_from: date | None = None, date_to: date | None = None,
                format: str | None = None, limit: int = Query(300, le=3000), ctx: Ctx = Depends(require("purchases.read"))):
    s = select(PurchaseOrder).where(PurchaseOrder.company_id == ctx.company_id)
    if q:
        s = s.join(Partner).where(or_(PurchaseOrder.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%"), PurchaseOrder.tender_ref.ilike(f"%{q}%")))
    if state:
        s = s.where(PurchaseOrder.state.in_(state.split(",")))
    if to_receive:
        s = s.where(PurchaseOrder.state == "approved", PurchaseOrder.receipt_status != "full")
    if to_bill:
        s = s.where(PurchaseOrder.state == "approved", PurchaseOrder.bill_status != "billed")
    if partner_id:
        s = s.where(PurchaseOrder.partner_id == partner_id)
    if tender_ref:
        s = s.where(PurchaseOrder.tender_ref == tender_ref)
    if ctx.branch_id:
        s = s.where(PurchaseOrder.branch_id == ctx.branch_id)
    if date_from:
        s = s.where(PurchaseOrder.date >= date_from)
    if date_to:
        s = s.where(PurchaseOrder.date <= date_to)
    rows = [order_dict(ctx, o, False) for o in ctx.db.scalars(s.order_by(PurchaseOrder.date.desc(), PurchaseOrder.id.desc()).limit(limit))]
    if format == "xlsx":
        cols = [("number", "Número"), ("date", "Fecha"), ("partner_name", "Proveedor"), ("buyer_name", "Comprador"), ("currency_code", "Moneda"),
                ("amount_untaxed", "Subtotal"), ("amount_tax", "IVA"), ("amount_total", "Total"), ("state", "Estado"),
                ("receipt_status", "Recepción"), ("bill_status", "Facturación"), ("tender_ref", "Concurso")]
        return xlsx_response(to_xlsx("Órdenes de compra", cols, rows, ctx.company.name), f"ordenes_compra_{date.today()}.xlsx")
    return rows


@router.get("/purchase-orders/{oid}")
def get_order(oid: int, ctx: Ctx = Depends(require("purchases.read"))):
    return order_dict(ctx, _get(ctx, oid))


def _save(ctx, data: OrderIn, po=None):
    po = svc.save_order(ctx.db, ctx.company, {**data.model_dump(exclude={"confirm"}), "branch_id": ctx.scope(data.branch_id),
                                              "lines": [l.model_dump() for l in data.lines]}, po, ctx.user.id)
    if data.confirm:
        svc.confirm_order(ctx.db, ctx.company, po, ctx.user.id)
    ctx.db.commit()
    return order_dict(ctx, po)


@router.post("/purchase-orders")
def create_order(data: OrderIn, ctx: Ctx = Depends(require("purchases.write"))):
    return _save(ctx, data)


@router.put("/purchase-orders/{oid}")
def update_order(oid: int, data: OrderIn, ctx: Ctx = Depends(require("purchases.write"))):
    return _save(ctx, data, _get(ctx, oid))


@router.post("/purchase-orders/{oid}/confirm")
def confirm(oid: int, ctx: Ctx = Depends(require("purchases.write"))):
    po = svc.confirm_order(ctx.db, ctx.company, _get(ctx, oid), ctx.user.id)
    ctx.db.commit()
    return order_dict(ctx, po)


class ReceiveIn(BaseModel):
    date: Date | None = None
    quantities: dict[int, Decimal] | None = None
    lots: dict[int, dict] | None = None


@router.post("/purchase-orders/{oid}/receive")
def receive(oid: int, data: ReceiveIn, ctx: Ctx = Depends(require("purchases.write"))):
    po = _get(ctx, oid)
    lots = {k: {"lot_name": v.get("lot_name"), "expiry_date": date.fromisoformat(v["expiry_date"]) if v.get("expiry_date") else None}
            for k, v in (data.lots or {}).items()}
    pk = svc.receive_order(ctx.db, ctx.company, po, data.date, data.quantities, lots, ctx.user.id)
    ctx.db.commit()
    return {"order": order_dict(ctx, po), "picking": to_dict(pk) if pk else None}


@router.post("/purchase-orders/{oid}/bill")
def bill(oid: int, data: dict | None = None, ctx: Ctx = Depends(require("purchases.write"))):
    ctx.require("invoices.post")
    po = _get(ctx, oid)
    d = date.fromisoformat(data["date"]) if data and data.get("date") else None
    inv = svc.bill_order(ctx.db, ctx.company, po, d, (data or {}).get("supplier_reference"), True, ctx.user.id)
    ctx.db.commit()
    return {"order": order_dict(ctx, po), "invoice_id": inv.id, "invoice_number": inv.number}


@router.post("/purchase-orders/{oid}/cancel")
def cancel(oid: int, ctx: Ctx = Depends(require("purchases.write"))):
    po = _get(ctx, oid)
    svc.cancel_order(ctx.db, po)
    ctx.db.commit()
    return order_dict(ctx, po)


@router.delete("/purchase-orders/{oid}")
def delete(oid: int, ctx: Ctx = Depends(require("purchases.write"))):
    po = _get(ctx, oid)
    if po.state not in ("draft", "cancelled", "rejected") or po.invoice_ids:
        raise BusinessError("Solo se eliminan solicitudes en borrador, rechazadas o anuladas sin documentos")
    ctx.db.delete(po)
    ctx.db.commit()
    return {"ok": True}


@router.get("/purchases/summary")
def summary(ctx: Ctx = Depends(require("purchases.read"))):
    cid = ctx.company_id
    cnt = lambda *w: ctx.db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.company_id == cid, *w))  # noqa
    return {"rfq": cnt(PurchaseOrder.state == "draft"), "to_approve": cnt(PurchaseOrder.state == "to_approve"),
            "to_receive": cnt(PurchaseOrder.state == "approved", PurchaseOrder.receipt_status != "full"),
            "to_bill": cnt(PurchaseOrder.state == "approved", PurchaseOrder.bill_status != "billed")}


@router.get("/purchases/reorder")
def reorder(ctx: Ctx = Depends(require("purchases.read"))):
    """Sugerencia de compra: productos bajo el mínimo, cantidad sugerida y proveedor habitual."""
    from ..models import PurchaseOrderLine
    from ..services.inventory import low_stock

    out = []
    for p in low_stock(ctx.db, ctx.company_id):
        incoming = ctx.db.scalar(select(func.coalesce(func.sum(PurchaseOrderLine.quantity - PurchaseOrderLine.qty_received), 0))
                                 .join(PurchaseOrder).where(PurchaseOrderLine.product_id == p.id,
                                                            PurchaseOrder.state.in_(("draft", "to_approve", "approved"))))
        need = max(float(p.min_stock) - float(p.qty_on_hand) - float(incoming), 0) + float(p.reorder_qty or 0)
        sup = ctx.db.get(Partner, p.supplier_id) if p.supplier_id else None
        out.append({"product_id": p.id, "code": p.code, "name": p.name, "qty_on_hand": p.qty_on_hand, "min_stock": p.min_stock,
                    "incoming": incoming, "suggested": round(need, 2), "supplier_id": p.supplier_id, "supplier": sup.name if sup else None,
                    "purchase_price": p.purchase_price})
    return out
