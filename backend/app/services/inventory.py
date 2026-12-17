"""Motor de inventarios: kardex perpetuo con costo promedio ponderado, lotes (FEFO), bodegas, ajustes, traslados,
recepciones y despachos, con asientos contables automáticos.

Reglas:
  * cada entrada recalcula el costo promedio del producto: (valor anterior + valor entrante) / (cantidad total);
  * cada salida se valora al costo promedio vigente (si vacía las existencias, se lleva el valor remanente exacto);
  * no se permiten existencias negativas por bodega ni por lote;
  * los productos con lote exigen lote en las entradas y consumen por FEFO (primero en vencer, primero en salir);
  * el valor del inventario (suma de productos) se integra a contabilidad: recepción (Inventario / Mercadería recibida
    por facturar), venta (Costo de ventas / Inventario), ajustes (Inventario / Pérdida o Ganancia por ajustes).
"""
import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, Company, Journal, Lot, Partner, Picking, Product, StockMove, StockQuant, Warehouse
from . import ledger
from .setup import account_by_code

Q = Decimal("0.0001")


def qty(v) -> Decimal:
    return D(v).quantize(Q)


# Cuentas por defecto de operaciones. (código, nombre, grupo, tipo, clase, naturaleza) — las que no existen en el
# catálogo base se agregan la primera vez y quedan marcadas en sus notas.
OPS_ACCOUNTS = {
    "inventory": ("11303000", "Inventario de Mercadería", "113", "asset_inventory", "asset", "debit"),
    "raw_material": ("11306000", "Inventario de Materia Prima", "113", "asset_inventory", "asset", "debit"),
    "finished_goods": ("11307000", "Inventario de Producto Terminado", "113", "asset_inventory", "asset", "debit"),
    "grni": ("21406000", "Mercadería recibida pendiente de facturar", "214", "liability_current", "liability", "credit"),
    "cogs": ("51101000", "Costo por la Venta de Mercadería", "511", "cost_of_revenue", "expense", "debit"),
    "production_applied": ("51103000", "Mano de obra y CIF aplicados a producción", "511", "cost_of_revenue", "expense", "debit"),
    "adjust_loss": ("64105000", "Perdida por Ajustes de Inventarios", "641", "expense_other", "expense", "debit"),
    "adjust_gain": ("71106000", "Otros Ingresos", "711", "income_other", "income", "credit"),
    "cash_over": ("71104000", "Sobrante de Caja", "711", "income_other", "income", "credit"),
    "cash_short": ("64109000", "Faltantes de caja", "641", "expense_other", "expense", "debit"),
    "sales_goods": ("41101000", "Ventas de mercadería", "411", "income", "income", "credit"),
    "sales_services": ("41102000", "Ventas de servicios", "411", "income", "income", "credit"),
    "purchase_expense": ("62229000", "Otros gastos", "622", "expense", "expense", "debit"),
}


def ops_account(db: Session, company: Company, key: str) -> Account:
    code = (company.settings or {}).get("accounts", {}).get(key) or OPS_ACCOUNTS[key][0]
    acc = account_by_code(db, company.id, code)
    if acc:
        return acc
    if code != OPS_ACCOUNTS[key][0]:
        raise BusinessError(f"La cuenta configurada para '{key}' ({code}) no existe")
    code, name, parent_code, atype, aclass, nature = OPS_ACCOUNTS[key]
    parent = account_by_code(db, company.id, parent_code)
    if not parent:
        raise BusinessError(f"No existe el grupo {parent_code} para crear la cuenta {code} ({name}); configure la cuenta '{key}'")
    acc = Account(company_id=company.id, code=code, name=name, level=4, parent_id=parent.id, is_group=False, account_type=atype,
                  account_class=aclass, nature=nature, notes="Cuenta agregada por SyStra para inventarios y operaciones (no estaba en el catálogo original)")
    db.add(acc)
    db.flush()
    return acc


def ensure_journal(db: Session, cid: int) -> Journal:
    j = db.scalar(select(Journal).where(Journal.company_id == cid, Journal.journal_type == "stock"))
    if not j:
        j = Journal(company_id=cid, code="INV", name="Inventarios", journal_type="stock")
        db.add(j)
        db.flush()
    return j


def default_warehouse(db: Session, company: Company) -> Warehouse:
    w = db.scalar(select(Warehouse).where(Warehouse.company_id == company.id, Warehouse.active.is_(True)).order_by(Warehouse.id))
    if not w:
        w = Warehouse(company_id=company.id, code="BP", name="Bodega principal")
        db.add(w)
        db.flush()
    return w


