"""Devoluciones de ventas y de compras (v0.7).

Una devolución es el movimiento FÍSICO de la mercadería y se registra por separado de su documento financiero:

* Devolución de venta (el cliente devuelve): reingreso a la bodega de origen (mercadería en buen estado) o a la bodega de
  productos dañados, al costo con que salió; asiento Inventario / Costo de ventas. Genera la nota de crédito a cliente
  (vinculada a la factura original), que disminuye la cuenta por cobrar; si la factura ya estaba pagada queda un saldo a
  favor del cliente, que se reembolsa desde Tesorería (cobro/pago) cuando efectivamente se entrega el dinero.
* Devolución de compra (devolvemos al proveedor): salida de bodega al costo promedio. Genera la nota de crédito de
  proveedor, que disminuye la cuenta por pagar (o deja un saldo a favor de la empresa); la diferencia entre el costo
  promedio y el precio de compra devuelto va a pérdida/ganancia por ajustes de inventario.

Cada devolución guarda la factura original, las líneas y cantidades, el motivo, el movimiento de bodega, el asiento y la
nota de crédito, de modo que nunca se devuelve más de lo facturado ni se mueve el inventario dos veces.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import (Company, Invoice, InvoiceLine, JournalEntry, Lot, Picking, Product, ReturnOrder, StockMove, Warehouse)
from . import inventory as inv_svc
from . import invoicing, ledger

SALE_REASONS = {"return": "Devolución de mercadería", "damaged": "Producto dañado o rechazado", "billing_error": "Error de facturación",
                "other": "Otro motivo"}
PURCHASE_REASONS = {"return": "Mercadería devuelta", "damaged": "Producto dañado", "billing_error": "Diferencia en factura de compra",
                    "other": "Otro motivo"}


def _number(db: Session, cid: int, prefix: str, d: date) -> str:
    p = f"{prefix}/{d.year}/"
    n = db.scalar(select(func.count()).select_from(ReturnOrder).where(ReturnOrder.company_id == cid, ReturnOrder.number.like(f"{p}%"))) + 1
    while db.scalar(select(ReturnOrder.id).where(ReturnOrder.company_id == cid, ReturnOrder.number == f"{p}{n:05d}")):
        n += 1
    return f"{p}{n:05d}"


def returned_qty(db: Session, invoice_id: int) -> dict[int, Decimal]:
    """Cantidades ya devueltas por línea de la factura original (devoluciones vigentes)."""
    out: dict[int, Decimal] = {}
    for r in db.scalars(select(ReturnOrder).where(ReturnOrder.invoice_id == invoice_id, ReturnOrder.state == "done")):
        for l in r.lines or []:
            k = int(l["invoice_line_id"])
            out[k] = out.get(k, ZERO) + D(l["quantity"])
    return out


def line_product(db: Session, cid: int, l: InvoiceLine) -> Product | None:
    if l.product_id:
        return db.get(Product, l.product_id)
    if l.product_ref:  # facturas anteriores a v0.7: el producto se identificaba por su código
        return db.scalar(select(Product).where(Product.company_id == cid, Product.code == l.product_ref))
    return None


def returnable_lines(db: Session, inv: Invoice) -> list[dict]:
    done = returned_qty(db, inv.id)
    out = []
    for l in inv.lines:
        p = line_product(db, inv.company_id, l)
        if not p:
            continue
        pending = D(l.quantity) - done.get(l.id, ZERO)
        out.append({"invoice_line_id": l.id, "product_id": p.id, "code": p.code, "name": l.description, "kind": p.kind, "uom": l.uom or p.uom,
                    "invoiced": D(l.quantity), "returned": done.get(l.id, ZERO), "returnable": max(pending, ZERO),
                    "unit_price": D(l.unit_price), "discount_pct": D(l.discount_pct), "tax_codes": l.tax_codes})
    return out


def damaged_warehouse(db: Session, company: Company, like: Warehouse) -> Warehouse:
    """Bodega de productos dañados (una por empresa): la mercadería devuelta en mal estado no queda disponible para la venta."""
    w = db.scalar(select(Warehouse).where(Warehouse.company_id == company.id, Warehouse.code == "AVER"))
    if not w:
        w = Warehouse(company_id=company.id, code="AVER", name="Productos dañados / averías", branch_id=like.branch_id,
                      address="Ubicación de mercadería devuelta en mal estado (no disponible para la venta)")
        db.add(w)
        db.flush()
    if not w.active:
        w.active = True
    return w


def _original_moves(db: Session, inv: Invoice, product_id: int) -> list[StockMove]:
    s = select(StockMove).where(StockMove.company_id == inv.company_id, StockMove.product_id == product_id, StockMove.quantity < 0)
    if inv.picking_id:
        s = s.where(StockMove.picking_id == inv.picking_id)
    elif inv.source_model and inv.source_id:
        s = s.where(StockMove.origin_model == inv.source_model, StockMove.origin_id == inv.source_id)
    else:
        return []
    return list(db.scalars(s.order_by(StockMove.seq)))


def _source_warehouse(db: Session, company: Company, inv: Invoice, wid: int | None) -> Warehouse:
    if wid:
        return inv_svc.get_warehouse(db, company.id, wid)
    if inv.warehouse_id:
        return inv_svc.get_warehouse(db, company.id, inv.warehouse_id)
    from ..models import PosOrder, PosSession, PurchaseOrder, SaleOrder

    src = {"SaleOrder": SaleOrder, "PurchaseOrder": PurchaseOrder}.get(inv.source_model or "")
    if src and inv.source_id:
        doc = db.get(src, inv.source_id)
        if doc and doc.warehouse_id:
            return inv_svc.get_warehouse(db, company.id, doc.warehouse_id)
    if inv.source_model == "PosOrder" and inv.source_id:
        o = db.get(PosOrder, inv.source_id)
        if o:
            return inv_svc.get_warehouse(db, company.id, db.get(PosSession, o.session_id).warehouse_id)
    return inv_svc.default_warehouse(db, company)


def _validate_lines(db: Session, inv: Invoice, lines: list[dict]) -> list[tuple[InvoiceLine, Product, Decimal, dict]]:
    by_id = {l.id: l for l in inv.lines}
    done = returned_qty(db, inv.id)
    out, seen = [], set()
    for x in lines or []:
        q = D(x.get("quantity") or 0)
        if q <= 0:
            continue
        lid = int(x["invoice_line_id"])
        if lid in seen:
            raise BusinessError("Una línea de la factura aparece dos veces en la devolución")
        seen.add(lid)
        il = by_id.get(lid)
        if not il:
            raise BusinessError("La línea indicada no pertenece a la factura original")
        p = line_product(db, inv.company_id, il)
        if not p:
            raise BusinessError(f"«{il.description}» no es un producto del catálogo de Inventarios: use una nota de crédito sin devolución")
        pending = D(il.quantity) - done.get(il.id, ZERO)
        if q > pending:
            raise BusinessError(f"{p.code}: no puede devolver {q:,.2f}; facturado {D(il.quantity):,.2f}, ya devuelto "
                                f"{done.get(il.id, ZERO):,.2f}")
        out.append((il, p, q, x))
    if not out:
        raise BusinessError("Indique al menos un producto y la cantidad a devolver")
    return out


def _credit_note(db, company, inv: Invoice, items, mt: str, reason: str, d: date, notes: str | None, ret: ReturnOrder, user_id):
    lines = [{"product_id": p.id, "description": il.description, "account_id": il.account_id, "cost_center_id": il.cost_center_id,
              "quantity": q, "unit_price": il.unit_price, "discount_pct": il.discount_pct, "tax_codes": list(il.tax_codes or []),
              "uom": il.uom, "origin_line_id": il.id} for il, p, q, _ in items]
    note = invoicing.save_invoice(db, company, {
        "move_type": mt, "partner_id": inv.partner_id, "date": d, "due_date": d, "currency_code": inv.currency_code,
        "branch_id": inv.branch_id, "refund_of_id": inv.id, "reason": "damaged" if reason == "damaged" else (
            "billing_error" if reason == "billing_error" else "return"),
        "withholding_codes": list(inv.withholding_codes or []), "supplier_reference": None,
        "source_model": "ReturnOrder", "source_id": ret.id, "lines": lines,
        "notes": f"Devolución {ret.number} de la factura {inv.number}" + (f". {notes}" if notes else "")},
        user_id=user_id, is_demo=inv.is_demo)
    invoicing.post_invoice(db, company, note, user_id)
    return note


def sale_return(db: Session, company: Company, data: dict, user_id=None) -> ReturnOrder:
    """data: invoice_id, date, reason, notes, warehouse_id (opcional), lines[{invoice_line_id, quantity, condition good/damaged}],
    refund {bank_account_id, method, reference} (opcional: reembolso inmediato del saldo a favor), pos_order_id (opcional)."""
    inv = db.get(Invoice, data["invoice_id"])
    if not inv or inv.company_id != company.id:
        raise NotFound("Factura")
    if inv.move_type != "out_invoice" or inv.state != "posted":
        raise BusinessError("Solo se registran devoluciones de facturas de venta validadas")
    reason = data.get("reason") or "return"
    if reason not in SALE_REASONS:
        raise BusinessError("Motivo de devolución inválido")
    d = data.get("date") or date.today()
    ledger.check_period_open(db, company.id, d)
    items = _validate_lines(db, inv, data.get("lines") or [])
    wh = _source_warehouse(db, company, inv, data.get("warehouse_id"))
    ret = ReturnOrder(company_id=company.id, number=_number(db, company.id, "DV", d), kind="sale", invoice_id=inv.id,
                      partner_id=inv.partner_id, warehouse_id=wh.id, branch_id=inv.branch_id, date=d, reason=reason,
                      notes=data.get("notes"), lines=[], state="done", created_by=user_id, is_demo=inv.is_demo,
                      pos_order_id=data.get("pos_order_id"))
    db.add(ret)
    db.flush()
    amounts: dict[int, Decimal] = {}
    moves, plines, rlines, total = [], [], [], ZERO
    for il, p, q, x in items:
        cond = x.get("condition") or ("damaged" if reason == "damaged" else "good")
        if cond not in ("good", "damaged"):
            raise BusinessError("Estado de la mercadería inválido (bueno o dañado)")
        unit_cost, value, lot_name, target = ZERO, ZERO, None, None
        if p.kind == "product":
            orig = _original_moves(db, inv, p.id)
            oq = -sum((D(m.quantity) for m in orig), ZERO)
            unit_cost = (-sum((D(m.value) for m in orig), ZERO) / oq) if oq > 0 else D(p.avg_cost)
            lot = next((db.get(Lot, m.lot_id) for m in orig if m.lot_id), None)
            lot_name = lot.name if lot else (f"DEV-{ret.number}" if p.tracking == "lot" else None)
            target = damaged_warehouse(db, company, wh) if cond == "damaged" else wh
            ms = inv_svc.stock_in(db, company, p, target, q, unit_cost, d, "return_in", lot_name, lot.expiry_date if lot else None,
                                  reference=ret.number, description=f"Devolución de cliente {ret.number} ({inv.number})",
                                  partner_id=inv.partner_id, origin_model="ReturnOrder", origin_id=ret.id, is_demo=inv.is_demo,
                                  user_id=user_id)
            value = sum((D(m.value) for m in ms), ZERO)
            amounts[inv_svc.inventory_account(db, company, p).id] = amounts.get(inv_svc.inventory_account(db, company, p).id, ZERO) + value
            amounts[inv_svc.cogs_account(db, company, p).id] = amounts.get(inv_svc.cogs_account(db, company, p).id, ZERO) - value
            moves += ms
            total += value
            plines.append({"product_id": p.id, "code": p.code, "name": p.name, "quantity": str(q), "lot": lot_name,
                           "warehouse": target.name, "condition": cond})
        rlines.append({"invoice_line_id": il.id, "product_id": p.id, "code": p.code, "name": il.description, "quantity": str(q),
                       "condition": cond, "unit_cost": str(money(unit_cost)), "value": str(money(value)),
                       "warehouse_id": target.id if target else None, "unit_price": str(il.unit_price)})
    ret.lines = rlines
    if moves:
        entry = inv_svc.post_stock_entry(db, company, d, f"Devolución de venta {ret.number} - {inv.partner.name}", amounts,
                                         reference=ret.number, origin_model="ReturnOrder", origin_id=ret.id, partner_id=inv.partner_id,
                                         branch_id=inv.branch_id, is_demo=inv.is_demo, user_id=user_id)
        for m in moves:
            m.entry_id = entry.id if entry else None
        pk = inv_svc.create_picking(db, company, "in", wh, d, plines, partner_id=inv.partner_id, origin_model="ReturnOrder",
                                    origin_id=ret.id, origin_number=ret.number, value=total, entry_id=entry.id if entry else None,
                                    is_demo=inv.is_demo)
        for m in moves:
            m.picking_id = pk.id
        ret.picking_id, ret.entry_id = pk.id, entry.id if entry else None
    note = _credit_note(db, company, inv, items, "out_refund", reason, d, data.get("notes"), ret, user_id)
    ret.credit_note_id = note.id
    refund = data.get("refund")
    if refund and refund.get("bank_account_id") and D(note.amount_residual) > 0:
        invoicing.register_payment(db, company, {
            "payment_type": "outbound", "partner_id": inv.partner_id, "bank_account_id": refund["bank_account_id"], "date": d,
            "allocations": [{"invoice_id": note.id, "amount": note.amount_residual}], "apply_withholdings": False,
            "method": refund.get("method") or "cash", "reference": refund.get("reference") or ret.number,
            "notes": f"Reembolso de la devolución {ret.number}", "branch_id": inv.branch_id}, user_id, is_demo=inv.is_demo)
    audit.log(db, "create", "ReturnOrder", ret.id, f"Devolución de venta {ret.number} de la factura {inv.number}: "
              f"nota de crédito {note.number} por {D(note.amount_total):,.2f} {note.currency_code}", company_id=company.id)
    db.flush()
    return ret


def purchase_return(db: Session, company: Company, data: dict, user_id=None) -> ReturnOrder:
    """data: invoice_id (factura de compra), date, reason, notes, warehouse_id (opcional), lines[{invoice_line_id, quantity}]."""
    inv = db.get(Invoice, data["invoice_id"])
    if not inv or inv.company_id != company.id:
        raise NotFound("Factura")
    if inv.move_type != "in_invoice" or inv.state != "posted":
        raise BusinessError("Solo se registran devoluciones de facturas de compra validadas")
    reason = data.get("reason") or "return"
    if reason not in PURCHASE_REASONS:
        raise BusinessError("Motivo de devolución inválido")
    d = data.get("date") or date.today()
    ledger.check_period_open(db, company.id, d)
    items = _validate_lines(db, inv, data.get("lines") or [])
    wh = _source_warehouse(db, company, inv, data.get("warehouse_id"))
    ret = ReturnOrder(company_id=company.id, number=_number(db, company.id, "DC", d), kind="purchase", invoice_id=inv.id,
                      partner_id=inv.partner_id, warehouse_id=wh.id, branch_id=inv.branch_id, date=d, reason=reason,
                      notes=data.get("notes"), lines=[], state="done", created_by=user_id, is_demo=inv.is_demo)
    db.add(ret)
    db.flush()
    amounts: dict[int, Decimal] = {}
    moves, plines, rlines, total = [], [], [], ZERO
    rate = D(inv.exchange_rate)
    for il, p, q, _ in items:
        value = ZERO
        refund_nio = money(q * D(il.unit_price) * (1 - D(il.discount_pct) / 100) * rate)
        if p.kind == "product":
            ms = inv_svc.stock_out(db, company, p, wh, q, d, "return_out", reference=ret.number,
                                   description=f"Devolución a proveedor {ret.number} ({inv.number})", partner_id=inv.partner_id,
                                   origin_model="ReturnOrder", origin_id=ret.id, is_demo=inv.is_demo, user_id=user_id)
            value = -sum((D(m.value) for m in ms), ZERO)
            inv_acc = inv_svc.inventory_account(db, company, p).id
            amounts[inv_acc] = amounts.get(inv_acc, ZERO) - value
            amounts[il.account_id] = amounts.get(il.account_id, ZERO) + refund_nio
            diff = value - refund_nio  # costo que sale de bodega − crédito recibido del proveedor
            if diff:
                acc = inv_svc.ops_account(db, company, "adjust_loss" if diff > 0 else "adjust_gain").id
                amounts[acc] = amounts.get(acc, ZERO) + diff
            moves += ms
            total += value
            for m in ms:
                plines.append({"product_id": p.id, "code": p.code, "name": p.name, "quantity": str(-D(m.quantity)),
                               "lot": db.get(Lot, m.lot_id).name if m.lot_id else None})
        rlines.append({"invoice_line_id": il.id, "product_id": p.id, "code": p.code, "name": il.description, "quantity": str(q),
                       "condition": "returned", "unit_cost": str(money(value / q)) if q else "0", "value": str(money(value)),
                       "warehouse_id": wh.id, "unit_price": str(il.unit_price)})
    ret.lines = rlines
    if moves:
        entry = inv_svc.post_stock_entry(db, company, d, f"Devolución a proveedor {ret.number} - {inv.partner.name}", amounts,
                                         reference=ret.number, origin_model="ReturnOrder", origin_id=ret.id, partner_id=inv.partner_id,
                                         branch_id=inv.branch_id, is_demo=inv.is_demo, user_id=user_id)
        for m in moves:
            m.entry_id = entry.id if entry else None
        pk = inv_svc.create_picking(db, company, "out", wh, d, plines, partner_id=inv.partner_id, origin_model="ReturnOrder",
                                    origin_id=ret.id, origin_number=ret.number, value=total, entry_id=entry.id if entry else None,
                                    address=inv.partner.address, is_demo=inv.is_demo)
        pk.shipping_state = "delivered"
        for m in moves:
            m.picking_id = pk.id
        ret.picking_id, ret.entry_id = pk.id, entry.id if entry else None
    note = _credit_note(db, company, inv, items, "in_refund", reason, d, data.get("notes"), ret, user_id)
    ret.credit_note_id = note.id
    audit.log(db, "create", "ReturnOrder", ret.id, f"Devolución de compra {ret.number} de la factura {inv.number}: "
              f"nota de crédito de proveedor {note.number} por {D(note.amount_total):,.2f} {note.currency_code}", company_id=company.id)
    db.flush()
    return ret


def cancel_return(db: Session, company: Company, ret: ReturnOrder, user_id=None):
    if ret.state != "done":
        raise BusinessError("La devolución ya está anulada")
    note = db.get(Invoice, ret.credit_note_id) if ret.credit_note_id else None
    if note and note.state == "posted":
        invoicing.cancel_invoice(db, note, user_id, f"Anulación de la devolución {ret.number}", from_return=True)
    if ret.picking_id:
        pk = db.get(Picking, ret.picking_id)
        if pk and pk.state == "done":
            inv_svc.reverse_picking(db, company, pk, user_id)
    elif ret.entry_id:
        ledger.reverse_entry(db, db.get(JournalEntry, ret.entry_id), None, f"Anulación {ret.number}", user_id)
    ret.state = "cancelled"
    audit.log(db, "cancel", "ReturnOrder", ret.id, f"Devolución {ret.number} anulada", company_id=company.id)
    db.flush()
