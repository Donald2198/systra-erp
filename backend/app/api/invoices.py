from datetime import date
from datetime import date as _Date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import (Account, Invoice, InvoiceReconciliation, Partner, Payment, Picking, Product, ReturnOrder, StockQuant, User,
                      Warehouse)
from ..services import invoicing
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(tags=["Facturación, CxC y CxP"])


class InvLineIn(BaseModel):
    description: str | None = None
    account_id: int | None = None  # opcional si la línea lleva producto (se toma la cuenta configurada del producto)
    product_id: int | None = None
    uom: str | None = None
    origin_line_id: int | None = None
    cost_center_id: int | None = None
    quantity: Decimal = Field(Decimal(1), gt=0)
    unit_price: Decimal | None = Field(None, ge=0)  # sin precio y con producto: precio de venta/compra del producto
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    tax_codes: list[str] | None = None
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
    reason: str | None = None
    warehouse_id: int | None = None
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
        prods = {p.id: p for p in ctx.db.scalars(select(Product).where(Product.id.in_([l.product_id for l in inv.lines if l.product_id])))}
        for ld in d["lines"]:
            p = prods.get(ld.get("product_id"))
            ld["product_name"] = p.name if p else None
            ld["product_kind"] = p.kind if p else None
        wh = ctx.db.get(Warehouse, inv.warehouse_id) if inv.warehouse_id else None
        d["warehouse_name"] = wh.name if wh else None
        pk = ctx.db.get(Picking, inv.picking_id) if inv.picking_id else None
        d["picking"] = {"id": pk.id, "number": pk.number, "state": pk.state} if pk else None
        d["source_label"] = {"SaleOrder": "Pedido de venta", "PurchaseOrder": "Orden de compra", "PosOrder": "Ticket de punto de venta",
                             "ReturnOrder": "Devolución"}.get(inv.source_model or "")
        d["reason_label"] = invoicing.REASONS.get(inv.reason or "")
        orig = ctx.db.get(Invoice, inv.refund_of_id) if inv.refund_of_id else None
        d["refund_of"] = {"id": orig.id, "number": orig.number, "date": orig.date, "amount_total": orig.amount_total} if orig else None
        d["notes_issued"] = [{"id": n.id, "number": n.number, "move_type": n.move_type, "type_label": invoicing.TYPE_LABELS[n.move_type],
                              "date": n.date, "amount_total": n.amount_total, "state": n.state, "reason_label": invoicing.REASONS.get(n.reason or "")}
                             for n in ctx.db.scalars(select(Invoice).where(Invoice.refund_of_id == inv.id).order_by(Invoice.id))]
        recs = invoicing.reconciliations_of(ctx.db, inv)
        d["reconciliations"] = []
        for r in recs:
            other = ctx.db.get(Invoice, r.debit_id if r.credit_id == inv.id else r.credit_id)
            d["reconciliations"].append({"id": r.id, "date": r.date, "amount": r.amount, "document_id": other.id, "document": other.number,
                                         "type_label": invoicing.TYPE_LABELS[other.move_type]})
        d["returns"] = [{"id": r.id, "number": r.number, "date": r.date, "state": r.state, "kind": r.kind}
                        for r in ctx.db.scalars(select(ReturnOrder).where((ReturnOrder.invoice_id == inv.id) | (ReturnOrder.credit_note_id == inv.id)))]
        u = ctx.db.get(User, inv.created_by) if inv.created_by else None
        d["created_by_name"] = u.full_name if u else None
        d["partner_address"] = inv.partner.address
        d["stock_check"] = invoicing.stock_check(ctx.db, ctx.company, inv) if inv.state == "draft" else []
    return d


def _get_inv(ctx, iid) -> Invoice:
    inv = ctx.db.get(Invoice, iid)
    if not inv or inv.company_id != ctx.company_id:
        raise NotFound("Factura")
    return inv


@router.get("/invoices")
def list_invoices(kind: str = Query("sale", pattern="^(sale|purchase|all)$"), q: str | None = None, state: str | None = None,
                  move_types: str | None = None, refund_of_id: int | None = None,
                  payment_state: str | None = None, partner_id: int | None = None, date_from: date | None = None,
                  date_to: date | None = None, overdue: bool = False, format: str | None = None, limit: int = Query(200, le=2000),
                  offset: int = 0, ctx: Ctx = Depends(require("invoices.read"))):
    s = select(Invoice).where(Invoice.company_id == ctx.company_id)
    if kind == "sale":
        s = s.where(Invoice.move_type.in_(invoicing.OUT_TYPES))
    elif kind == "purchase":
        s = s.where(Invoice.move_type.in_(invoicing.IN_TYPES))
    if move_types:
        s = s.where(Invoice.move_type.in_([t for t in move_types.split(",") if t in invoicing.TYPE_LABELS]))
    if refund_of_id:
        s = s.where(Invoice.refund_of_id == refund_of_id)
    if q:
        s = s.join(Partner).where(or_(Invoice.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%"), Invoice.supplier_reference.ilike(f"%{q}%"),
                                      Partner.ruc.ilike(f"%{q}%")))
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