def next_number(db: Session, model, cid: int, prefix: str, d: date | None = None) -> str:
    y = (d or date.today()).year
    n = db.scalar(select(func.count()).select_from(model).where(model.company_id == cid)) + 1
    while db.scalar(select(model.id).where(model.company_id == cid, model.number == f"{prefix}/{y}/{n:05d}")):
        n += 1
    return f"{prefix}/{y}/{n:05d}"


# ------------------------------------------------------------------ cuentas por producto
def inventory_account(db, company, p: Product) -> Account:
    return db.get(Account, p.inventory_account_id) if p.inventory_account_id else ops_account(db, company, "inventory")


def cogs_account(db, company, p: Product) -> Account:
    return db.get(Account, p.cogs_account_id) if p.cogs_account_id else ops_account(db, company, "cogs")


def income_account(db, company, p: Product) -> Account:
    if p.income_account_id:
        return db.get(Account, p.income_account_id)
    return ops_account(db, company, "sales_services" if p.kind == "service" else "sales_goods")


def expense_account(db, company, p: Product) -> Account:
    if p.kind == "product":
        return ops_account(db, company, "grni")
    return db.get(Account, p.expense_account_id) if p.expense_account_id else ops_account(db, company, "purchase_expense")


# ------------------------------------------------------------------ maestros
def get_product(db: Session, cid: int, pid: int) -> Product:
    p = db.get(Product, pid)
    if not p or p.company_id != cid:
        raise NotFound("Producto")
    return p


def get_warehouse(db: Session, cid: int, wid: int | None, company: Company | None = None) -> Warehouse:
    if not wid and company:
        return default_warehouse(db, company)
    w = db.get(Warehouse, wid) if wid else None
    if not w or w.company_id != cid:
        raise NotFound("Bodega")
    if not w.active:
        raise BusinessError(f"La bodega {w.name} está inactiva")
    return w


def ean13_check(d12: str) -> str:
    s = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(d12))
    return str((10 - s % 10) % 10)


def valid_ean13(code: str) -> bool:
    return bool(re.fullmatch(r"\d{13}", code or "")) and ean13_check(code[:12]) == code[12]


def generate_barcode(db: Session, cid: int) -> str:
    """EAN-13 interno (prefijo 20, uso restringido en la tienda) único por empresa."""
    n = db.scalar(select(func.count()).select_from(Product).where(Product.company_id == cid)) + 1
    while True:
        base = f"20{cid % 1000:03d}{n:07d}"
        code = base + ean13_check(base)
        if not db.scalar(select(Product.id).where(Product.company_id == cid, Product.barcode == code)):
            return code
        n += 1


def save_product(db: Session, company: Company, data: dict, p: Product | None = None, is_demo=False) -> Product:
    cid = company.id
    code = (data.get("code") or (p.code if p else "")).strip()
    if not code:
        n = db.scalar(select(func.count()).select_from(Product).where(Product.company_id == cid)) + 1
        while db.scalar(select(Product.id).where(Product.company_id == cid, Product.code == f"P{n:05d}")):
            n += 1
        code = f"P{n:05d}"
    dup = db.scalar(select(Product.id).where(Product.company_id == cid, Product.code == code))
    if dup and (not p or dup != p.id):
        raise BusinessError(f"Ya existe un producto con el código {code}")
    if not (data.get("name") or (p.name if p else "")).strip():
        raise BusinessError("El nombre del producto es obligatorio")
    kind = data.get("kind") or (p.kind if p else "product")
    if kind not in ("product", "consumable", "service"):
        raise BusinessError("Tipo de producto inválido")
    if p and p.kind == "product" and kind != "product" and D(p.qty_on_hand) != 0:
        raise BusinessError("No puede cambiar el tipo de un producto con existencias")
    tracking = data.get("tracking") or (p.tracking if p else "none")
    if tracking not in ("none", "lot"):
        raise BusinessError("Control de lote inválido")
    if p and tracking != p.tracking and db.scalar(select(StockMove.id).where(StockMove.product_id == p.id).limit(1)):
        raise BusinessError("No puede cambiar el control por lote de un producto con movimientos")
    barcode = (data.get("barcode") or "").strip() or None
    if barcode:
        other = db.scalar(select(Product.id).where(Product.company_id == cid, Product.barcode == barcode))
        if other and (not p or other != p.id):
            raise BusinessError(f"El código de barras {barcode} ya está asignado a otro producto")
    for k in ("income_account_id", "expense_account_id", "inventory_account_id", "cogs_account_id"):
        if data.get(k):
            a = db.get(Account, data[k])
            if not a or a.company_id != cid or a.is_group:
                raise BusinessError("Cuenta contable inválida en el producto")
    if data.get("supplier_id"):
        s = db.get(Partner, data["supplier_id"])
        if not s or s.company_id != cid:
            raise NotFound("Proveedor")
    p = p or Product(company_id=cid, is_demo=is_demo)
    p.code = code
    fields = ("name", "kind", "category", "uom", "sale_price", "purchase_price", "sale_tax_codes", "purchase_tax_codes",
              "income_account_id", "expense_account_id", "inventory_account_id", "cogs_account_id", "tracking", "use_expiry",
              "min_stock", "reorder_qty", "supplier_id", "weight_kg", "notes", "active")
    for f in fields:
        if f in data and data[f] is not None:
            setattr(p, f, data[f])
    p.kind, p.tracking, p.barcode = kind, tracking, barcode
    if p.sale_tax_codes is None:
        p.sale_tax_codes = ["IVA-15"]
    if p.purchase_tax_codes is None:
        p.purchase_tax_codes = ["IVA-15-C"]
    if D(p.sale_price) < 0 or D(p.purchase_price) < 0:
        raise BusinessError("Los precios no pueden ser negativos")
    db.add(p)
    db.flush()
    return p


