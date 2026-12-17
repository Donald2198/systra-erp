"""API de Ventas: cotizaciones, pedidos, despachos, facturación, listas de precios, comisiones y análisis."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import NotFound
from ..core.money import D, money
from ..models import Invoice, InvoiceLine, Partner, Picking, Pricelist, Product, SaleOrder, User, Warehouse
from ..services import sales as svc
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(tags=["Ventas"])


class LineIn(BaseModel):
    product_id: int
    description: str | None = None
    quantity: Decimal = Field(Decimal(1), gt=0)
    unit_price: Decimal | None = Field(None, ge=0)
    discount_pct: Decimal | None = Field(None, ge=0, le=100)
    tax_codes: list[str] | None = None


class OrderIn(BaseModel):
    partner_id: int
    date: Date
    validity_date: Date | None = None
    currency_code: str = "NIO"
    warehouse_id: int | None = None
    branch_id: int | None = None
    pricelist_id: int | None = None
    salesperson_id: int | None = None
    commission_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    lead_id: int | None = None
    address: str | None = None
    notes: str | None = None
    lines: list[LineIn]
    confirm: bool = False


def order_dict(ctx: Ctx, so: SaleOrder, full=True):
    d = to_dict(so, partner_name=so.partner.name, partner_ruc=so.partner.ruc)
    if so.salesperson_id:
        u = ctx.db.get(User, so.salesperson_id)
        d["salesperson_name"] = u.full_name if u else None
    if full:
        prods = {p.id: p for p in ctx.db.scalars(select(Product).where(Product.id.in_([l.product_id for l in so.lines])))}
        d["lines"] = [to_dict(l, product_code=prods[l.product_id].code, product_kind=prods[l.product_id].kind, uom=prods[l.product_id].uom,
                              available=prods[l.product_id].qty_on_hand) for l in so.lines]
        d["invoices"] = [{"id": i.id, "number": i.number, "date": i.date, "state": i.state, "payment_state": i.payment_state,
                          "amount_total": i.amount_total, "amount_residual": i.amount_residual}
                         for i in ctx.db.scalars(select(Invoice).where(Invoice.id.in_(so.invoice_ids or [0])))]
        d["pickings"] = [to_dict(p) for p in ctx.db.scalars(select(Picking).where(Picking.company_id == ctx.company_id,
                                                                                  Picking.origin_model == "SaleOrder", Picking.origin_id == so.id))]
        d["credit"] = svc.credit_check(ctx.db, ctx.company, so) if so.state in ("draft", "sent") else None
        w = ctx.db.get(Warehouse, so.warehouse_id) if so.warehouse_id else None
        d["warehouse"] = w.name if w else None
    return d


def _get(ctx, oid) -> SaleOrder:
    so = ctx.db.get(SaleOrder, oid)
    if not so or so.company_id != ctx.company_id:
        raise NotFound("Pedido de venta")
    return ctx.check_branch(so, "Pedido") if so.branch_id else so


@router.get("/sale-orders")
def list_orders(q: str | None = None, state: str | None = None, partner_id: int | None = None, quotations: bool | None = None,
                to_invoice: bool = False, to_deliver: bool = False, date_from: date | None = None, date_to: date | None = None,
                format: str | None = None, limit: int = Query(300, le=3000), ctx: Ctx = Depends(require("sales.read"))):
    s = select(SaleOrder).where(SaleOrder.company_id == ctx.company_id)
    if q:
        s = s.join(Partner).where(or_(SaleOrder.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%")))
    if state:
        s = s.where(SaleOrder.state == state)
    if quotations is True:
        s = s.where(SaleOrder.state.in_(("draft", "sent")))
    elif quotations is False:
        s = s.where(SaleOrder.state.in_(("confirmed", "done")))
    if to_invoice:
        s = s.where(SaleOrder.state == "confirmed", SaleOrder.invoice_status != "invoiced")
    if to_deliver:
        s = s.where(SaleOrder.state == "confirmed", SaleOrder.delivery_status != "full")
    if partner_id:
        s = s.where(SaleOrder.partner_id == partner_id)
    if ctx.branch_id:
        s = s.where(SaleOrder.branch_id == ctx.branch_id)
    if date_from:
        s = s.where(SaleOrder.date >= date_from)
    if date_to:
        s = s.where(SaleOrder.date <= date_to)
    rows = [order_dict(ctx, o, False) for o in ctx.db.scalars(s.order_by(SaleOrder.date.desc(), SaleOrder.id.desc()).limit(limit))]
    if format == "xlsx":
        cols = [("number", "Número"), ("date", "Fecha"), ("partner_name", "Cliente"), ("salesperson_name", "Vendedor"), ("currency_code", "Moneda"),
                ("amount_untaxed", "Subtotal"), ("amount_tax", "IVA"), ("amount_total", "Total"), ("state", "Estado"),
                ("delivery_status", "Entrega"), ("invoice_status", "Facturación")]
        return xlsx_response(to_xlsx("Pedidos de venta", cols, rows, ctx.company.name), f"pedidos_venta_{date.today()}.xlsx")
    return rows


@router.get("/sale-orders/{oid}")
def get_order(oid: int, ctx: Ctx = Depends(require("sales.read"))):
    return order_dict(ctx, _get(ctx, oid))


@router.post("/sale-orders")
def create_order(data: OrderIn, ctx: Ctx = Depends(require("sales.write"))):
    so = svc.save_order(ctx.db, ctx.company, {**data.model_dump(exclude={"confirm"}), "branch_id": ctx.scope(data.branch_id),
                                              "lines": [l.model_dump() for l in data.lines]}, user_id=ctx.user.id)
    if data.confirm:
        ctx.require("sales.confirm")
        svc.confirm_order(ctx.db, ctx.company, so, ctx.user.id)
    ctx.db.commit()
    return order_dict(ctx, so)


@router.put("/sale-orders/{oid}")
def update_order(oid: int, data: OrderIn, ctx: Ctx = Depends(require("sales.write"))):
    so = svc.save_order(ctx.db, ctx.company, {**data.model_dump(exclude={"confirm"}), "branch_id": ctx.scope(data.branch_id),
                                              "lines": [l.model_dump() for l in data.lines]}, _get(ctx, oid), ctx.user.id)
    if data.confirm:
        ctx.require("sales.confirm")
        svc.confirm_order(ctx.db, ctx.company, so, ctx.user.id)
    ctx.db.commit()
    return order_dict(ctx, so)


@router.post("/sale-orders/{oid}/send")
def mark_sent(oid: int, ctx: Ctx = Depends(require("sales.write"))):
    so = _get(ctx, oid)
    if so.state == "draft":
        so.state = "sent"
    ctx.db.commit()
    return order_dict(ctx, so)


@router.post("/sale-orders/{oid}/confirm")
def confirm(oid: int, data: dict | None = None, ctx: Ctx = Depends(require("sales.confirm"))):
    override = bool((data or {}).get("override_credit"))
    if override:
        ctx.require("sales.credit_override")
    svc.confirm_order(ctx.db, ctx.company, _get(ctx, oid), ctx.user.id, override)
    ctx.db.commit()
    return order_dict(ctx, _get(ctx, oid))


class DeliverIn(BaseModel):
    date: Date | None = None
    quantities: dict[int, Decimal] | None = None
    lots: dict[int, int] | None = None


@router.post("/sale-orders/{oid}/deliver")
def deliver(oid: int, data: DeliverIn, ctx: Ctx = Depends(require("sales.confirm"))):
    so = _get(ctx, oid)
    pk = svc.deliver_order(ctx.db, ctx.company, so, data.date, data.quantities, data.lots, ctx.user.id)
    ctx.db.commit()
    return {"order": order_dict(ctx, so), "picking": to_dict(pk) if pk else None}


@router.post("/sale-orders/{oid}/invoice")
def invoice(oid: int, data: dict | None = None, ctx: Ctx = Depends(require("sales.confirm"))):
    ctx.require("invoices.post")
    so = _get(ctx, oid)
    d = date.fromisoformat(data["date"]) if data and data.get("date") else None
    inv = svc.invoice_order(ctx.db, ctx.company, so, d, True, ctx.user.id)
    ctx.db.commit()
    return {"order": order_dict(ctx, so), "invoice_id": inv.id, "invoice_number": inv.number}


@router.post("/sale-orders/{oid}/cancel")
def cancel(oid: int, ctx: Ctx = Depends(require("sales.write"))):
    so = _get(ctx, oid)
    svc.cancel_order(ctx.db, so)
    ctx.db.commit()
    return order_dict(ctx, so)


@router.delete("/sale-orders/{oid}")
def delete(oid: int, ctx: Ctx = Depends(require("sales.write"))):
    so = _get(ctx, oid)
    if so.state not in ("draft", "sent", "cancelled") or so.invoice_ids:
        from ..core.errors import BusinessError
        raise BusinessError("Solo se eliminan cotizaciones o pedidos anulados sin documentos")
    ctx.db.delete(so)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ listas de precios
class PricelistIn(BaseModel):
    name: str = Field(min_length=1)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    active: bool = True


@router.get("/pricelists")
def pricelists(ctx: Ctx = Depends(require("sales.read"))):
    return [to_dict(p) for p in ctx.db.scalars(select(Pricelist).where(Pricelist.company_id == ctx.company_id).order_by(Pricelist.name))]


@router.post("/pricelists")
def create_pricelist(data: PricelistIn, ctx: Ctx = Depends(require("sales.confirm"))):
    p = Pricelist(company_id=ctx.company_id, **data.model_dump())
    ctx.db.add(p)
    ctx.db.commit()
    return to_dict(p)


@router.put("/pricelists/{pid}")
def update_pricelist(pid: int, data: PricelistIn, ctx: Ctx = Depends(require("sales.confirm"))):
    p = ctx.db.get(Pricelist, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Lista de precios")
    for k, v in data.model_dump().items():
        setattr(p, k, v)
    ctx.db.commit()
    return to_dict(p)


# ------------------------------------------------------------------ reportes
@router.get("/sales/commissions")
def commissions(date_from: date, date_to: date, ctx: Ctx = Depends(require("sales.read"))):
    return svc.commissions(ctx.db, ctx.company_id, date_from, date_to)


@router.get("/sales/analysis")
def analysis(date_from: date, date_to: date, ctx: Ctx = Depends(require("sales.read"))):
    """Ventas facturadas (sin IVA, C$) por producto, cliente y mes, con margen bruto según el costo de lo despachado."""
    s = (select(InvoiceLine, Invoice).join(Invoice, InvoiceLine.invoice_id == Invoice.id)
         .where(Invoice.company_id == ctx.company_id, Invoice.state == "posted", Invoice.move_type.in_(("out_invoice", "out_refund")),
                Invoice.date >= date_from, Invoice.date <= date_to))
    prods = {p.code: p for p in ctx.db.scalars(select(Product).where(Product.company_id == ctx.company_id))}
    by_prod, by_cust, by_month = {}, {}, {}
    total = cost = prod_total = Decimal(0)
    for l, inv in ctx.db.execute(s):
        sign = -1 if inv.move_type == "out_refund" else 1
        amt = money(D(l.subtotal) * D(inv.exchange_rate)) * sign
        p = prods.get(l.product_ref) if l.product_ref else None
        c = money(D(l.quantity) * D(p.avg_cost)) * sign if p and p.kind == "product" else Decimal(0)
        key = p.code if p else "(sin producto)"
        r = by_prod.setdefault(key, {"code": key, "name": p.name if p else l.description, "quantity": Decimal(0), "amount": Decimal(0), "cost": Decimal(0)})
        r["quantity"] += D(l.quantity) * sign
        r["amount"] += amt
        r["cost"] += c
        pc = by_cust.setdefault(inv.partner_id, {"partner_id": inv.partner_id, "name": inv.partner.name, "amount": Decimal(0)})
        pc["amount"] += amt
        m = inv.date.strftime("%Y-%m")
        by_month[m] = by_month.get(m, Decimal(0)) + amt
        total += amt
        cost += c
        if p and p.kind == "product":
            prod_total += amt
    for r in by_prod.values():
        has_cost = r["code"] in prods and prods[r["code"]].kind == "product"
        r["margin"] = money(r["amount"] - r["cost"]) if has_cost else None
        r["margin_pct"] = round(float(r["margin"] / r["amount"] * 100), 1) if has_cost and r["amount"] else None
    pm = money(prod_total - cost)
    return {"total": money(total), "product_total": money(prod_total), "cost_estimate": money(cost), "margin": pm,
            "margin_pct": round(float(pm / prod_total * 100), 1) if prod_total else None,
            "by_product": sorted(by_prod.values(), key=lambda r: -r["amount"]), "by_customer": sorted(by_cust.values(), key=lambda r: -r["amount"])[:20],
            "by_month": [{"month": k, "amount": money(v)} for k, v in sorted(by_month.items())],
            "note": "El margen se calcula solo sobre productos inventariables (servicios y facturas sin producto no tienen costo). El costo se estima con el costo promedio vigente; el costo contable exacto está en el kardex y en la cuenta Costo de ventas."}


@router.get("/sales/summary")
def summary(ctx: Ctx = Depends(require("sales.read"))):
    cid = ctx.company_id
    cnt = lambda *w: ctx.db.scalar(select(func.count()).select_from(SaleOrder).where(SaleOrder.company_id == cid, *w))  # noqa
    return {"quotations": cnt(SaleOrder.state.in_(("draft", "sent"))),
            "to_deliver": cnt(SaleOrder.state == "confirmed", SaleOrder.delivery_status != "full"),
            "to_invoice": cnt(SaleOrder.state == "confirmed", SaleOrder.invoice_status != "invoiced"),
            "confirmed_month": money(ctx.db.scalar(select(func.coalesce(func.sum(SaleOrder.amount_untaxed), 0)).where(
                SaleOrder.company_id == cid, SaleOrder.state.in_(("confirmed", "done")),
                SaleOrder.date >= date.today().replace(day=1))))}
