"""Arranque y datos de demostración de los módulos de operaciones (inventarios, compras, ventas, CRM, POS,
logística y producción). Todo se registra con los mismos servicios que usa el usuario, queda marcado is_demo=True
y se elimina con «Eliminar datos de demostración»."""
import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from ..core.money import ZERO, D, money
from ..core.permissions import DEFAULT_ROLES, OPS_PERMISSIONS
from ..models import (Account, BankAccount, Bom, Branch, Company, DeliveryRoute, JournalLine, Lead, Lot, Partner, Picking,
                      PosOrder, PosSession, Pricelist, Product, ProductionOrder, PurchaseOrder, PurchaseOrderLine, Role,
                      SaleOrder, SaleOrderLine, StockMove, StockQuant, User, Vehicle, Warehouse)
from . import inventory as inv
from . import production, purchases, sales

log = logging.getLogger("systra")


def ensure_role_permissions(db: Session):
    """Roles de sistema creados antes de estos módulos: reciben sus permisos de operaciones por defecto (una sola vez)."""
    for role in db.scalars(select(Role).where(Role.is_system.is_(True))):
        default = DEFAULT_ROLES.get(role.code)
        if not default:
            continue
        current = list(role.permissions or [])
        if any(p in OPS_PERMISSIONS for p in current):
            continue
        add = [p for p in default["permissions"] if p in OPS_PERMISSIONS and p not in current]
        if add:
            role.permissions = current + add
    db.flush()


def on_startup(db: Session):
    ensure_role_permissions(db)
    for c in db.scalars(select(Company).where(Company.is_demo.is_(True))):
        has_demo = db.scalar(select(func.count()).select_from(Partner).where(Partner.company_id == c.id, Partner.is_demo.is_(True)))
        has_ops = db.scalar(select(Product.id).where(Product.company_id == c.id).limit(1))
        if has_demo and not has_ops:
            try:
                with db.begin_nested():
                    seed(db, c)
                log.info("Datos demo de operaciones cargados en %s", c.name)
            except Exception as e:  # nunca impedir el arranque por la demo
                log.warning("No se pudieron cargar los datos demo de operaciones en %s: %s", c.name, e)


def _user(db, alias: str):
    return db.scalar(select(User).where(User.email == f"{alias}@demo.systra.local"))


PRODUCTS = [  # código, nombre, categoría, unidad, precio venta, costo, lote, peso, mínimo, cantidad base
    ("ARR-50", "Arroz premium 80/20 saco 50 lb", "Granos básicos", "Saco", 1450, 1080, False, 22.7, 60, 420),
    ("FRI-100", "Frijol rojo seda saco 100 lb", "Granos básicos", "Saco", 4200, 3350, False, 45.4, 25, 160),
    ("AZU-50", "Azúcar blanca saco 50 lb", "Granos básicos", "Saco", 1250, 960, False, 22.7, 40, 260),
    ("ACE-12", "Aceite vegetal caja 12 x 1 L", "Abarrotes", "Caja", 980, 745, False, 11.5, 50, 300),
    ("CAF-400", "Café molido 400 g (caja 24)", "Abarrotes", "Caja", 2650, 1980, True, 10.0, 20, 140),
    ("LEC-1800", "Leche en polvo 1.8 kg (caja 6)", "Lácteos", "Caja", 3150, 2490, True, 11.2, 20, 110),
    ("REF-24", "Refresco 600 ml (paquete 24)", "Bebidas", "Paquete", 520, 365, False, 15.0, 80, 520),
    ("DET-5", "Detergente en polvo 5 kg", "Limpieza", "Bolsa", 610, 430, False, 5.0, 40, 240),
    ("BOL-100", "Bolsa plástica reforzada (paquete 100)", "Empaques", "Paquete", 180, 95, False, 1.0, 30, 200),
]