# ------------------------------------------------------------------ motor de existencias
def _quant(db: Session, cid: int, pid: int, wid: int, lot_id: int | None) -> StockQuant:
    s = select(StockQuant).where(StockQuant.product_id == pid, StockQuant.warehouse_id == wid)
    s = s.where(StockQuant.lot_id == lot_id) if lot_id else s.where(StockQuant.lot_id.is_(None))
    q = db.scalar(s)
    if not q:
        q = StockQuant(company_id=cid, product_id=pid, warehouse_id=wid, lot_id=lot_id, quantity=ZERO)
        db.add(q)
        db.flush()
    return q


def _next_seq(db: Session, cid: int) -> int:
    return (db.scalar(select(func.max(StockMove.seq)).where(StockMove.company_id == cid)) or 0) + 1


def get_or_create_lot(db: Session, company: Company, p: Product, name: str, expiry: date | None = None, is_demo=False) -> Lot:
    name = (name or "").strip()
    if not name:
        raise BusinessError(f"El producto {p.code} se controla por lote: indique el lote")
    lot = db.scalar(select(Lot).where(Lot.product_id == p.id, Lot.name == name))
    if not lot:
        if p.use_expiry and not expiry:
            raise BusinessError(f"El producto {p.code} requiere fecha de vencimiento para el lote {name}")
        lot = Lot(company_id=company.id, product_id=p.id, name=name, expiry_date=expiry, is_demo=is_demo)
        db.add(lot)
        db.flush()
    elif expiry and not lot.expiry_date:
        lot.expiry_date = expiry
    return lot


def _move(db, company, p: Product, wh: Warehouse, q: Decimal, value: Decimal, unit_cost: Decimal, lot: Lot | None, d: date,
          move_type: str, ctx: dict) -> StockMove:
    quant = _quant(db, company.id, p.id, wh.id, lot.id if lot else None)
    new_q = qty(D(quant.quantity) + q)
    if new_q < 0:
        where = f" lote {lot.name}" if lot else ""
        raise BusinessError(f"Existencias insuficientes de {p.code} {p.name}{where} en {wh.name}: hay {qty(quant.quantity):,.2f}, "
                            f"se requieren {abs(q):,.2f}")
    quant.quantity = new_q
    p.qty_on_hand = qty(D(p.qty_on_hand) + q)
    p.stock_value = money(D(p.stock_value) + value)
    if D(p.qty_on_hand) == 0:
        p.stock_value = ZERO
    if D(p.qty_on_hand) > 0:
        p.avg_cost = (D(p.stock_value) / D(p.qty_on_hand)).quantize(Decimal("0.000001"))
    m = StockMove(company_id=company.id, date=d, product_id=p.id, warehouse_id=wh.id, lot_id=lot.id if lot else None,
                  move_type=move_type, quantity=qty(q), unit_cost=unit_cost, value=money(value), balance_qty=p.qty_on_hand,
                  balance_value=p.stock_value, reference=ctx.get("reference"), description=ctx.get("description"),
                  partner_id=ctx.get("partner_id"), origin_model=ctx.get("origin_model"), origin_id=ctx.get("origin_id"),
                  created_by=ctx.get("user_id"), is_demo=ctx.get("is_demo", False), seq=_next_seq(db, company.id))
    db.add(m)
    db.flush()
    return m


def stock_in(db: Session, company: Company, p: Product, wh: Warehouse, quantity, unit_cost, d: date, move_type="in",
             lot_name: str | None = None, expiry: date | None = None, **ctx) -> list[StockMove]:
    if p.kind != "product":
        return []
    q = qty(quantity)
    if q <= 0:
        raise BusinessError(f"Cantidad inválida para {p.code}")
    if D(unit_cost) < 0:
        raise BusinessError(f"Costo inválido para {p.code}")
    lot = get_or_create_lot(db, company, p, lot_name, expiry, ctx.get("is_demo", False)) if p.tracking == "lot" else None
    uc = D(unit_cost).quantize(Decimal("0.000001"))
    return [_move(db, company, p, wh, q, money(q * uc), uc, lot, d, move_type, ctx)]


