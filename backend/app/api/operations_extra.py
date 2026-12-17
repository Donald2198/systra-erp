"""APIs de Lotes y vencimientos, Código de barras, Logística y Producción (cada router se activa con su aplicación)."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Bom, DeliveryRoute, Lot, Picking, Product, ProductionOrder, StockMove, StockQuant, Vehicle, Warehouse
from ..services import inventory as inv_svc
from ..services import production as svc
from .common import to_dict
from .inventory import MOVE_LABELS, picking_dict, prod_dict

lots_router = APIRouter(tags=["Lotes y vencimientos"])
barcode_router = APIRouter(tags=["Código de barras"])
logistics_router = APIRouter(tags=["Logística"])
production_router = APIRouter(tags=["Producción"])


# ------------------------------------------------------------------ lotes
@lots_router.get("/lots")
def list_lots(q: str | None = None, product_id: int | None = None, with_stock: bool = False, ctx: Ctx = Depends(require("products.read"))):
    qty = (select(StockQuant.lot_id, func.sum(StockQuant.quantity).label("q")).where(StockQuant.company_id == ctx.company_id)
           .group_by(StockQuant.lot_id).subquery())
    s = (select(Lot, Product, qty.c.q).join(Product, Lot.product_id == Product.id).outerjoin(qty, qty.c.lot_id == Lot.id)
         .where(Lot.company_id == ctx.company_id))
    if q:
        s = s.where(or_(Lot.name.ilike(f"%{q}%"), Product.name.ilike(f"%{q}%"), Product.code.ilike(f"%{q}%")))
    if product_id:
        s = s.where(Lot.product_id == product_id)
    if with_stock:
        s = s.where(qty.c.q > 0)
    today = date.today()
    return [to_dict(l, code=p.code, product=p.name, quantity=q or 0, value=round(float(q or 0) * float(p.avg_cost), 2),
                    days_left=(l.expiry_date - today).days if l.expiry_date else None,
                    status=("expired" if l.expiry_date and l.expiry_date < today else
                            "soon" if l.expiry_date and (l.expiry_date - today).days <= 60 else "ok"))
            for l, p, q in ctx.db.execute(s.order_by(Lot.expiry_date.is_(None), Lot.expiry_date, Lot.id))]


@lots_router.get("/lots/{lid}/trace")
def trace(lid: int, ctx: Ctx = Depends(require("products.read"))):
    """Trazabilidad del lote: de qué proveedor/producción vino y a qué clientes salió."""
    lot = ctx.db.get(Lot, lid)
    if not lot or lot.company_id != ctx.company_id:
        raise NotFound("Lote")
    from ..models import Partner
    p = ctx.db.get(Product, lot.product_id)
    whs = {w.id: w.code for w in ctx.db.scalars(select(Warehouse).where(Warehouse.company_id == ctx.company_id))}
    moves = []
    for m in ctx.db.scalars(select(StockMove).where(StockMove.lot_id == lot.id).order_by(StockMove.date, StockMove.seq)):
        partner = ctx.db.get(Partner, m.partner_id) if m.partner_id else None
        moves.append(to_dict(m, type_label=MOVE_LABELS.get(m.move_type, m.move_type), warehouse=whs.get(m.warehouse_id),
                             partner=partner.name if partner else None))
    stock = [{"warehouse": whs.get(q.warehouse_id), "quantity": q.quantity} for q in
             ctx.db.scalars(select(StockQuant).where(StockQuant.lot_id == lot.id, StockQuant.quantity != 0))]
    return {"lot": to_dict(lot), "product": prod_dict(p), "moves": moves, "stock": stock}


class LotIn(BaseModel):
    expiry_date: Date | None = None
    notes: str | None = None


@lots_router.put("/lots/{lid}")
def update_lot(lid: int, data: LotIn, ctx: Ctx = Depends(require("products.write"))):
    lot = ctx.db.get(Lot, lid)
    if not lot or lot.company_id != ctx.company_id:
        raise NotFound("Lote")
    lot.expiry_date, lot.notes = data.expiry_date, data.notes
    ctx.db.commit()
    return to_dict(lot)


@lots_router.get("/lots-alerts")
def lot_alerts(days: int = 60, ctx: Ctx = Depends(require("products.read"))):
    return inv_svc.expiring_lots(ctx.db, ctx.company_id, days)


# ------------------------------------------------------------------ código de barras
@barcode_router.get("/barcode/lookup")
def lookup(code: str, ctx: Ctx = Depends(require("products.read"))):
    r = inv_svc.lookup(ctx.db, ctx.company_id, code)
    p = r["product"]
    return {"product": prod_dict(p, stock=inv_svc.stock_by_warehouse(ctx.db, ctx.company_id, p.id)),
            "lot": to_dict(r["lot"]) if r["lot"] else None, "valid_ean13": inv_svc.valid_ean13(p.barcode or "")}


@barcode_router.post("/barcode/assign-missing")
def assign_missing(ctx: Ctx = Depends(require("products.write"))):
    n = 0
    for p in ctx.db.scalars(select(Product).where(Product.company_id == ctx.company_id, Product.barcode.is_(None),
                                                  Product.kind != "service").order_by(Product.id)):
        p.barcode = inv_svc.generate_barcode(ctx.db, ctx.company_id)
        ctx.db.flush()
        n += 1
    ctx.db.commit()
    return {"assigned": n}


class CountIn(BaseModel):
    warehouse_id: int
    date: Date
    reason: str = "Conteo con lector de código de barras"
    counts: dict[str, Decimal]  # código de barras/código/lote -> cantidad contada


@barcode_router.post("/barcode/count")
def count(data: CountIn, ctx: Ctx = Depends(require("stock.write"))):
    """Conteo físico por escaneo: convierte las lecturas en un ajuste de inventario."""
    items = {}
    for code, q in data.counts.items():
        r = inv_svc.lookup(ctx.db, ctx.company_id, code)
        key = (r["product"].id, r["lot"].name if r["lot"] else None)
        if r["product"].tracking == "lot" and not r["lot"]:
            raise BusinessError(f"{r['product'].code} se controla por lote: escanee el código del lote")
        items[key] = items.get(key, Decimal(0)) + Decimal(q)
    wh = inv_svc.get_warehouse(ctx.db, ctx.company_id, data.warehouse_id)
    res = inv_svc.adjust(ctx.db, ctx.company, wh, data.date, [{"product_id": k[0], "lot_name": k[1], "counted_qty": v}
                                                             for k, v in items.items()], data.reason, user_id=ctx.user.id)
    ctx.db.commit()
    return res


# ------------------------------------------------------------------ logística
class VehicleIn(BaseModel):
    plate: str = Field(min_length=1)
    description: str = Field(min_length=1)
    capacity_kg: Decimal = Field(Decimal(0), ge=0)
    driver_name: str | None = None
    active: bool = True


@logistics_router.get("/vehicles")
def vehicles(ctx: Ctx = Depends(require("logistics.read"))):
    return [to_dict(v) for v in ctx.db.scalars(select(Vehicle).where(Vehicle.company_id == ctx.company_id).order_by(Vehicle.plate))]


@logistics_router.post("/vehicles")
def create_vehicle(data: VehicleIn, ctx: Ctx = Depends(require("logistics.write"))):
    v = Vehicle(company_id=ctx.company_id, **data.model_dump())
    ctx.db.add(v)
    ctx.db.commit()
    return to_dict(v)


@logistics_router.put("/vehicles/{vid}")
def update_vehicle(vid: int, data: VehicleIn, ctx: Ctx = Depends(require("logistics.write"))):
    v = ctx.db.get(Vehicle, vid)
    if not v or v.company_id != ctx.company_id:
        raise NotFound("Vehículo")
    for k, val in data.model_dump().items():
        setattr(v, k, val)
    ctx.db.commit()
    return to_dict(v)


def route_dict(ctx, r: DeliveryRoute, full=False):
    v = ctx.db.get(Vehicle, r.vehicle_id) if r.vehicle_id else None
    pks = ctx.db.scalars(select(Picking).where(Picking.route_id == r.id).order_by(Picking.id)).all()
    d = to_dict(r, vehicle=f"{v.plate} · {v.description}" if v else None, stops=len(pks),
                delivered=sum(1 for p in pks if p.shipping_state == "delivered"),
                weight_kg=sum((p.weight_kg or 0) for p in pks), capacity_kg=v.capacity_kg if v else None)
    if full:
        d["pickings"] = [picking_dict(ctx.db, p) for p in pks]
    return d


def _route(ctx, rid) -> DeliveryRoute:
    r = ctx.db.get(DeliveryRoute, rid)
    if not r or r.company_id != ctx.company_id:
        raise NotFound("Ruta")
    return r


@logistics_router.get("/routes")
def routes(state: str | None = None, ctx: Ctx = Depends(require("logistics.read"))):
    s = select(DeliveryRoute).where(DeliveryRoute.company_id == ctx.company_id)
    if state:
        s = s.where(DeliveryRoute.state == state)
    return [route_dict(ctx, r) for r in ctx.db.scalars(s.order_by(DeliveryRoute.date.desc(), DeliveryRoute.id.desc()).limit(300))]


@logistics_router.get("/routes/{rid}")
def get_route(rid: int, ctx: Ctx = Depends(require("logistics.read"))):
    return route_dict(ctx, _route(ctx, rid), True)


class RouteIn(BaseModel):
    date: Date
    vehicle_id: int | None = None
    driver_name: str | None = None
    zone: str | None = None
    notes: str | None = None
    picking_ids: list[int] | None = None


@logistics_router.post("/routes")
def create_route(data: RouteIn, ctx: Ctx = Depends(require("logistics.write"))):
    r = svc.save_route(ctx.db, ctx.company, data.model_dump())
    ctx.db.commit()
    return route_dict(ctx, r, True)


@logistics_router.put("/routes/{rid}")
def update_route(rid: int, data: RouteIn, ctx: Ctx = Depends(require("logistics.write"))):
    r = svc.save_route(ctx.db, ctx.company, data.model_dump(), _route(ctx, rid))
    ctx.db.commit()
    return route_dict(ctx, r, True)


@logistics_router.post("/routes/{rid}/start")
def start_route(rid: int, ctx: Ctx = Depends(require("logistics.write"))):
    r = _route(ctx, rid)
    svc.start_route(ctx.db, ctx.company, r)
    ctx.db.commit()
    return route_dict(ctx, r, True)


@logistics_router.post("/routes/{rid}/cancel")
def cancel_route(rid: int, ctx: Ctx = Depends(require("logistics.write"))):
    r = _route(ctx, rid)
    if r.state != "planned":
        raise BusinessError("Solo se anulan rutas que no han salido")
    for p in ctx.db.scalars(select(Picking).where(Picking.route_id == r.id)):
        p.route_id = None
    r.state = "cancelled"
    ctx.db.commit()
    return route_dict(ctx, r)


class DeliveryIn(BaseModel):
    delivered: bool = True
    received_by: str | None = None
    notes: str | None = None


@logistics_router.post("/deliveries/{pid}/confirm")
def confirm_delivery(pid: int, data: DeliveryIn, ctx: Ctx = Depends(require("logistics.write"))):
    pk = ctx.db.get(Picking, pid)
    if not pk or pk.company_id != ctx.company_id:
        raise NotFound("Despacho")
    svc.confirm_delivery(ctx.db, ctx.company, pk, data.delivered, data.received_by, data.notes)
    ctx.db.commit()
    return picking_dict(ctx.db, pk)


@logistics_router.get("/logistics/summary")
def logistics_summary(ctx: Ctx = Depends(require("logistics.read"))):
    cnt = lambda *w: ctx.db.scalar(select(func.count()).select_from(Picking).where(Picking.company_id == ctx.company_id,  # noqa
                                                                                   Picking.kind == "out", Picking.state == "done", *w))
    return {"pending": cnt(Picking.shipping_state == "pending", Picking.route_id.is_(None)),
            "planned": cnt(Picking.shipping_state == "pending", Picking.route_id.is_not(None)),
            "in_route": cnt(Picking.shipping_state == "in_route"), "failed": cnt(Picking.shipping_state == "failed"),
            "delivered": cnt(Picking.shipping_state == "delivered")}


# ------------------------------------------------------------------ producción
class Component(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)


class BomIn(BaseModel):
    product_id: int
    name: str | None = None
    quantity: Decimal = Field(Decimal(1), gt=0)
    components: list[Component]
    labor_cost: Decimal = Field(Decimal(0), ge=0)
    notes: str | None = None
    active: bool = True


def bom_dict(ctx, b: Bom):
    p = ctx.db.get(Product, b.product_id)
    reqs = svc.requirements(ctx.db, ctx.company_id, b, b.quantity)
    material = sum(float(r["cost"]) for r in reqs)
    return to_dict(b, product_code=p.code, product_name=p.name, uom=p.uom, lines=reqs, material_cost=round(material, 2),
                   unit_cost_estimate=round((material + float(b.labor_cost)) / float(b.quantity), 4))


@production_router.get("/boms")
def boms(ctx: Ctx = Depends(require("production.read"))):
    return [bom_dict(ctx, b) for b in ctx.db.scalars(select(Bom).where(Bom.company_id == ctx.company_id).order_by(Bom.id))]


@production_router.post("/boms")
def create_bom(data: BomIn, ctx: Ctx = Depends(require("production.write"))):
    b = svc.save_bom(ctx.db, ctx.company, {**data.model_dump(), "components": [c.model_dump() for c in data.components]})
    ctx.db.commit()
    return bom_dict(ctx, b)


@production_router.put("/boms/{bid}")
def update_bom(bid: int, data: BomIn, ctx: Ctx = Depends(require("production.write"))):
    b = ctx.db.get(Bom, bid)
    if not b or b.company_id != ctx.company_id:
        raise NotFound("Lista de materiales")
    b = svc.save_bom(ctx.db, ctx.company, {**data.model_dump(), "components": [c.model_dump() for c in data.components]}, b)
    ctx.db.commit()
    return bom_dict(ctx, b)


def mo_dict(ctx, o: ProductionOrder, full=False):
    p = ctx.db.get(Product, o.product_id)
    w = ctx.db.get(Warehouse, o.warehouse_id)
    d = to_dict(o, product_code=p.code, product_name=p.name, uom=p.uom, warehouse=w.name if w else None)
    if full:
        d["requirements"] = svc.requirements(ctx.db, ctx.company_id, ctx.db.get(Bom, o.bom_id), o.quantity)
    return d


def _mo(ctx, oid) -> ProductionOrder:
    o = ctx.db.get(ProductionOrder, oid)
    if not o or o.company_id != ctx.company_id:
        raise NotFound("Orden de producción")
    return o


@production_router.get("/production-orders")
def mos(state: str | None = None, ctx: Ctx = Depends(require("production.read"))):
    s = select(ProductionOrder).where(ProductionOrder.company_id == ctx.company_id)
    if state:
        s = s.where(ProductionOrder.state == state)
    return [mo_dict(ctx, o) for o in ctx.db.scalars(s.order_by(ProductionOrder.date.desc(), ProductionOrder.id.desc()).limit(300))]


@production_router.get("/production-orders/{oid}")
def get_mo(oid: int, ctx: Ctx = Depends(require("production.read"))):
    return mo_dict(ctx, _mo(ctx, oid), True)


class MoIn(BaseModel):
    bom_id: int
    quantity: Decimal = Field(gt=0)
    warehouse_id: int | None = None
    date: Date
    lot_name: str | None = None
    expiry_date: Date | None = None
    notes: str | None = None
    produce: bool = False


@production_router.post("/production-orders")
def create_mo(data: MoIn, ctx: Ctx = Depends(require("production.write"))):
    o = svc.create_order(ctx.db, ctx.company, data.model_dump(exclude={"produce"}), ctx.user.id)
    if data.produce:
        svc.produce(ctx.db, ctx.company, o, None, ctx.user.id)
    ctx.db.commit()
    return mo_dict(ctx, o, True)


@production_router.post("/production-orders/{oid}/produce")
def produce(oid: int, data: dict | None = None, ctx: Ctx = Depends(require("production.write"))):
    o = _mo(ctx, oid)
    d = date.fromisoformat(data["date"]) if data and data.get("date") else None
    svc.produce(ctx.db, ctx.company, o, d, ctx.user.id)
    ctx.db.commit()
    return mo_dict(ctx, o, True)


@production_router.post("/production-orders/{oid}/cancel")
def cancel_mo(oid: int, ctx: Ctx = Depends(require("production.write"))):
    o = _mo(ctx, oid)
    if o.state != "draft":
        raise BusinessError("Solo se anulan órdenes no producidas (para revertir una producción haga un ajuste de inventario)")
    o.state = "cancelled"
    ctx.db.commit()
    return mo_dict(ctx, o)
