"""Compras y control de compras.

Flujo: solicitud de cotización (borrador) → confirmación (si la app Control de compras está activa y el monto supera el
límite del comprador o el general, pasa a «por aprobar») → aprobada → recepción (entrada al kardex y asiento Inventario /
Mercadería recibida por facturar) → factura del proveedor (asiento Mercadería recibida por facturar + IVA / CxP).
Servicios y consumibles se facturan directo al gasto configurado en el producto."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, Forbidden
from ..core.money import ZERO, D, money
from ..models import CompanyApp, Company, Invoice, Product, PurchaseOrder, PurchaseOrderLine, User
from . import inventory as inv_svc
from . import invoicing, ledger
from .apps import is_active
from .notify import notify, users_with
from .sales import _partner, compute_lines

DEFAULT_CONTROL = {"approval_limit": 50000, "buyer_limits": {}, "min_quotes_over": 0}  # 0 = sin exigencia de 3 cotizaciones


def control_settings(db: Session, cid: int) -> dict:
    r = db.scalar(select(CompanyApp).where(CompanyApp.company_id == cid, CompanyApp.app_code == "control_compras"))
    s = dict(DEFAULT_CONTROL)
    s.update({k: v for k, v in ((r.settings or {}) if r else {}).items() if k in DEFAULT_CONTROL})
    s["active"] = is_active(db, cid, "control_compras")
    return s


def save_control_settings(db: Session, cid: int, data: dict) -> dict:
    r = db.scalar(select(CompanyApp).where(CompanyApp.company_id == cid, CompanyApp.app_code == "control_compras"))
    if not r:
        raise BusinessError("Instale la aplicación Control de compras para configurarla")
    s = dict(r.settings or {})
    if data.get("approval_limit") is not None:
        if D(data["approval_limit"]) < 0:
            raise BusinessError("El límite no puede ser negativo")
        s["approval_limit"] = float(data["approval_limit"])
    if data.get("min_quotes_over") is not None:
        s["min_quotes_over"] = float(data["min_quotes_over"])
    if data.get("buyer_limits") is not None:
        s["buyer_limits"] = {str(k): float(v) for k, v in data["buyer_limits"].items() if v not in (None, "")}
    r.settings = s
    db.flush()
    return control_settings(db, cid)


def save_order(db: Session, company: Company, data: dict, po: PurchaseOrder | None = None, user_id=None, is_demo=False) -> PurchaseOrder:
    if po and po.state not in ("draft", "rejected"):
        raise BusinessError("Solo se pueden modificar órdenes en borrador o rechazadas")
    partner = _partner(db, company.id, data["partner_id"], "supplier")
    if not data.get("lines"):
        raise BusinessError("La orden debe tener al menos una línea")
    d = data.get("date") or date.today()
    if not po:
        po = PurchaseOrder(company_id=company.id, number=inv_svc.next_number(db, PurchaseOrder, company.id, "SC", d), created_by=user_id,
                           buyer_id=user_id, is_demo=is_demo, invoice_ids=[])
    po.partner_id = partner.id
    po.date = d
    po.expected_date = data.get("expected_date")
    po.currency_code = data.get("currency_code") or "NIO"
    ledger.get_rate(db, company.id, po.currency_code, d)
    po.warehouse_id = inv_svc.get_warehouse(db, company.id, data.get("warehouse_id"), company).id
    po.branch_id = data.get("branch_id")
    po.tender_ref = (data.get("tender_ref") or "").strip() or None
    po.supplier_reference = data.get("supplier_reference")
    po.notes = data.get("notes")
    po.withholding_codes = data.get("withholding_codes") or []
    if po.state == "rejected":
        po.state = "draft"
    po.lines.clear()
    db.flush()
    for l in data["lines"]:
        p = inv_svc.get_product(db, company.id, l["product_id"])
        price = l.get("unit_price")
        po.lines.append(PurchaseOrderLine(product_id=p.id, description=l.get("description") or p.name, quantity=D(l.get("quantity") or 1),
                                          unit_price=D(price if price is not None else p.purchase_price),
                                          discount_pct=D(l.get("discount_pct") or 0),
                                          tax_codes=l["tax_codes"] if l.get("tax_codes") is not None else (p.purchase_tax_codes or [])))
    compute_lines(db, company.id, po, po.lines)
    if po.amount_total <= 0:
        raise BusinessError("El total de la orden debe ser mayor que cero")
    db.add(po)
    db.flush()
    return po


def amount_nio(db, cid, po: PurchaseOrder) -> Decimal:
    return money(D(po.amount_untaxed) * ledger.get_rate(db, cid, po.currency_code, po.date))


def approval_limit_for(db: Session, cid: int, user_id) -> Decimal:
    s = control_settings(db, cid)
    if str(user_id) in (s.get("buyer_limits") or {}):
        return D(s["buyer_limits"][str(user_id)])
    return D(s["approval_limit"])


def confirm_order(db: Session, company: Company, po: PurchaseOrder, user_id=None) -> PurchaseOrder:
    if po.state != "draft":
        raise BusinessError("La orden ya fue confirmada, aprobada o anulada")
    s = control_settings(db, company.id)
    total = amount_nio(db, company.id, po)
    po.number = po.number.replace("SC/", "OC/", 1)
    if s["active"] and total > approval_limit_for(db, company.id, po.buyer_id or user_id):
        po.state = "to_approve"
        notify(db, company.id, users_with(db, company.id, "purchases.approve", exclude=user_id),
               f"Orden de compra {po.number} pendiente de aprobación", f"{po.partner.name}: C$ {total:,.2f} sin IVA",
               "/compras/aprobaciones", "warning", is_demo=po.is_demo)
    else:
        po.state = "approved"
        po.approved_by, po.approved_at = user_id, date.today()
        po.approval_note = "Aprobación automática (dentro del límite)" if s["active"] else None
    audit.log(db, "confirm", "PurchaseOrder", po.id, f"Orden {po.number} confirmada ({po.state}) por {po.amount_total:,.2f} {po.currency_code}",
              company_id=company.id)
    db.flush()
    return po


def approve(db: Session, company: Company, po: PurchaseOrder, user_id, approve_: bool, note: str | None = None, user: User | None = None):
    if po.state != "to_approve":
        raise BusinessError("La orden no está pendiente de aprobación")
    if user_id == po.buyer_id and not (user and user.is_superadmin):
        raise Forbidden("Quien solicita la compra no puede aprobar su propia orden (segregación de funciones)")
    s = control_settings(db, company.id)
    total = amount_nio(db, company.id, po)
    if s["min_quotes_over"] and total > D(s["min_quotes_over"]) and approve_:
        quotes = 0
        if po.tender_ref:
            quotes = len(db.scalars(select(PurchaseOrder.id).where(PurchaseOrder.company_id == company.id,
                                                                   PurchaseOrder.tender_ref == po.tender_ref)).all())
        if quotes < 3:
            raise BusinessError(f"Compras mayores a C$ {D(s['min_quotes_over']):,.2f} requieren al menos 3 cotizaciones con la misma "
                                f"referencia de concurso (esta orden tiene {quotes})")
    po.state = "approved" if approve_ else "rejected"
    po.approved_by, po.approved_at, po.approval_note = user_id, date.today(), note
    if approve_ and po.tender_ref:  # las demás cotizaciones del mismo concurso quedan descartadas
        for other in db.scalars(select(PurchaseOrder).where(PurchaseOrder.company_id == company.id, PurchaseOrder.tender_ref == po.tender_ref,
                                                            PurchaseOrder.id != po.id, PurchaseOrder.state.in_(("draft", "to_approve")))):
            other.state, other.approval_note = "cancelled", f"Descartada: se aprobó {po.number}"
    if po.buyer_id:
        notify(db, company.id, [po.buyer_id], f"Orden {po.number} {'aprobada' if approve_ else 'rechazada'}", note, "/compras/ordenes",
               "success" if approve_ else "warning", is_demo=po.is_demo)
    audit.log(db, "approve" if approve_ else "reject", "PurchaseOrder", po.id,
              f"Orden {po.number} {'aprobada' if approve_ else 'rechazada'}. {note or ''}".strip(), company_id=company.id)
    db.flush()
    return po


def _refresh(po: PurchaseOrder, db):
    stock = [l for l in po.lines if db.get(Product, l.product_id).kind == "product"]
    if not stock or not any(D(l.qty_received) > 0 for l in stock):
        po.receipt_status = "none" if stock else "full"
    elif all(D(l.qty_received) >= D(l.quantity) for l in stock):
        po.receipt_status = "full"
    else:
        po.receipt_status = "partial"
    if not any(D(l.qty_billed) > 0 for l in po.lines):
        po.bill_status = "no"
    elif all(D(l.qty_billed) >= D(l.quantity) for l in po.lines):
        po.bill_status = "billed"
    else:
        po.bill_status = "partial"
    if po.state == "approved" and po.receipt_status == "full" and po.bill_status == "billed":
        po.state = "done"


def receive_order(db: Session, company: Company, po: PurchaseOrder, d: date | None = None, quantities: dict | None = None,
                  lots: dict | None = None, user_id=None):
    """lots: {line_id: {"lot_name":..., "expiry_date":...}}"""
    if po.state != "approved":
        raise BusinessError("Solo se reciben órdenes aprobadas")
    d = d or date.today()
    wh = inv_svc.get_warehouse(db, company.id, po.warehouse_id, company)
    rate = ledger.get_rate(db, company.id, po.currency_code, d)
    items = []
    for l in po.lines:
        p = db.get(Product, l.product_id)
        if p.kind != "product":
            continue
        pending = D(l.quantity) - D(l.qty_received)
        q = D((quantities or {}).get(l.id, 0)) if quantities is not None else pending
        if q <= 0:
            continue
        if q > pending:
            raise BusinessError(f"{l.description}: no puede recibir más de lo pendiente ({pending:,.2f})")
        unit = D(l.unit_price) * (1 - D(l.discount_pct) / 100) * rate
        lot = (lots or {}).get(l.id) or {}
        items.append({"product": p, "quantity": q, "unit_cost_nio": unit, "lot_name": lot.get("lot_name"),
                      "expiry_date": lot.get("expiry_date"), "line": l})
    if not items:
        raise BusinessError("No hay productos almacenables pendientes de recibir")
    pk = inv_svc.receive(db, company, wh, d, items, partner=po.partner, reference=po.number, origin_model="PurchaseOrder",
                         origin_id=po.id, branch_id=po.branch_id, is_demo=po.is_demo, user_id=user_id)
    for it in items:
        it["line"].qty_received = D(it["line"].qty_received) + D(it["quantity"])
        p = it["product"]
        p.purchase_price = money(D(it["line"].unit_price) * rate)
    _refresh(po, db)
    db.flush()
    return pk


def bill_order(db: Session, company: Company, po: PurchaseOrder, d: date | None = None, supplier_reference=None, post=True,
               user_id=None) -> Invoice:
    if po.state not in ("approved", "done"):
        raise BusinessError("Solo se facturan órdenes aprobadas")
    d = d or date.today()
    lines, todo = [], []
    for l in po.lines:
        p = db.get(Product, l.product_id)
        base = D(l.qty_received) if p.kind == "product" else D(l.quantity)
        q = base - D(l.qty_billed)
        if q <= 0:
            continue
        lines.append({"description": l.description, "account_id": inv_svc.expense_account(db, company, p).id, "quantity": q,
                      "unit_price": l.unit_price, "discount_pct": l.discount_pct, "tax_codes": l.tax_codes, "product_ref": p.code,
                      "product_id": p.id})
        todo.append((l, q))
    if not lines:
        raise BusinessError("No hay cantidades por facturar: reciba primero la mercadería")
    inv = invoicing.save_invoice(db, company, {"move_type": "in_invoice", "partner_id": po.partner_id, "date": d,
                                               "currency_code": po.currency_code, "branch_id": po.branch_id, "lines": lines,
                                               "supplier_reference": supplier_reference or po.supplier_reference,
                                               "withholding_codes": po.withholding_codes or [], "expense_category": "compra",
                                               "warehouse_id": po.warehouse_id, "source_model": "PurchaseOrder", "source_id": po.id,
                                               "notes": f"Orden de compra {po.number}"}, user_id=user_id, is_demo=po.is_demo)
    if post:
        invoicing.post_invoice(db, company, inv, user_id)
    for l, q in todo:
        l.qty_billed = D(l.qty_billed) + q
    po.invoice_ids = list(po.invoice_ids or []) + [inv.id]
    _refresh(po, db)
    db.flush()
    return inv


def cancel_order(db: Session, po: PurchaseOrder):
    if po.state == "cancelled":
        raise BusinessError("La orden ya está anulada")
    if any(D(l.qty_received) > 0 or D(l.qty_billed) > 0 for l in po.lines):
        raise BusinessError("La orden tiene recepciones o facturas: anule primero esos documentos")
    po.state = "cancelled"
    db.flush()


def compare(db: Session, cid: int, tender_ref: str) -> dict:
    """Cuadro comparativo de cotizaciones con la misma referencia de concurso (precio por producto y total)."""
    orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.company_id == cid, PurchaseOrder.tender_ref == tender_ref)
                        .order_by(PurchaseOrder.id)).all()
    if not orders:
        raise BusinessError("No hay cotizaciones con esa referencia")
    products: dict[int, dict] = {}
    for o in orders:
        rate = ledger.get_rate(db, cid, o.currency_code, o.date)
        for l in o.lines:
            p = products.setdefault(l.product_id, {"product_id": l.product_id, "description": l.description, "offers": {}})
            p["offers"][o.id] = {"quantity": l.quantity, "unit_price_nio": money(D(l.unit_price) * (1 - D(l.discount_pct) / 100) * rate)}
    for p in products.values():
        if p["offers"]:
            best = min(p["offers"].items(), key=lambda kv: kv[1]["unit_price_nio"])
            p["best_order_id"] = best[0]
    totals = {o.id: money(D(o.amount_untaxed) * ledger.get_rate(db, cid, o.currency_code, o.date)) for o in orders}
    best_total = min(totals, key=totals.get)
    return {"tender_ref": tender_ref, "orders": [{"id": o.id, "number": o.number, "partner": o.partner.name, "state": o.state,
                                                  "currency_code": o.currency_code, "expected_date": o.expected_date,
                                                  "total_nio": totals[o.id], "best": o.id == best_total} for o in orders],
            "products": list(products.values())}