def stock_out(db: Session, company: Company, p: Product, wh: Warehouse, quantity, d: date, move_type="out",
              lot_id: int | None = None, **ctx) -> list[StockMove]:
    """Salida valorada al costo promedio. Productos con lote: lote indicado o FEFO automático."""
    if p.kind != "product":
        return []
    q = qty(quantity)
    if q <= 0:
        raise BusinessError(f"Cantidad inválida para {p.code}")
    plan: list[tuple[Lot | None, Decimal]] = []
    if p.tracking == "lot":
        if lot_id:
            lot = db.get(Lot, lot_id)
            if not lot or lot.product_id != p.id:
                raise BusinessError(f"Lote inválido para {p.code}")
            plan.append((lot, q))
        else:
            remaining = q
            quants = db.execute(select(StockQuant, Lot).join(Lot, StockQuant.lot_id == Lot.id).where(
                StockQuant.product_id == p.id, StockQuant.warehouse_id == wh.id, StockQuant.quantity > 0)
                .order_by(Lot.expiry_date.is_(None), Lot.expiry_date, Lot.id)).all()
            for quant, lot in quants:
                if remaining <= 0:
                    break
                take = min(remaining, D(quant.quantity))
                plan.append((lot, take))
                remaining -= take
            if remaining > 0:
                raise BusinessError(f"Existencias insuficientes de {p.code} {p.name} en {wh.name}: faltan {remaining:,.2f}")
    else:
        plan.append((None, q))
    moves = []
    for lot, take in plan:
        if take == D(p.qty_on_hand):
            value = D(p.stock_value)
        else:
            value = money(take * D(p.avg_cost))
        moves.append(_move(db, company, p, wh, -take, -value, D(p.avg_cost), lot, d, move_type, ctx))
    return moves


def post_stock_entry(db: Session, company: Company, d: date, description: str, amounts: dict[int, Decimal], *, reference=None,
                     origin_model=None, origin_id=None, partner_id=None, branch_id=None, is_demo=False, user_id=None):
    """amounts: {account_id: monto con signo (+ débito, − crédito)}. Devuelve None si todo se compensa."""
    lines = []
    for acc_id, amt in amounts.items():
        amt = money(amt)
        if amt == 0:
            continue
        lines.append({"account_id": acc_id, "partner_id": partner_id, "description": description,
                      "debit": amt if amt > 0 else ZERO, "credit": -amt if amt < 0 else ZERO})
    if len(lines) < 2:
        return None
    j = ensure_journal(db, company.id)
    return ledger.create_and_post(db, company.id, date_=d, description=description, lines=lines, journal_id=j.id,
                                  reference=reference, origin="stock", origin_model=origin_model, origin_id=origin_id,
                                  branch_id=branch_id, is_demo=is_demo, user_id=user_id)


def _link(db, moves: list[StockMove], entry):
    if entry:
        for m in moves:
            m.entry_id = entry.id
        db.flush()


def _add(amounts: dict, acc_id: int, v: Decimal):
    amounts[acc_id] = amounts.get(acc_id, ZERO) + v


# ------------------------------------------------------------------ operaciones de bodega
def create_picking(db: Session, company: Company, kind: str, wh: Warehouse, d: date, lines: list[dict], *, partner_id=None,
                   origin_model=None, origin_id=None, origin_number=None, value=ZERO, entry_id=None, address=None,
                   is_demo=False) -> Picking:
    prefix = "REC" if kind == "in" else "DES"
    pk = Picking(company_id=company.id, number=next_number(db, Picking, company.id, f"{wh.code}/{prefix}", d), kind=kind,
                 partner_id=partner_id, warehouse_id=wh.id, origin_model=origin_model, origin_id=origin_id,
                 origin_number=origin_number, date=d, state="done", shipping_state="pending" if kind == "out" else None,
                 address=address, value=money(value), entry_id=entry_id, lines=lines, is_demo=is_demo)
    pk.weight_kg = sum((D(l.get("weight_kg") or 0) for l in lines), ZERO)
    db.add(pk)
    db.flush()
    return pk


