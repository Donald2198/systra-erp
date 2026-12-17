"""Producción (listas de materiales y órdenes de fabricación) y logística (flota, rutas y entregas)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Bom, Company, DeliveryRoute, Picking, Product, ProductionOrder, Vehicle
from . import inventory as inv_svc


# ------------------------------------------------------------------ listas de materiales
def save_bom(db: Session, company: Company, data: dict, bom: Bom | None = None, is_demo=False) -> Bom:
    p = inv_svc.get_product(db, company.id, data["product_id"])
    if p.kind != "product":
        raise BusinessError("Solo se fabrican productos almacenables")
    comps = data.get("components") or []
    if not comps:
        raise BusinessError("La lista de materiales necesita al menos un componente")
    clean = []
    for c in comps:
        cp = inv_svc.get_product(db, company.id, c["product_id"])
        if cp.id == p.id:
            raise BusinessError("Un producto no puede ser componente de sí mismo")
        if D(c.get("quantity") or 0) <= 0:
            raise BusinessError(f"Cantidad inválida para el componente {cp.code}")
        clean.append({"product_id": cp.id, "quantity": str(D(c["quantity"]))})
    q = D(data.get("quantity") or 1)
    if q <= 0:
        raise BusinessError("La cantidad producida por la lista debe ser mayor que cero")
    if not p.inventory_account_id and D(p.qty_on_hand) == 0:  # el producto fabricado se valora como producto terminado
        p.inventory_account_id = inv_svc.ops_account(db, company, "finished_goods").id
    bom = bom or Bom(company_id=company.id, is_demo=is_demo)
    bom.product_id, bom.quantity, bom.components = p.id, q, clean
    bom.name = data.get("name") or f"LdM {p.name}"
    bom.labor_cost = money(data.get("labor_cost") or 0)
    bom.notes = data.get("notes")
    bom.active = data.get("active", True)
    db.add(bom)
    db.flush()
    return bom


def requirements(db: Session, cid: int, bom: Bom, quantity) -> list[dict]:
    factor = D(quantity) / D(bom.quantity)
    out = []
    for c in bom.components:
        p = db.get(Product, c["product_id"])
        need = inv_svc.qty(D(c["quantity"]) * factor)
        out.append({"product_id": p.id, "code": p.code, "name": p.name, "uom": p.uom, "required": need, "available": p.qty_on_hand,
                    "avg_cost": p.avg_cost, "cost": money(need * D(p.avg_cost)), "short": p.kind == "product" and D(p.qty_on_hand) < need})
    return out


def create_order(db: Session, company: Company, data: dict, user_id=None, is_demo=False) -> ProductionOrder:
    bom = db.get(Bom, data["bom_id"])
    if not bom or bom.company_id != company.id:
        raise NotFound("Lista de materiales")
    q = D(data.get("quantity") or 0)
    if q <= 0:
        raise BusinessError("Indique la cantidad a producir")
    wh = inv_svc.get_warehouse(db, company.id, data.get("warehouse_id"), company)
    d = data.get("date") or date.today()
    po = ProductionOrder(company_id=company.id, number=inv_svc.next_number(db, ProductionOrder, company.id, "OP", d), bom_id=bom.id,
                         product_id=bom.product_id, quantity=q, warehouse_id=wh.id, date=d, lot_name=data.get("lot_name"),
                         expiry_date=data.get("expiry_date"), notes=data.get("notes"), created_by=user_id, is_demo=is_demo,
                         labor_cost=money(D(bom.labor_cost) * q / D(bom.quantity)))
    db.add(po)
    db.flush()
    return po


def produce(db: Session, company: Company, po: ProductionOrder, d: date | None = None, user_id=None) -> ProductionOrder:
    """Consume componentes al costo promedio, ingresa el producto terminado al costo total y contabiliza:
    Inventario producto terminado / Inventario de componentes + Mano de obra y CIF aplicados."""
    if po.state != "draft":
        raise BusinessError("La orden ya fue producida o anulada")
    d = d or po.date
    bom = db.get(Bom, po.bom_id)
    wh = inv_svc.get_warehouse(db, company.id, po.warehouse_id)
    fp = db.get(Product, po.product_id)
    ctx = dict(reference=po.number, origin_model="ProductionOrder", origin_id=po.id, is_demo=po.is_demo, user_id=user_id)
    amounts: dict[int, Decimal] = {}
    moves, material = [], ZERO
    for r in requirements(db, company.id, bom, po.quantity):
        cp = db.get(Product, r["product_id"])
        if cp.kind == "product":
            ms = inv_svc.stock_out(db, company, cp, wh, r["required"], d, "production_out", description=f"Consumo {po.number}", **ctx)
            v = -sum((D(m.value) for m in ms), ZERO)
            inv_svc._add(amounts, inv_svc.inventory_account(db, company, cp).id, -v)
            moves += ms
        else:  # consumibles: se cargan al costo de referencia contra su cuenta de gasto
            v = money(D(r["required"]) * D(cp.purchase_price))
            if v:
                inv_svc._add(amounts, inv_svc.expense_account(db, company, cp).id, -v)
        material += v
    labor = money(po.labor_cost)
    if labor:
        inv_svc._add(amounts, inv_svc.ops_account(db, company, "production_applied").id, -labor)
    total = money(material + labor)
    unit = (total / D(po.quantity)).quantize(Decimal("0.000001"))
    ins = inv_svc.stock_in(db, company, fp, wh, po.quantity, unit, d, "production_in", po.lot_name, po.expiry_date,
                           description=f"Producción {po.number}", **ctx)
    inv_svc._add(amounts, inv_svc.inventory_account(db, company, fp).id, sum((D(m.value) for m in ins), ZERO))
    moves += ins
    entry = inv_svc.post_stock_entry(db, company, d, f"Orden de producción {po.number} - {fp.name}", amounts, reference=po.number,
                                     origin_model="ProductionOrder", origin_id=po.id, branch_id=wh.branch_id, is_demo=po.is_demo,
                                     user_id=user_id)
    inv_svc._link(db, moves, entry)
    po.material_cost, po.total_cost, po.unit_cost = money(material), total, unit
    po.entry_id = entry.id if entry else None
    po.state, po.date = "done", d
    audit.log(db, "produce", "ProductionOrder", po.id, f"{po.number}: {po.quantity:,.2f} {fp.uom} de {fp.name} a C$ {unit:,.4f} c/u",
              company_id=company.id)
    db.flush()
    return po


# ------------------------------------------------------------------ logística
def save_route(db: Session, company: Company, data: dict, route: DeliveryRoute | None = None, is_demo=False) -> DeliveryRoute:
    if route and route.state != "planned":
        raise BusinessError("Solo se modifican rutas planificadas")
    d = data.get("date") or date.today()
    v = None
    if data.get("vehicle_id"):
        v = db.get(Vehicle, data["vehicle_id"])
        if not v or v.company_id != company.id:
            raise NotFound("Vehículo")
    route = route or DeliveryRoute(company_id=company.id, number=inv_svc.next_number(db, DeliveryRoute, company.id, "RUTA", d), is_demo=is_demo)
    route.date, route.vehicle_id = d, v.id if v else None
    route.driver_name = data.get("driver_name") or (v.driver_name if v else None)
    route.zone, route.notes = data.get("zone"), data.get("notes")
    db.add(route)
    db.flush()
    ids = data.get("picking_ids")
    if ids is not None:
        for pk in db.scalars(select(Picking).where(Picking.company_id == company.id, Picking.route_id == route.id)):
            if pk.id not in ids:
                pk.route_id = None
        weight = ZERO
        for pid in ids:
            pk = db.get(Picking, pid)
            if not pk or pk.company_id != company.id or pk.kind != "out" or pk.state != "done":
                raise BusinessError("Despacho inválido para la ruta")
            if pk.shipping_state not in ("pending", "failed") and pk.route_id != route.id:
                raise BusinessError(f"El despacho {pk.number} ya está en ruta o entregado")
            pk.route_id, pk.shipping_state = route.id, "pending"
            weight += D(pk.weight_kg)
        if v and D(v.capacity_kg) > 0 and weight > D(v.capacity_kg):
            raise BusinessError(f"La carga ({weight:,.1f} kg) excede la capacidad del vehículo {v.plate} ({D(v.capacity_kg):,.1f} kg)")
    db.flush()
    return route


def start_route(db: Session, company: Company, route: DeliveryRoute):
    if route.state != "planned":
        raise BusinessError("La ruta ya salió o fue cerrada")
    pks = db.scalars(select(Picking).where(Picking.route_id == route.id)).all()
    if not pks:
        raise BusinessError("Asigne despachos a la ruta antes de iniciarla")
    for pk in pks:
        pk.shipping_state = "in_route"
    route.state = "in_transit"
    db.flush()


def confirm_delivery(db: Session, company: Company, pk: Picking, delivered: bool, received_by=None, notes=None):
    if pk.kind != "out" or pk.state != "done":
        raise BusinessError("Despacho inválido")
    if pk.shipping_state not in ("in_route", "pending"):
        raise BusinessError("El despacho ya fue cerrado")
    if delivered and not (received_by or "").strip():
        raise BusinessError("Indique quién recibió la mercadería")
    pk.shipping_state = "delivered" if delivered else "failed"
    pk.received_by, pk.delivery_notes = received_by, notes
    pk.delivered_at = datetime.now(timezone.utc) if delivered else None
    if pk.route_id:
        route = db.get(DeliveryRoute, pk.route_id)
        if not delivered:
            pk.route_id = None
        db.flush()
        pending = db.scalars(select(Picking.id).where(Picking.route_id == route.id, Picking.shipping_state.in_(("in_route", "pending")))).all()
        if route.state == "in_transit" and not pending:
            route.state = "done"
    db.flush()