def seed(db: Session, c: Company, today: date | None = None):
    today = today or date.today()
    cid = c.id
    start = max(date(today.year, today.month, 1) - timedelta(days=25), date(today.year, 1, 1) if today.month > 1 else date(today.year - 1, 12, 1))
    day = lambda n: min(today, start + timedelta(days=n))  # noqa: E731
    demo = dict(is_demo=True)
    customers = db.scalars(select(Partner).where(Partner.company_id == cid, Partner.is_demo.is_(True), Partner.is_customer.is_(True),
                                                 Partner.country == "NI").order_by(Partner.code)).all()
    suppliers = db.scalars(select(Partner).where(Partner.company_id == cid, Partner.is_demo.is_(True), Partner.is_supplier.is_(True))
                           .order_by(Partner.code)).all()
    if len(customers) < 4 or len(suppliers) < 3:
        return
    seller, manager, buyer = _user(db, "gerente"), _user(db, "finanzas"), _user(db, "auxiliar")
    branches = {b.code: b for b in db.scalars(select(Branch).where(Branch.company_id == cid))}
    # ---------------------------------------------------------------- bodegas y productos
    bp = Warehouse(company_id=cid, code="BP", name="Bodega principal Managua (DEMO)", branch_id=branches.get("MAT").id if branches.get("MAT") else None,
                   address="Km 5 Carretera a Masaya", **demo)
    bl = Warehouse(company_id=cid, code="BL", name="Bodega Sucursal León (DEMO)", branch_id=branches.get("LEO").id if branches.get("LEO") else None, **demo)
    db.add_all([bp, bl])
    db.flush()
    prods = {}
    for code, name, cat, uom, price, cost, lot, kg, mn, _ in PRODUCTS:
        p = inv.save_product(db, c, {"code": code, "name": f"{name} (DEMO)", "category": cat, "uom": uom, "sale_price": Decimal(price),
                                     "purchase_price": Decimal(cost), "tracking": "lot" if lot else "none", "use_expiry": lot,
                                     "weight_kg": Decimal(str(kg)), "min_stock": Decimal(mn), "reorder_qty": Decimal(mn * 2),
                                     "supplier_id": suppliers[0].id if cat != "Lácteos" else suppliers[1].id,
                                     "sale_tax_codes": ["IVA-15"] if cat not in ("Granos básicos",) else ["EXENTO"],
                                     "purchase_tax_codes": ["IVA-15-C"] if cat not in ("Granos básicos",) else ["EXENTO"]}, is_demo=True)
        p.barcode = inv.generate_barcode(db, cid)
        prods[code] = p
    kit = inv.save_product(db, c, {"code": "CAN-FAM", "name": "Canasta básica familiar (DEMO)", "category": "Combos", "uom": "Canasta",
                                   "sale_price": Decimal(5400), "weight_kg": Decimal("39"), "sale_tax_codes": ["EXENTO"],
                                   "purchase_tax_codes": []}, is_demo=True)
    kit.barcode = inv.generate_barcode(db, cid)
    svc_del = inv.save_product(db, c, {"code": "SRV-ENT", "name": "Servicio de entrega a domicilio (DEMO)", "kind": "service",
                                       "category": "Servicios", "uom": "Servicio", "sale_price": Decimal(350)}, is_demo=True)
    papel = inv.save_product(db, c, {"code": "PAP-TER", "name": "Rollo de papel térmico 80 mm (DEMO)", "kind": "consumable",
                                     "category": "Suministros", "uom": "Rollo", "purchase_price": Decimal(45), "sale_price": Decimal(0)}, is_demo=True)
    db.flush()
    # ---------------------------------------------------------------- existencias iniciales conciliadas con el saldo contable
    inv_acc = inv.ops_account(db, c, "inventory")
    gl = D(db.scalar(select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).where(
        JournalLine.company_id == cid, JournalLine.posted.is_(True), JournalLine.account_id == inv_acc.id)))
    base_total = sum(Decimal(x[5]) * Decimal(x[9]) for x in PRODUCTS)
    f = gl / base_total if gl > base_total * Decimal("0.2") else Decimal(1)
    items, acc_value = [], ZERO
    for i, (code, _, _, _, _, cost, lot, _, _, qty) in enumerate(PRODUCTS):
        q = Decimal(max(int(Decimal(qty) * f), 10))
        uc = Decimal(cost)
        if i == len(PRODUCTS) - 1 and f != 1:  # el último producto absorbe el redondeo para cuadrar con contabilidad
            uc = ((gl - acc_value) / q).quantize(Decimal("0.000001"))
            if uc <= 0:
                uc = Decimal(cost)
        if lot:
            half = (q / 2).quantize(Decimal(1))
            exp1, exp2 = today + timedelta(days=18), today + timedelta(days=210)
            items.append({"product_id": prods[code].id, "quantity": half, "unit_cost": uc, "lot_name": f"{code}-L01", "expiry_date": exp1})
            items.append({"product_id": prods[code].id, "quantity": q - half, "unit_cost": uc, "lot_name": f"{code}-L02", "expiry_date": exp2})
        else:
            items.append({"product_id": prods[code].id, "quantity": q, "unit_cost": uc})
        acc_value += money(q * uc)
    inv.initial_load(db, c, bp, start, items, None, is_demo=True)
    # ---------------------------------------------------------------- compras
    imp, lac, emp = suppliers[0], suppliers[1], suppliers[2]
    po1 = purchases.save_order(db, c, {"partner_id": imp.id, "date": day(2), "warehouse_id": bp.id, "supplier_reference": "COT-IAC-881",
                                       "lines": [{"product_id": prods["ARR-50"].id, "quantity": 80},
                                                 {"product_id": prods["FRI-100"].id, "quantity": 30},
                                                 {"product_id": prods["ACE-12"].id, "quantity": 40}]},
                               user_id=buyer.id if buyer else None, is_demo=True)
    purchases.confirm_order(db, c, po1, buyer.id if buyer else None)
    if po1.state == "to_approve":
        purchases.approve(db, c, po1, manager.id if manager else None, True, "Compra programada (DEMO)")
    purchases.receive_order(db, c, po1, day(4))
    purchases.bill_order(db, c, po1, day(5), "FAC-IAC-55120")
    po2 = purchases.save_order(db, c, {"partner_id": lac.id, "date": day(6), "warehouse_id": bp.id,
                                       "lines": [{"product_id": prods["LEC-1800"].id, "quantity": 40},
                                                 {"product_id": prods["CAF-400"].id, "quantity": 30}]}, user_id=buyer.id if buyer else None, is_demo=True)
    purchases.confirm_order(db, c, po2, buyer.id if buyer else None)
    if po2.state == "to_approve":
        purchases.approve(db, c, po2, manager.id if manager else None, True, "Reposición de lácteos (DEMO)")
    purchases.receive_order(db, c, po2, day(8), {po2.lines[0].id: Decimal(40), po2.lines[1].id: Decimal(20)},
                            {po2.lines[0].id: {"lot_name": "LEC-1800-L03", "expiry_date": today + timedelta(days=300)},
                             po2.lines[1].id: {"lot_name": "CAF-400-L03", "expiry_date": today + timedelta(days=360)}})
    po3 = purchases.save_order(db, c, {"partner_id": emp.id, "date": day(10), "warehouse_id": bp.id,
                                       "lines": [{"product_id": prods["BOL-100"].id, "quantity": 900, "unit_price": 92},
                                                 {"product_id": prods["DET-5"].id, "quantity": 120}],
                                       "notes": "Supera el límite de aprobación: queda pendiente para mostrar el control de compras"},
                               user_id=buyer.id if buyer else None, is_demo=True)
    purchases.confirm_order(db, c, po3, buyer.id if buyer else None)
    for sup, price in ((imp, 2050), (lac, 1990), (emp, 2120)):
        purchases.save_order(db, c, {"partner_id": sup.id, "date": day(12), "warehouse_id": bp.id, "tender_ref": "CONC-CAFE-01",
                                     "lines": [{"product_id": prods["CAF-400"].id, "quantity": 100, "unit_price": price}],
                                     "notes": "Cotización para concurso de café (DEMO)"}, user_id=buyer.id if buyer else None, is_demo=True)
    # ---------------------------------------------------------------- ventas y listas de precios
    may = Pricelist(company_id=cid, name="Mayoristas (5%)", discount_pct=Decimal(5), **demo)
    dist = Pricelist(company_id=cid, name="Distribuidores (8%)", discount_pct=Decimal(8), **demo)
    db.add_all([may, dist])
    db.flush()
    sp = seller.id if seller else None
    so1 = sales.save_order(db, c, {"partner_id": customers[0].id, "date": day(7), "warehouse_id": bp.id, "pricelist_id": may.id,
                                   "salesperson_id": sp, "commission_pct": Decimal(3),
                                   "lines": [{"product_id": prods["ARR-50"].id, "quantity": 40}, {"product_id": prods["ACE-12"].id, "quantity": 30},
                                             {"product_id": prods["REF-24"].id, "quantity": 60}, {"product_id": svc_del.id, "quantity": 1}]},
                           is_demo=True)
    sales.confirm_order(db, c, so1, override_credit=True)
    pk1 = sales.deliver_order(db, c, so1, day(8))
    sales.invoice_order(db, c, so1, day(8))
    so2 = sales.save_order(db, c, {"partner_id": customers[2].id, "date": day(11), "warehouse_id": bp.id, "salesperson_id": sp,
                                   "commission_pct": Decimal(2.5),
                                   "lines": [{"product_id": prods["LEC-1800"].id, "quantity": 12}, {"product_id": prods["CAF-400"].id, "quantity": 10},
                                             {"product_id": prods["DET-5"].id, "quantity": 25}]}, is_demo=True)
    sales.confirm_order(db, c, so2, override_credit=True)
    pk2 = sales.deliver_order(db, c, so2, day(13))
    so3 = sales.save_order(db, c, {"partner_id": customers[3].id, "date": day(14), "warehouse_id": bp.id, "pricelist_id": dist.id,
                                   "salesperson_id": sp, "commission_pct": Decimal(2),
                                   "lines": [{"product_id": prods["FRI-100"].id, "quantity": 15}, {"product_id": prods["AZU-50"].id, "quantity": 30}]},
                           is_demo=True)
    sales.confirm_order(db, c, so3, override_credit=True)
    sales.save_order(db, c, {"partner_id": customers[1].id, "date": day(15), "validity_date": day(15) + timedelta(days=15), "warehouse_id": bp.id,
                             "salesperson_id": sp, "lines": [{"product_id": prods["DET-5"].id, "quantity": 40},
                                                             {"product_id": prods["BOL-100"].id, "quantity": 50}]}, is_demo=True).state = "sent"
    # ---------------------------------------------------------------- producción
    bom = production.save_bom(db, c, {"product_id": kit.id, "name": "Canasta básica familiar", "quantity": 1, "labor_cost": Decimal(60),
                                      "components": [{"product_id": prods["ARR-50"].id, "quantity": 0.5}, {"product_id": prods["FRI-100"].id, "quantity": 0.25},
                                                     {"product_id": prods["AZU-50"].id, "quantity": 0.5}, {"product_id": prods["ACE-12"].id, "quantity": 1},
                                                     {"product_id": prods["BOL-100"].id, "quantity": 0.05}, {"product_id": papel.id, "quantity": 1}]},
                              is_demo=True)
    mo = production.create_order(db, c, {"bom_id": bom.id, "quantity": 20, "warehouse_id": bp.id, "date": day(9)}, is_demo=True)
    production.produce(db, c, mo, day(9))
    production.create_order(db, c, {"bom_id": bom.id, "quantity": 30, "warehouse_id": bp.id, "date": today,
                                     "notes": "Pedido especial para fin de mes (DEMO)"}, is_demo=True)
    # ---------------------------------------------------------------- inventario: traslado y ajuste
    inv.transfer(db, c, bp, bl, day(10), [{"product_id": prods["ARR-50"].id, "quantity": 30}, {"product_id": prods["REF-24"].id, "quantity": 80},
                                          {"product_id": kit.id, "quantity": 6}], is_demo=True)
    inv.adjust(db, c, bp, day(16), [{"product_id": prods["ACE-12"].id, "counted_qty": D(inv._quant(db, cid, prods["ACE-12"].id, bp.id, None).quantity) - 2},
                                    {"product_id": prods["DET-5"].id, "counted_qty": D(inv._quant(db, cid, prods["DET-5"].id, bp.id, None).quantity) + 1}],
               "Conteo cíclico mensual (DEMO)", is_demo=True)
    # ---------------------------------------------------------------- logística
    v1 = Vehicle(company_id=cid, plate="M 123-456", description="Camión Isuzu NPR 3.5 t (DEMO)", capacity_kg=Decimal(3500),
                 driver_name="Luis Alberto Gómez (DEMO)", **demo)
    v2 = Vehicle(company_id=cid, plate="M 654-321", description="Pick-up Toyota Hilux (DEMO)", capacity_kg=Decimal(900),
                 driver_name="José Daniel Herrera (DEMO)", **demo)
    db.add_all([v1, v2])
    db.flush()
    r1 = production.save_route(db, c, {"date": day(8), "vehicle_id": v1.id, "zone": "Managua oriental", "picking_ids": [pk1.id]}, is_demo=True)
    production.start_route(db, c, r1)
    production.confirm_delivery(db, c, pk1, True, "Marvin López (bodeguero del cliente)", "Entregado completo")
    production.save_route(db, c, {"date": today, "vehicle_id": v2.id, "zone": "Carretera a Masaya", "picking_ids": [pk2.id]}, is_demo=True)
    # ---------------------------------------------------------------- CRM
    leads = [("Abastecimiento mensual cadena de hoteles", None, "Hotel Las Palmas (DEMO)", "new", 180000, "Sitio web"),
             ("Contrato anual comedores escolares", customers[5].id if len(customers) > 5 else None, None, "qualified", 420000, "Referido"),
             ("Distribución en supermercados de Carazo", None, "Super Carazo (DEMO)", "negotiation", 260000, "Feria comercial"),
             ("Canastas navideñas para empleados", customers[4].id, None, "proposal", 95000, "Cliente actual"),
             ("Exportación de café a Costa Rica", None, "Café Tico Ltda. (DEMO)", "lost", 300000, "Llamada en frío"),
             ("Pedido de bebidas para festival", customers[3].id, None, "won", 45000, "Cliente actual")]
    for i, (name, pid, contact, stage, amt, src) in enumerate(leads):
        sales.save_lead(db, c, {"name": f"{name} (DEMO)", "partner_id": pid, "contact_name": contact, "stage": stage, "expected_revenue": Decimal(amt),
                                "source": src, "owner_id": sp, "expected_close": today + timedelta(days=15 + i * 10),
                                "next_activity": "Llamar para dar seguimiento" if stage not in ("won", "lost") else None,
                                "next_activity_date": today + timedelta(days=i - 2) if stage not in ("won", "lost") else None,
                                "lost_reason": "Precio de la competencia" if stage == "lost" else None,
                                "email": f"contacto{i}@prospecto-demo.ni", "phone": f"8888-00{i:02d}"}, user_id=sp, is_demo=True)
    # ---------------------------------------------------------------- punto de venta
    cash = db.scalar(select(BankAccount).where(BankAccount.company_id == cid, BankAccount.kind == "cash", BankAccount.currency_code == "NIO",
                                               BankAccount.is_demo.is_(True)).order_by(BankAccount.id))
    card = db.scalar(select(BankAccount).where(BankAccount.company_id == cid, BankAccount.kind == "bank", BankAccount.currency_code == "NIO",
                                               BankAccount.is_demo.is_(True)).order_by(BankAccount.id))
    if cash:
        cajero = _user(db, "cajero")
        yesterday = max(today - timedelta(days=1), start)
        s1 = sales.open_session(db, c, {"cash_account_id": cash.id, "card_account_id": card.id if card else None, "warehouse_id": bp.id,
                                        "opening_cash": Decimal(2000), "date": yesterday}, cajero.id if cajero else None, is_demo=True)
        for lines, method in (([("REF-24", 2), ("DET-5", 1)], "cash"), ([("CAN-FAM", 1)], "card"), ([("ACE-12", 3), ("AZU-50", 1)], "cash")):
            sales.pos_sale(db, c, s1, {"payment_method": method, "lines": [{"product_id": (prods.get(k) or kit).id, "quantity": q} for k, q in lines]})
        sales.close_session(db, c, s1, D(s1.expected_cash) - Decimal(50), "Faltante de C$ 50 por cambio mal entregado (DEMO)")
        s2 = sales.open_session(db, c, {"cash_account_id": cash.id, "card_account_id": card.id if card else None, "warehouse_id": bp.id,
                                        "opening_cash": Decimal(2000), "date": today}, cajero.id if cajero else None, is_demo=True)
        sales.pos_sale(db, c, s2, {"payment_method": "cash", "amount_paid": Decimal(2000),
                                   "lines": [{"product_id": prods["REF-24"].id, "quantity": 1}, {"product_id": prods["BOL-100"].id, "quantity": 2}]})
    db.flush()