def deliver(db: Session, company: Company, wh: Warehouse, d: date, items: list[dict], *, partner: Partner | None, reference: str,
            origin_model: str, origin_id: int, description: str, address=None, branch_id=None, is_demo=False, user_id=None) -> Picking | None:
    """Despacho a cliente: salidas al costo promedio y asiento Costo de ventas / Inventario. items: [{product, quantity, lot_id}]"""
    moves, amounts, plines, total = [], {}, [], ZERO
    for it in items:
        p: Product = it["product"]
        if p.kind != "product":
            continue
        ms = stock_out(db, company, p, wh, it["quantity"], d, "out", it.get("lot_id"), reference=reference, description=description,
                       partner_id=partner.id if partner else None, origin_model=origin_model, origin_id=origin_id,
                       is_demo=is_demo, user_id=user_id)
        v = -sum((D(m.value) for m in ms), ZERO)
        _add(amounts, cogs_account(db, company, p).id, v)
        _add(amounts, inventory_account(db, company, p).id, -v)
        total += v
        moves += ms
        for m in ms:
            plines.append({"product_id": p.id, "code": p.code, "name": p.name, "quantity": str(-D(m.quantity)),
                           "lot": db.get(Lot, m.lot_id).name if m.lot_id else None, "weight_kg": str(-D(m.quantity) * D(p.weight_kg))})
    if not moves:
        return None
    entry = post_stock_entry(db, company, d, f"Costo de ventas {reference} - {partner.name if partner else ''}".strip(" -"), amounts,
                             reference=reference, origin_model=origin_model, origin_id=origin_id,
                             partner_id=partner.id if partner else None, branch_id=branch_id, is_demo=is_demo, user_id=user_id)
    _link(db, moves, entry)
    pk = create_picking(db, company, "out", wh, d, plines, partner_id=partner.id if partner else None, origin_model=origin_model,
                        origin_id=origin_id, origin_number=reference, value=total, entry_id=entry.id if entry else None,
                        address=address or (partner.address if partner else None), is_demo=is_demo)
    for m in moves:
        m.picking_id = pk.id
    return pk


def receive(db: Session, company: Company, wh: Warehouse, d: date, items: list[dict], *, partner: Partner, reference: str,
            origin_model: str, origin_id: int, branch_id=None, is_demo=False, user_id=None) -> Picking | None:
    """Recepción de proveedor: entradas al costo de compra (C$) y asiento Inventario / Mercadería recibida por facturar.
    items: [{product, quantity, unit_cost_nio, lot_name, expiry_date}]"""
    moves, amounts, plines, total = [], {}, [], ZERO
    grni = ops_account(db, company, "grni")
    for it in items:
        p: Product = it["product"]
        if p.kind != "product":
            continue
        ms = stock_in(db, company, p, wh, it["quantity"], it["unit_cost_nio"], d, "in", it.get("lot_name"), it.get("expiry_date"),
                      reference=reference, description=f"Recepción {reference}", partner_id=partner.id, origin_model=origin_model,
                      origin_id=origin_id, is_demo=is_demo, user_id=user_id)
        v = sum((D(m.value) for m in ms), ZERO)
        _add(amounts, inventory_account(db, company, p).id, v)
        _add(amounts, grni.id, -v)
        total += v
        moves += ms
        plines.append({"product_id": p.id, "code": p.code, "name": p.name, "quantity": str(qty(it["quantity"])),
                       "lot": it.get("lot_name"), "weight_kg": str(qty(it["quantity"]) * D(p.weight_kg))})
    if not moves:
        return None
    entry = post_stock_entry(db, company, d, f"Recepción de mercadería {reference} - {partner.name}", amounts, reference=reference,
                             origin_model=origin_model, origin_id=origin_id, partner_id=partner.id, branch_id=branch_id,
                             is_demo=is_demo, user_id=user_id)
    _link(db, moves, entry)
    pk = create_picking(db, company, "in", wh, d, plines, partner_id=partner.id, origin_model=origin_model, origin_id=origin_id,
                        origin_number=reference, value=total, entry_id=entry.id if entry else None, is_demo=is_demo)
    for m in moves:
        m.picking_id = pk.id
    return pk