@router.get("/invoices/products")
def search_products(q: str | None = None, kind: str | None = None, warehouse_id: int | None = None, category: str | None = None,
                    limit: int = Query(30, le=200), ctx: Ctx = Depends(require("invoices.read"))):
    """Buscador de productos y servicios del catálogo de Inventarios para las líneas de factura: código interno, nombre,
    código de barras, categoría, tipo, existencias por bodega y sucursal."""
    s = select(Product).where(Product.company_id == ctx.company_id, Product.active.is_(True))
    if q:
        t = q.strip()
        s = s.where(or_(Product.code.ilike(f"%{t}%"), Product.name.ilike(f"%{t}%"), Product.barcode == t, Product.barcode.ilike(f"{t}%"),
                        Product.category.ilike(f"%{t}%")))
    if kind:
        s = s.where(Product.kind == kind)
    if category:
        s = s.where(Product.category == category)
    prods = ctx.db.scalars(s.order_by(Product.name).limit(limit)).all()
    whs = {w.id: w for w in ctx.db.scalars(select(Warehouse).where(Warehouse.company_id == ctx.company_id))}
    quants: dict[int, dict[int, Decimal]] = {}
    if prods:
        for pid, wid, qty in ctx.db.execute(select(StockQuant.product_id, StockQuant.warehouse_id, func.sum(StockQuant.quantity)).where(
                StockQuant.company_id == ctx.company_id, StockQuant.product_id.in_([p.id for p in prods]))
                .group_by(StockQuant.product_id, StockQuant.warehouse_id)):
            quants.setdefault(pid, {})[wid] = qty
    from ..models import Branch
    branches = {b.id: b.name for b in ctx.db.scalars(select(Branch).where(Branch.company_id == ctx.company_id))}
    out = []
    for p in prods:
        stock = [{"warehouse_id": wid, "warehouse": whs[wid].name, "branch": branches.get(whs[wid].branch_id), "quantity": q}
                 for wid, q in (quants.get(p.id) or {}).items() if wid in whs and q]
        out.append({"id": p.id, "code": p.code, "name": p.name, "barcode": p.barcode, "category": p.category, "kind": p.kind,
                    "uom": p.uom, "sale_price": p.sale_price, "purchase_price": p.purchase_price, "sale_tax_codes": p.sale_tax_codes or [],
                    "purchase_tax_codes": p.purchase_tax_codes or [], "qty_on_hand": p.qty_on_hand,
                    "qty_in_warehouse": (quants.get(p.id) or {}).get(warehouse_id) if warehouse_id else None, "stock": stock,
                    "income_account_id": invoicing_income_account(ctx, p)})
    return out


def invoicing_income_account(ctx: Ctx, p: Product):
    from ..services import inventory as inv_svc
    try:
        return inv_svc.income_account(ctx.db, ctx.company, p).id
    except BusinessError:
        return None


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


class ReconcileIn(BaseModel):
    credit_id: int  # nota de crédito / saldo a favor
    debit_id: int  # factura o nota de débito
    amount: Decimal = Field(gt=0)
    date: _Date | None = None


@router.post("/invoices/reconcile")
def reconcile(data: ReconcileIn, ctx: Ctx = Depends(require("payments.write"))):
    """Aplica una nota de crédito (o un saldo a favor) contra una factura o nota de débito del mismo tercero."""
    credit, debit = _get_inv(ctx, data.credit_id), _get_inv(ctx, data.debit_id)
    r = invoicing.reconcile(ctx.db, ctx.company, credit, debit, data.amount, data.date, ctx.user.id)
    ctx.db.commit()
    return {"id": r.id, "credit": inv_dict(ctx, credit, False), "debit": inv_dict(ctx, debit, False)}


@router.post("/invoices/reconciliations/{rid}/cancel")
def unreconcile(rid: int, ctx: Ctx = Depends(require("payments.write"))):
    r = ctx.db.get(InvoiceReconciliation, rid)
    if not r or r.company_id != ctx.company_id:
        raise NotFound("Aplicación")
    invoicing.unreconcile(ctx.db, r, ctx.user.id)
    ctx.db.commit()
    return {"ok": True}


@router.get("/invoices/{iid}/returnable")
def returnable(iid: int, ctx: Ctx = Depends(require("invoices.read"))):
    from ..services import returns
    inv = ctx.check_branch(_get_inv(ctx, iid), "Factura")
    return {"invoice": inv_dict(ctx, inv, False), "lines": returns.returnable_lines(ctx.db, inv)}


@router.get("/invoice-reasons")
def reasons(ctx: Ctx = Depends(require("invoices.read"))):
    return {"reasons": invoicing.REASONS, "types": invoicing.TYPE_LABELS}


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