def purge(db: Session, cid: int):
    """Elimina los documentos de operaciones marcados como demostración (antes de borrar facturas, pagos y asientos)."""
    from ..models import Invoice, InvoiceLine, InvoiceReconciliation, ReturnOrder, TreasuryMove

    demo_inv = select(Invoice.id).where(Invoice.company_id == cid, Invoice.is_demo.is_(True))
    db.execute(delete(InvoiceReconciliation).where(InvoiceReconciliation.company_id == cid, (
        InvoiceReconciliation.credit_id.in_(demo_inv) | InvoiceReconciliation.debit_id.in_(demo_inv))))
    db.execute(delete(ReturnOrder).where(ReturnOrder.company_id == cid, ReturnOrder.is_demo.is_(True)))
    db.execute(delete(TreasuryMove).where(TreasuryMove.company_id == cid, TreasuryMove.is_demo.is_(True)))
    db.execute(update(Invoice).where(Invoice.company_id == cid, Invoice.is_demo.is_(True)).values(picking_id=None, warehouse_id=None))
    db.execute(update(InvoiceLine).where(InvoiceLine.invoice_id.in_(demo_inv)).values(product_id=None))
    db.execute(delete(PosOrder).where(PosOrder.company_id == cid, PosOrder.is_demo.is_(True)))
    db.execute(delete(PosSession).where(PosSession.company_id == cid, PosSession.is_demo.is_(True)))
    db.execute(update(Picking).where(Picking.company_id == cid).values(route_id=None).where(
        Picking.route_id.in_(select(DeliveryRoute.id).where(DeliveryRoute.company_id == cid, DeliveryRoute.is_demo.is_(True)))))
    db.execute(delete(Picking).where(Picking.company_id == cid, Picking.is_demo.is_(True)))
    db.execute(delete(DeliveryRoute).where(DeliveryRoute.company_id == cid, DeliveryRoute.is_demo.is_(True)))
    db.execute(delete(Vehicle).where(Vehicle.company_id == cid, Vehicle.is_demo.is_(True)))
    db.execute(delete(ProductionOrder).where(ProductionOrder.company_id == cid, ProductionOrder.is_demo.is_(True)))
    db.execute(delete(Bom).where(Bom.company_id == cid, Bom.is_demo.is_(True)))
    db.execute(delete(Lead).where(Lead.company_id == cid, Lead.is_demo.is_(True)))
    so_ids = select(SaleOrder.id).where(SaleOrder.company_id == cid, SaleOrder.is_demo.is_(True))
    db.execute(delete(SaleOrderLine).where(SaleOrderLine.order_id.in_(so_ids)))
    db.execute(delete(SaleOrder).where(SaleOrder.company_id == cid, SaleOrder.is_demo.is_(True)))
    po_ids = select(PurchaseOrder.id).where(PurchaseOrder.company_id == cid, PurchaseOrder.is_demo.is_(True))
    db.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.order_id.in_(po_ids)))
    db.execute(delete(PurchaseOrder).where(PurchaseOrder.company_id == cid, PurchaseOrder.is_demo.is_(True)))
    db.execute(update(SaleOrder).where(SaleOrder.company_id == cid).values(pricelist_id=None).where(
        SaleOrder.pricelist_id.in_(select(Pricelist.id).where(Pricelist.company_id == cid, Pricelist.is_demo.is_(True)))))
    db.execute(delete(Pricelist).where(Pricelist.company_id == cid, Pricelist.is_demo.is_(True)))
    db.execute(delete(StockMove).where(StockMove.company_id == cid, StockMove.is_demo.is_(True)))
    demo_products = select(Product.id).where(Product.company_id == cid, Product.is_demo.is_(True))
    # Productos demo sin documentos reales: se eliminan con sus existencias y lotes; las existencias se recalculan desde el kardex
    used = select(StockMove.product_id).where(StockMove.company_id == cid)
    invoiced = select(InvoiceLine.product_id).where(InvoiceLine.product_id.is_not(None))
    removable = select(Product.id).where(Product.company_id == cid, Product.is_demo.is_(True), Product.id.not_in(used),
                                         Product.id.not_in(invoiced))
    db.execute(delete(StockQuant).where(StockQuant.product_id.in_(removable)))
    db.execute(delete(Lot).where(Lot.product_id.in_(removable)))
    db.execute(delete(Product).where(Product.id.in_(removable)))
    db.execute(delete(Lot).where(Lot.company_id == cid, Lot.is_demo.is_(True), Lot.id.not_in(
        select(StockMove.lot_id).where(StockMove.company_id == cid, StockMove.lot_id.is_not(None)))))
    used_wh = select(StockMove.warehouse_id).where(StockMove.company_id == cid)
    db.execute(delete(StockQuant).where(StockQuant.company_id == cid, StockQuant.warehouse_id.in_(
        select(Warehouse.id).where(Warehouse.company_id == cid, Warehouse.is_demo.is_(True), Warehouse.id.not_in(used_wh)))))
    db.execute(delete(Warehouse).where(Warehouse.company_id == cid, Warehouse.is_demo.is_(True), Warehouse.id.not_in(used_wh),
                                       Warehouse.id.not_in(select(SaleOrder.warehouse_id).where(SaleOrder.company_id == cid, SaleOrder.warehouse_id.is_not(None))),
                                       Warehouse.id.not_in(select(PurchaseOrder.warehouse_id).where(PurchaseOrder.company_id == cid, PurchaseOrder.warehouse_id.is_not(None))),
                                       Warehouse.id.not_in(select(Invoice.warehouse_id).where(Invoice.company_id == cid, Invoice.warehouse_id.is_not(None))),
                                       Warehouse.id.not_in(select(ReturnOrder.warehouse_id).where(ReturnOrder.company_id == cid))))
    rebuild_stock(db, cid)
    db.flush()


def rebuild_stock(db: Session, cid: int):
    """Recalcula existencias, valor y costo promedio a partir del kardex (tras eliminar movimientos de demostración)."""
    db.execute(update(StockQuant).where(StockQuant.company_id == cid).values(quantity=0))
    for pid, wid, lid, q in db.execute(select(StockMove.product_id, StockMove.warehouse_id, StockMove.lot_id, func.sum(StockMove.quantity))
                                       .where(StockMove.company_id == cid).group_by(StockMove.product_id, StockMove.warehouse_id, StockMove.lot_id)):
        inv._quant(db, cid, pid, wid, lid).quantity = q
    totals = {pid: (q, v) for pid, q, v in db.execute(select(StockMove.product_id, func.sum(StockMove.quantity), func.sum(StockMove.value))
                                                      .where(StockMove.company_id == cid).group_by(StockMove.product_id))}
    for p in db.scalars(select(Product).where(Product.company_id == cid)):
        q, v = totals.get(p.id, (0, 0))
        p.qty_on_hand, p.stock_value = D(q), money(v) if D(q) else ZERO
        p.avg_cost = (D(v) / D(q)).quantize(Decimal("0.000001")) if D(q) > 0 else p.avg_cost