def adjust(db: Session, company: Company, wh: Warehouse, d: date, items: list[dict], reason: str = "", is_demo=False, user_id=None,
           counterpart_account_id: int | None = None) -> dict:
    """Ajuste por conteo físico. items: [{product_id, counted_qty, lot_name?, expiry_date?, unit_cost?}].
    Sobrantes: Inventario / Ganancia por ajustes (o contrapartida indicada); faltantes: Pérdida por ajustes / Inventario."""
    ref = f"AJ-{d:%Y%m%d}-{_next_seq(db, company.id)}"
    moves, amounts = [], {}
    gain = db.get(Account, counterpart_account_id) if counterpart_account_id else ops_account(db, company, "adjust_gain")
    loss = db.get(Account, counterpart_account_id) if counterpart_account_id else ops_account(db, company, "adjust_loss")
    if counterpart_account_id and (not gain or gain.company_id != company.id or gain.is_group):
        raise BusinessError("Cuenta de contrapartida inválida")
    for it in items:
        p = get_product(db, company.id, it["product_id"])
        if p.kind != "product":
            raise BusinessError(f"{p.code} no es un producto almacenable")
        counted = qty(it["counted_qty"])
        if counted < 0:
            raise BusinessError(f"La cantidad contada de {p.code} no puede ser negativa")
        lot = None
        if p.tracking == "lot":
            lot = get_or_create_lot(db, company, p, it.get("lot_name") or "", it.get("expiry_date"), is_demo)
        current = qty(_quant(db, company.id, p.id, wh.id, lot.id if lot else None).quantity)
        diff = counted - current
        if diff == 0:
            continue
        ctx = dict(reference=ref, description=f"Ajuste de inventario. {reason}".strip(), origin_model="StockAdjustment",
                   is_demo=is_demo, user_id=user_id)
        if diff > 0:
            cost = D(it.get("unit_cost") or 0) or D(p.avg_cost) or D(p.purchase_price)
            ms = stock_in(db, company, p, wh, diff, cost, d, "adjust", lot.name if lot else None, it.get("expiry_date"), **ctx)
            v = sum((D(m.value) for m in ms), ZERO)
            _add(amounts, inventory_account(db, company, p).id, v)
            _add(amounts, gain.id, -v)
        else:
            ms = stock_out(db, company, p, wh, -diff, d, "adjust", lot.id if lot else None, **ctx)
            v = -sum((D(m.value) for m in ms), ZERO)
            _add(amounts, loss.id, v)
            _add(amounts, inventory_account(db, company, p).id, -v)
        moves += ms
    if not moves:
        raise BusinessError("El conteo no tiene diferencias con las existencias del sistema")
    entry = post_stock_entry(db, company, d, f"Ajuste de inventario {wh.name}. {reason}".strip(), amounts, reference=ref,
                             origin_model="StockAdjustment", branch_id=wh.branch_id, is_demo=is_demo, user_id=user_id)
    _link(db, moves, entry)
    audit.log(db, "adjust", "StockMove", None, f"Ajuste de inventario {ref} en {wh.name} ({len(moves)} movimientos)", company_id=company.id)
    return {"reference": ref, "moves": len(moves), "entry_id": entry.id if entry else None,
            "value": str(sum((D(m.value) for m in moves), ZERO))}


def initial_load(db: Session, company: Company, wh: Warehouse, d: date, items: list[dict], counterpart_account_id: int | None,
                 is_demo=False, user_id=None) -> dict:
    """Carga de existencias iniciales al costo indicado. Con cuenta de contrapartida genera el asiento Inventario / contrapartida;
    sin ella solo alimenta el kardex (para saldos que ya están en el asiento de apertura)."""
    ref = f"INI-{d:%Y%m%d}-{_next_seq(db, company.id)}"
    moves, amounts = [], {}
    for it in items:
        p = get_product(db, company.id, it["product_id"])
        ms = stock_in(db, company, p, wh, it["quantity"], it["unit_cost"], d, "initial", it.get("lot_name"), it.get("expiry_date"),
                      reference=ref, description="Existencia inicial", origin_model="StockInitial", is_demo=is_demo, user_id=user_id)
        v = sum((D(m.value) for m in ms), ZERO)
        _add(amounts, inventory_account(db, company, p).id, v)
        if counterpart_account_id:
            _add(amounts, counterpart_account_id, -v)
        moves += ms
    entry = None
    if counterpart_account_id:
        acc = db.get(Account, counterpart_account_id)
        if not acc or acc.company_id != company.id or acc.is_group:
            raise BusinessError("Cuenta de contrapartida inválida")
        entry = post_stock_entry(db, company, d, f"Inventario inicial {wh.name}", amounts, reference=ref, origin_model="StockInitial",
                                 is_demo=is_demo, user_id=user_id)
        _link(db, moves, entry)
    return {"reference": ref, "moves": len(moves), "entry_id": entry.id if entry else None,
            "value": str(sum((D(m.value) for m in moves), ZERO))}


def transfer(db: Session, company: Company, src: Warehouse, dst: Warehouse, d: date, items: list[dict], is_demo=False, user_id=None) -> dict:
    """Traslado entre bodegas al costo promedio. Sin efecto contable (misma cuenta de inventario)."""
    if src.id == dst.id:
        raise BusinessError("La bodega de origen y destino deben ser distintas")
    ref = f"TR-{d:%Y%m%d}-{_next_seq(db, company.id)}"
    n = 0
    for it in items:
        p = get_product(db, company.id, it["product_id"])
        ctx = dict(reference=ref, description=f"Traslado {src.code} → {dst.code}", origin_model="StockTransfer", is_demo=is_demo, user_id=user_id)
        outs = stock_out(db, company, p, src, it["quantity"], d, "transfer_out", it.get("lot_id"), **ctx)
        for m in outs:
            lot = db.get(Lot, m.lot_id) if m.lot_id else None
            stock_in(db, company, p, dst, -D(m.quantity), D(m.unit_cost), d, "transfer_in", lot.name if lot else None, **ctx)
            n += 1
    if not n:
        raise BusinessError("No hay productos almacenables para trasladar")
    audit.log(db, "transfer", "StockMove", None, f"Traslado {ref} de {src.name} a {dst.name}", company_id=company.id)
    return {"reference": ref, "moves": n * 2}


