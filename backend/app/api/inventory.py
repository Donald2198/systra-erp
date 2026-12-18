"""API de Inventarios: productos, bodegas, existencias, kardex, ajustes, traslados, valoración y despachos/recepciones."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Branch, Lot, Partner, Picking, Product, StockMove, StockQuant, Warehouse
from ..services import inventory as svc
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(tags=["Inventarios"])
KIND_LABELS = {"product": "Almacenable", "consumable": "Consumible", "service": "Servicio"}
MOVE_LABELS = {"in": "Recepción de compra", "out": "Despacho / venta", "adjust": "Ajuste de inventario", "initial": "Existencia inicial",
               "transfer_in": "Traslado (entrada)", "transfer_out": "Traslado (salida)", "production_in": "Producción",
               "production_out": "Consumo de producción", "return_in": "Devolución (entrada)", "return_out": "Devolución (salida)"}


class ProductIn(BaseModel):
    code: str | None = None
    name: str
    barcode: str | None = None
    kind: str = "product"
    category: str | None = None
    uom: str = "Unidad"
    sale_price: Decimal = Field(Decimal(0), ge=0)
    purchase_price: Decimal = Field(Decimal(0), ge=0)
    sale_tax_codes: list[str] = ["IVA-15"]
    purchase_tax_codes: list[str] = ["IVA-15-C"]
    income_account_id: int | None = None
    expense_account_id: int | None = None
    inventory_account_id: int | None = None
    cogs_account_id: int | None = None
    tracking: str = "none"
    use_expiry: bool = False
    min_stock: Decimal = Field(Decimal(0), ge=0)
    reorder_qty: Decimal = Field(Decimal(0), ge=0)
    supplier_id: int | None = None
    weight_kg: Decimal = Field(Decimal(0), ge=0)
    notes: str | None = None
    active: bool = True


def prod_dict(p: Product, **extra):
    return to_dict(p, kind_label=KIND_LABELS.get(p.kind, p.kind), low=bool(p.kind == "product" and p.min_stock and p.qty_on_hand <= p.min_stock),
                   **extra)


@router.get("/products")
def list_products(q: str | None = None, kind: str | None = None, category: str | None = None, active: bool | None = True,
                  low: bool = False, saleable: bool = False, format: str | None = None, limit: int = Query(1000, le=5000),
                  ctx: Ctx = Depends(require("products.read"))):
    s = select(Product).where(Product.company_id == ctx.company_id)
    if q:
        s = s.where(or_(Product.name.ilike(f"%{q}%"), Product.code.ilike(f"%{q}%"), Product.barcode == q, Product.category.ilike(f"%{q}%")))
    if kind:
        s = s.where(Product.kind == kind)
    if category:
        s = s.where(Product.category == category)
    if active is not None:
        s = s.where(Product.active.is_(active))
    if low:
        s = s.where(Product.kind == "product", Product.min_stock > 0, Product.qty_on_hand <= Product.min_stock)
    rows = [prod_dict(p) for p in ctx.db.scalars(s.order_by(Product.code).limit(limit))]
    if format == "xlsx":
        cols = [("code", "Código"), ("name", "Producto"), ("barcode", "Código de barras"), ("kind_label", "Tipo"), ("category", "Categoría"),
                ("uom", "Unidad"), ("sale_price", "Precio venta"), ("purchase_price", "Último costo"), ("qty_on_hand", "Existencia"),
                ("avg_cost", "Costo promedio"), ("stock_value", "Valor C$"), ("min_stock", "Mínimo")]
        return xlsx_response(to_xlsx("Productos", cols, rows, ctx.company.name), f"productos_{date.today()}.xlsx")
    return rows


@router.get("/products/categories")
def categories(ctx: Ctx = Depends(require("products.read"))):
    return [c for c in ctx.db.scalars(select(Product.category).where(Product.company_id == ctx.company_id, Product.category.is_not(None))
                                      .distinct().order_by(Product.category)) if c]


@router.get("/products/{pid}")
def get_product(pid: int, ctx: Ctx = Depends(require("products.read"))):
    p = svc.get_product(ctx.db, ctx.company_id, pid)
    return prod_dict(p, stock=svc.stock_by_warehouse(ctx.db, ctx.company_id, p.id),
                     supplier_name=ctx.db.get(Partner, p.supplier_id).name if p.supplier_id else None)


@router.post("/products")
def create_product(data: ProductIn, ctx: Ctx = Depends(require("products.write"))):
    p = svc.save_product(ctx.db, ctx.company, data.model_dump())
    ctx.db.commit()
    return prod_dict(p)


@router.put("/products/{pid}")
def update_product(pid: int, data: ProductIn, ctx: Ctx = Depends(require("products.write"))):
    p = svc.save_product(ctx.db, ctx.company, data.model_dump(), svc.get_product(ctx.db, ctx.company_id, pid))
    ctx.db.commit()
    return prod_dict(p)


@router.delete("/products/{pid}")
def delete_product(pid: int, ctx: Ctx = Depends(require("products.write"))):
    p = svc.get_product(ctx.db, ctx.company_id, pid)
    from ..models import InvoiceLine, PurchaseOrderLine, SaleOrderLine

    used = (ctx.db.scalar(select(StockMove.id).where(StockMove.product_id == p.id).limit(1))
            or ctx.db.scalar(select(SaleOrderLine.id).where(SaleOrderLine.product_id == p.id).limit(1))
            or ctx.db.scalar(select(PurchaseOrderLine.id).where(PurchaseOrderLine.product_id == p.id).limit(1)))
    if used:
        raise BusinessError("El producto tiene movimientos o documentos: desactívelo en lugar de eliminarlo")
    ctx.db.query(StockQuant).filter(StockQuant.product_id == p.id).delete()
    ctx.db.query(Lot).filter(Lot.product_id == p.id).delete()
    ctx.db.delete(p)
    ctx.db.commit()
    return {"ok": True}


@router.post("/products/import")
async def import_products(file: UploadFile = File(...), ctx: Ctx = Depends(require("products.write"))):
    """Importa/actualiza productos desde Excel (columnas: Código, Producto, Código de barras, Tipo, Categoría, Unidad,
    Precio venta, Último costo, Mínimo). No carga existencias: use «Inventario inicial»."""
    from openpyxl import load_workbook
    import io

    wb = load_workbook(io.BytesIO(await file.read()), data_only=True)
    ws = wb.active
    header_row, headers = None, {}
    for r in ws.iter_rows(min_row=1, max_row=10):
        vals = [str(c.value or "").strip().lower() for c in r]
        if "código" in vals or "codigo" in vals:
            header_row = r[0].row
            headers = {v: i for i, v in enumerate(vals)}
            break
    if not header_row:
        raise BusinessError("No se encontró la fila de encabezados (debe tener una columna «Código»)")
    col = lambda *names: next((headers[n] for n in names if n in headers), None)  # noqa
    m = {"code": col("código", "codigo"), "name": col("producto", "nombre"), "barcode": col("código de barras", "codigo de barras"),
         "kind": col("tipo"), "category": col("categoría", "categoria"), "uom": col("unidad"), "sale_price": col("precio venta"),
         "purchase_price": col("último costo", "ultimo costo", "costo"), "min_stock": col("mínimo", "minimo")}
    inv_kinds = {v.lower(): k for k, v in KIND_LABELS.items()}
    created = updated = 0
    errors = []
    for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
        rec = {k: (r[i] if i is not None and i < len(r) else None) for k, i in m.items()}
        if not rec["code"] and not rec["name"]:
            continue
        rec["code"] = str(rec["code"]).strip() if rec["code"] is not None else None
        rec["barcode"] = str(rec["barcode"]).strip() if rec["barcode"] is not None else None
        rec["kind"] = inv_kinds.get(str(rec["kind"] or "").strip().lower(), rec["kind"] or "product")
        for k in ("sale_price", "purchase_price", "min_stock"):
            rec[k] = Decimal(str(rec[k])) if rec[k] not in (None, "") else None
        try:
            with ctx.db.begin_nested():
                p = ctx.db.scalar(select(Product).where(Product.company_id == ctx.company_id, Product.code == rec["code"])) if rec["code"] else None
                if p and not rec["name"]:
                    rec["name"] = p.name
                svc.save_product(ctx.db, ctx.company, {k: v for k, v in rec.items() if v is not None}, p)
            updated += 1 if p else 0
            created += 0 if p else 1
        except BusinessError as e:
            errors.append(f"{rec['code'] or rec['name']}: {e.message}")
    ctx.db.commit()
    return {"created": created, "updated": updated, "errors": errors}


@router.post("/products/{pid}/barcode")
def assign_barcode(pid: int, ctx: Ctx = Depends(require("products.write"))):
    p = svc.get_product(ctx.db, ctx.company_id, pid)
    if p.barcode:
        raise BusinessError("El producto ya tiene código de barras")
    p.barcode = svc.generate_barcode(ctx.db, ctx.company_id)
    ctx.db.commit()
    return prod_dict(p)


# ------------------------------------------------------------------ bodegas
class WarehouseIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1)
    branch_id: int | None = None
    address: str | None = None
    active: bool = True


@router.get("/warehouses")
def list_warehouses(ctx: Ctx = Depends(require("products.read"))):
    svc.default_warehouse(ctx.db, ctx.company)
    vals = dict(ctx.db.execute(select(StockQuant.warehouse_id, func.count(func.distinct(StockQuant.product_id)))
                               .where(StockQuant.company_id == ctx.company_id, StockQuant.quantity > 0).group_by(StockQuant.warehouse_id)).all())
    branches = {b.id: b.name for b in ctx.db.scalars(select(Branch).where(Branch.company_id == ctx.company_id))}
    out = []
    for w in ctx.db.scalars(select(Warehouse).where(Warehouse.company_id == ctx.company_id).order_by(Warehouse.code)):
        value = svc.valuation(ctx.db, ctx.company_id, warehouse_id=w.id)["total_value"]
        out.append(to_dict(w, products=vals.get(w.id, 0), value=value, branch_name=branches.get(w.branch_id)))
    ctx.db.commit()
    return out


@router.post("/warehouses")
def create_warehouse(data: WarehouseIn, ctx: Ctx = Depends(require("products.write"))):
    if ctx.db.scalar(select(Warehouse.id).where(Warehouse.company_id == ctx.company_id, Warehouse.code == data.code.strip().upper())):
        raise BusinessError("Ya existe una bodega con ese código")
    w = Warehouse(company_id=ctx.company_id, **{**data.model_dump(), "code": data.code.strip().upper()})
    ctx.db.add(w)
    ctx.db.commit()
    return to_dict(w)


@router.put("/warehouses/{wid}")
def update_warehouse(wid: int, data: WarehouseIn, ctx: Ctx = Depends(require("products.write"))):
    w = ctx.db.get(Warehouse, wid)
    if not w or w.company_id != ctx.company_id:
        raise NotFound("Bodega")
    if not data.active and ctx.db.scalar(select(StockQuant.id).where(StockQuant.warehouse_id == w.id, StockQuant.quantity != 0).limit(1)):
        raise BusinessError("No puede desactivar una bodega con existencias: trasládelas primero")
    for k, v in data.model_dump(exclude={"code"}).items():
        setattr(w, k, v)
    ctx.db.commit()
    return to_dict(w)


# ------------------------------------------------------------------ existencias y kardex
@router.get("/stock")
def stock(warehouse_id: int | None = None, q: str | None = None, ctx: Ctx = Depends(require("products.read"))):
    s = (select(StockQuant, Product, Warehouse, Lot).join(Product, StockQuant.product_id == Product.id)
         .join(Warehouse, StockQuant.warehouse_id == Warehouse.id).outerjoin(Lot, StockQuant.lot_id == Lot.id)
         .where(StockQuant.company_id == ctx.company_id, StockQuant.quantity != 0))
    if warehouse_id:
        s = s.where(StockQuant.warehouse_id == warehouse_id)
    if q:
        s = s.where(or_(Product.name.ilike(f"%{q}%"), Product.code.ilike(f"%{q}%"), Lot.name.ilike(f"%{q}%")))
    return [{"product_id": p.id, "code": p.code, "name": p.name, "uom": p.uom, "warehouse_id": w.id, "warehouse": w.name,
             "lot_id": l.id if l else None, "lot": l.name if l else None, "expiry_date": l.expiry_date if l else None,
             "quantity": qt.quantity, "avg_cost": p.avg_cost, "value": round(float(qt.quantity) * float(p.avg_cost), 2)}
            for qt, p, w, l in ctx.db.execute(s.order_by(Product.code, Warehouse.code, Lot.expiry_date))]


@router.get("/kardex/{pid}")
def kardex(pid: int, date_from: date | None = None, date_to: date | None = None, warehouse_id: int | None = None,
           format: str | None = None, ctx: Ctx = Depends(require("products.read"))):
    k = svc.kardex(ctx.db, ctx.company_id, pid, date_from, date_to, warehouse_id)
    for r in k["rows"]:
        r["type_label"] = MOVE_LABELS.get(r["move_type"], r["move_type"])
    if format == "xlsx":
        cols = [("date", "Fecha"), ("reference", "Referencia"), ("type_label", "Movimiento"), ("warehouse", "Bodega"), ("lot", "Lote"),
                ("qty_in", "Entrada"), ("qty_out", "Salida"), ("unit_cost", "Costo unitario"), ("value_in", "Valor entrada"),
                ("value_out", "Valor salida"), ("balance_qty", "Saldo cantidad"), ("avg_cost", "Costo promedio"), ("balance_value", "Saldo valor")]
        rows = [{"date": None, "reference": "", "type_label": "Saldo inicial", "balance_qty": k["opening_qty"], "balance_value": k["opening_value"]}] + k["rows"]
        return xlsx_response(to_xlsx(f"Kardex {k['product']['code']} {k['product']['name']}", cols, rows, ctx.company.name,
                                     f"Método: {k['method']}"), f"kardex_{k['product']['code']}.xlsx")
    return k


@router.get("/stock/moves")
def moves(product_id: int | None = None, warehouse_id: int | None = None, move_type: str | None = None, date_from: date | None = None,
          date_to: date | None = None, q: str | None = None, limit: int = Query(300, le=3000), ctx: Ctx = Depends(require("products.read"))):
    s = (select(StockMove, Product, Warehouse).join(Product, StockMove.product_id == Product.id)
         .join(Warehouse, StockMove.warehouse_id == Warehouse.id).where(StockMove.company_id == ctx.company_id))
    # las condiciones se construyen solo con filtros presentes (comparar una fecha con None no es válido en SQLAlchemy)
    if product_id:
        s = s.where(StockMove.product_id == product_id)
    if warehouse_id:
        s = s.where(StockMove.warehouse_id == warehouse_id)
    if move_type:
        s = s.where(StockMove.move_type == move_type)
    if date_from:
        s = s.where(StockMove.date >= date_from)
    if date_to:
        s = s.where(StockMove.date <= date_to)
    if q:
        s = s.where(or_(Product.name.ilike(f"%{q}%"), Product.code.ilike(f"%{q}%"), StockMove.reference.ilike(f"%{q}%")))
    lots = {l.id: l.name for l in ctx.db.scalars(select(Lot).where(Lot.company_id == ctx.company_id))}
    return [to_dict(m, code=p.code, name=p.name, warehouse=w.code, lot=lots.get(m.lot_id), type_label=MOVE_LABELS.get(m.move_type, m.move_type))
            for m, p, w in ctx.db.execute(s.order_by(StockMove.date.desc(), StockMove.seq.desc()).limit(limit))]


@router.get("/stock/valuation")
def valuation(as_of: date | None = None, warehouse_id: int | None = None, format: str | None = None,
              ctx: Ctx = Depends(require("products.read"))):
    v = svc.valuation(ctx.db, ctx.company_id, as_of, warehouse_id)
    if format == "xlsx":
        cols = [("code", "Código"), ("name", "Producto"), ("category", "Categoría"), ("uom", "Unidad"), ("quantity", "Existencia"),
                ("avg_cost", "Costo promedio"), ("value", "Valor C$")]
        return xlsx_response(to_xlsx("Valoración de inventario", cols, v["rows"], ctx.company.name, f"Al {as_of or date.today()}"),
                             f"valoracion_inventario_{as_of or date.today()}.xlsx")
    return v


@router.get("/stock/alerts")
def alerts(days: int = 60, ctx: Ctx = Depends(require("products.read"))):
    return {"low_stock": [prod_dict(p) for p in svc.low_stock(ctx.db, ctx.company_id)],
            "expiring": svc.expiring_lots(ctx.db, ctx.company_id, days)}


class AdjustItem(BaseModel):
    product_id: int
    counted_qty: Decimal = Field(ge=0)
    lot_name: str | None = None
    expiry_date: Date | None = None
    unit_cost: Decimal | None = None


class AdjustIn(BaseModel):
    warehouse_id: int
    date: Date
    reason: str = ""
    items: list[AdjustItem]
    counterpart_account_id: int | None = None


@router.post("/stock/adjust")
def adjust(data: AdjustIn, ctx: Ctx = Depends(require("stock.write"))):
    wh = svc.get_warehouse(ctx.db, ctx.company_id, data.warehouse_id)
    r = svc.adjust(ctx.db, ctx.company, wh, data.date, [i.model_dump() for i in data.items], data.reason, user_id=ctx.user.id,
                   counterpart_account_id=data.counterpart_account_id)
    ctx.db.commit()
    return r


class InitialItem(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)
    lot_name: str | None = None
    expiry_date: Date | None = None


class InitialIn(BaseModel):
    warehouse_id: int
    date: Date
    items: list[InitialItem]
    counterpart_account_id: int | None = None


@router.post("/stock/initial")
def initial(data: InitialIn, ctx: Ctx = Depends(require("stock.write"))):
    wh = svc.get_warehouse(ctx.db, ctx.company_id, data.warehouse_id)
    r = svc.initial_load(ctx.db, ctx.company, wh, data.date, [i.model_dump() for i in data.items], data.counterpart_account_id,
                         user_id=ctx.user.id)
    ctx.db.commit()
    return r


class TransferItem(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    lot_id: int | None = None


class TransferIn(BaseModel):
    from_warehouse_id: int
    to_warehouse_id: int
    date: Date
    items: list[TransferItem]


@router.post("/stock/transfer")
def transfer(data: TransferIn, ctx: Ctx = Depends(require("stock.write"))):
    src = svc.get_warehouse(ctx.db, ctx.company_id, data.from_warehouse_id)
    dst = svc.get_warehouse(ctx.db, ctx.company_id, data.to_warehouse_id)
    r = svc.transfer(ctx.db, ctx.company, src, dst, data.date, [i.model_dump() for i in data.items], user_id=ctx.user.id)
    ctx.db.commit()
    return r


# ------------------------------------------------------------------ recepciones y despachos
def picking_dict(db, pk: Picking):
    w = db.get(Warehouse, pk.warehouse_id)
    return to_dict(pk, partner_name=pk.partner.name if pk.partner else None, warehouse=w.name if w else None)


@router.get("/pickings")
def list_pickings(kind: str | None = None, shipping_state: str | None = None, route_id: int | None = None, q: str | None = None,
                  date_from: date | None = None, date_to: date | None = None, limit: int = Query(300, le=3000),
                  ctx: Ctx = Depends(require("products.read"))):
    s = select(Picking).where(Picking.company_id == ctx.company_id)
    if kind:
        s = s.where(Picking.kind == kind)
    if shipping_state:
        s = s.where(Picking.shipping_state == shipping_state, Picking.state == "done")
    if route_id:
        s = s.where(Picking.route_id == route_id)
    if date_from:
        s = s.where(Picking.date >= date_from)
    if date_to:
        s = s.where(Picking.date <= date_to)
    if q:
        s = s.outerjoin(Partner, Picking.partner_id == Partner.id).where(or_(Picking.number.ilike(f"%{q}%"), Picking.origin_number.ilike(f"%{q}%"),
                                                                          Partner.name.ilike(f"%{q}%")))
    return [picking_dict(ctx.db, p) for p in ctx.db.scalars(s.order_by(Picking.date.desc(), Picking.id.desc()).limit(limit))]


@router.get("/pickings/{pid}")
def get_picking(pid: int, ctx: Ctx = Depends(require("products.read"))):
    pk = ctx.db.get(Picking, pid)
    if not pk or pk.company_id != ctx.company_id:
        raise NotFound("Movimiento de bodega")
    return picking_dict(ctx.db, pk)


@router.post("/pickings/{pid}/cancel")
def cancel_picking(pid: int, ctx: Ctx = Depends(require("stock.write"))):
    """Anula un despacho o recepción: devuelve la mercadería y revierte el asiento. Ajusta el pedido/orden de origen."""
    from ..models import PurchaseOrder, SaleOrder
    from ..core.money import D
    from ..services import purchases, sales

    pk = ctx.db.get(Picking, pid)
    if not pk or pk.company_id != ctx.company_id:
        raise NotFound("Movimiento de bodega")
    if pk.origin_model == "PosOrder":
        raise BusinessError("Los despachos de punto de venta se anulan desde el ticket")
    if pk.shipping_state in ("in_route", "delivered"):
        raise BusinessError("El despacho ya salió en ruta o fue entregado")
    origin = ctx.db.get(SaleOrder if pk.origin_model == "SaleOrder" else PurchaseOrder, pk.origin_id) if pk.origin_id else None
    if origin:
        byprod: dict[int, Decimal] = {}
        for l in pk.lines:
            byprod[l["product_id"]] = byprod.get(l["product_id"], Decimal(0)) + D(l["quantity"])
        for line in origin.lines:
            q = min(byprod.get(line.product_id, Decimal(0)), D(line.qty_delivered if pk.kind == "out" else line.qty_received))
            done_inv = D(line.qty_invoiced if pk.kind == "out" else line.qty_billed)
            current = D(line.qty_delivered if pk.kind == "out" else line.qty_received)
            if current - q < done_inv:
                raise BusinessError("Parte de lo movido ya fue facturado: anule primero la factura")
            if pk.kind == "out":
                line.qty_delivered = current - q
            else:
                line.qty_received = current - q
            byprod[line.product_id] = byprod.get(line.product_id, Decimal(0)) - q
    svc.reverse_picking(ctx.db, ctx.company, pk, ctx.user.id)
    if origin:
        if pk.kind == "out":
            origin.state = "confirmed" if origin.state == "done" else origin.state
            sales._refresh_status(origin)
        else:
            origin.state = "approved" if origin.state == "done" else origin.state
            purchases._refresh(origin, ctx.db)
    ctx.db.commit()
    return picking_dict(ctx.db, pk)