def reverse_picking(db: Session, company: Company, pk: Picking, user_id=None):
    """Devuelve a bodega (o retira) lo movido por un despacho/recepción y revierte su asiento."""
    from ..models import JournalEntry

    if pk.state != "done":
        raise BusinessError("El movimiento ya fue anulado")
    moves = db.scalars(select(StockMove).where(StockMove.company_id == company.id, StockMove.picking_id == pk.id)
                       .order_by(StockMove.seq)).all()
    wh = db.get(Warehouse, pk.warehouse_id)
    d = date.today()
    for m in moves:
        p = db.get(Product, m.product_id)
        ctx = dict(reference=pk.number, description=f"Anulación {pk.number}", origin_model=pk.origin_model, origin_id=pk.origin_id,
                   is_demo=pk.is_demo, user_id=user_id)
        lot = db.get(Lot, m.lot_id) if m.lot_id else None
        r = _move(db, company, p, wh, -D(m.quantity), -D(m.value), D(m.unit_cost), lot, d,
                  "return_in" if D(m.quantity) < 0 else "return_out", ctx)
        r.picking_id = pk.id
    if pk.entry_id:
        ledger.reverse_entry(db, db.get(JournalEntry, pk.entry_id), None, f"Anulación {pk.number}", user_id)
    pk.state = "cancelled"
    pk.shipping_state = None
    db.flush()


# ------------------------------------------------------------------ consultas
def stock_by_warehouse(db: Session, cid: int, product_id: int) -> list[dict]:
    rows = db.execute(select(StockQuant, Warehouse, Lot).join(Warehouse, StockQuant.warehouse_id == Warehouse.id)
                      .outerjoin(Lot, StockQuant.lot_id == Lot.id)
                      .where(StockQuant.company_id == cid, StockQuant.product_id == product_id, StockQuant.quantity != 0)
                      .order_by(Warehouse.code, Lot.expiry_date)).all()
    return [{"warehouse_id": w.id, "warehouse": w.name, "warehouse_code": w.code, "lot_id": l.id if l else None,
             "lot": l.name if l else None, "expiry_date": l.expiry_date if l else None, "quantity": q.quantity} for q, w, l in rows]


def kardex(db: Session, cid: int, product_id: int, date_from: date | None = None, date_to: date | None = None,
           warehouse_id: int | None = None) -> dict:
    p = get_product(db, cid, product_id)
    base = select(StockMove).where(StockMove.company_id == cid, StockMove.product_id == p.id)
    if warehouse_id:
        base = base.where(StockMove.warehouse_id == warehouse_id)
    opening_q = opening_v = ZERO
    if date_from:
        prev = db.execute(select(func.coalesce(func.sum(StockMove.quantity), 0), func.coalesce(func.sum(StockMove.value), 0))
                          .where(StockMove.company_id == cid, StockMove.product_id == p.id, StockMove.date < date_from,
                                 *( [StockMove.warehouse_id == warehouse_id] if warehouse_id else []))).one()
        opening_q, opening_v = D(prev[0]), D(prev[1])
        base = base.where(StockMove.date >= date_from)
    if date_to:
        base = base.where(StockMove.date <= date_to)
    whs = {w.id: w.code for w in db.scalars(select(Warehouse).where(Warehouse.company_id == cid))}
    lots = {l.id: l.name for l in db.scalars(select(Lot).where(Lot.product_id == p.id))}
    rows, bq, bv = [], qty(opening_q), money(opening_v)
    for m in db.scalars(base.order_by(StockMove.date, StockMove.seq)):
        bq, bv = qty(bq + D(m.quantity)), money(bv + D(m.value))
        rows.append({"id": m.id, "date": m.date, "move_type": m.move_type, "reference": m.reference, "description": m.description,
                     "warehouse": whs.get(m.warehouse_id), "lot": lots.get(m.lot_id),
                     "qty_in": m.quantity if D(m.quantity) > 0 else ZERO, "qty_out": -D(m.quantity) if D(m.quantity) < 0 else ZERO,
                     "unit_cost": m.unit_cost, "value_in": m.value if D(m.value) > 0 else ZERO,
                     "value_out": -D(m.value) if D(m.value) < 0 else ZERO, "balance_qty": bq, "balance_value": bv,
                     "avg_cost": (bv / bq).quantize(Decimal("0.0001")) if bq else ZERO, "entry_id": m.entry_id})
    return {"product": {"id": p.id, "code": p.code, "name": p.name, "uom": p.uom}, "opening_qty": qty(opening_q),
            "opening_value": money(opening_v), "rows": rows, "closing_qty": bq, "closing_value": bv,
            "method": "Costo promedio ponderado (perpetuo)"}


def valuation(db: Session, cid: int, as_of: date | None = None, warehouse_id: int | None = None) -> dict:
    """Valor del inventario por producto a una fecha (o actual) y su conciliación con la contabilidad."""
    from ..models import JournalLine

    prods = {p.id: p for p in db.scalars(select(Product).where(Product.company_id == cid, Product.kind == "product"))}
    s = select(StockMove.product_id, func.sum(StockMove.quantity), func.sum(StockMove.value)).where(StockMove.company_id == cid)
    if as_of:
        s = s.where(StockMove.date <= as_of)
    if warehouse_id:
        s = s.where(StockMove.warehouse_id == warehouse_id)
    rows, tq, tv = [], ZERO, ZERO
    for pid, q, v in db.execute(s.group_by(StockMove.product_id)):
        p = prods.get(pid)
        if not p or (D(q) == 0 and D(v) == 0):
            continue
        rows.append({"product_id": pid, "code": p.code, "name": p.name, "category": p.category, "uom": p.uom, "quantity": qty(q),
                     "value": money(v), "avg_cost": (D(v) / D(q)).quantize(Decimal("0.0001")) if D(q) else ZERO,
                     "min_stock": p.min_stock, "low": D(p.min_stock) > 0 and D(q) <= D(p.min_stock)})
        tq += D(q)
        tv += D(v)
    rows.sort(key=lambda r: r["code"])
    acc_ids = {p.inventory_account_id for p in prods.values() if p.inventory_account_id}
    gl = None
    if not warehouse_id:
        default_inv = db.scalar(select(Account.id).where(Account.company_id == cid, Account.code == OPS_ACCOUNTS["inventory"][0]))
        if default_inv:
            acc_ids.add(default_inv)
        gs = select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).where(
            JournalLine.company_id == cid, JournalLine.posted.is_(True), JournalLine.account_id.in_(acc_ids))
        if as_of:
            gs = gs.where(JournalLine.date <= as_of)
        gl = money(db.scalar(gs))
    return {"as_of": as_of, "rows": rows, "total_qty": qty(tq), "total_value": money(tv), "gl_balance": gl,
            "difference": money(gl - money(tv)) if gl is not None else None}


def low_stock(db: Session, cid: int) -> list[Product]:
    return db.scalars(select(Product).where(Product.company_id == cid, Product.kind == "product", Product.active.is_(True),
                                            Product.min_stock > 0, Product.qty_on_hand <= Product.min_stock)
                      .order_by(Product.code)).all()


def expiring_lots(db: Session, cid: int, days: int = 60) -> list[dict]:
    limit = date.today() + timedelta(days=days)
    rows = db.execute(select(Lot, Product, func.sum(StockQuant.quantity)).join(Product, Lot.product_id == Product.id)
                      .join(StockQuant, StockQuant.lot_id == Lot.id).where(Lot.company_id == cid, Lot.expiry_date.is_not(None),
                                                                           Lot.expiry_date <= limit)
                      .group_by(Lot.id, Product.id).having(func.sum(StockQuant.quantity) > 0).order_by(Lot.expiry_date)).all()
    today = date.today()
    return [{"lot_id": l.id, "lot": l.name, "product_id": p.id, "code": p.code, "name": p.name, "expiry_date": l.expiry_date,
             "days_left": (l.expiry_date - today).days, "expired": l.expiry_date < today, "quantity": q,
             "value": money(D(q) * D(p.avg_cost))} for l, p, q in rows]


def lookup(db: Session, cid: int, code: str) -> dict:
    """Búsqueda por código de barras, código interno o lote (lectores de código de barras)."""
    code = (code or "").strip()
    if not code:
        raise BusinessError("Indique un código")
    p = db.scalar(select(Product).where(Product.company_id == cid, Product.barcode == code))
    lot = None
    if not p:
        p = db.scalar(select(Product).where(Product.company_id == cid, Product.code == code))
    if not p:
        lot = db.scalar(select(Lot).where(Lot.company_id == cid, Lot.name == code))
        p = db.get(Product, lot.product_id) if lot else None
    if not p:
        raise NotFound(f"Producto con código «{code}»")
    return {"product": p, "lot": lot}
