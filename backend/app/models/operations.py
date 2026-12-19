"""Modelos de operaciones: inventarios (kardex perpetuo), lotes, ventas, CRM, punto de venta, compras,
logística y producción. Todos los documentos generan sus asientos contables a través del motor contable."""
import datetime as _dt
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import MONEY, RATE, CompanyScoped, DemoFlag, utcnow
from .partners import Partner


# ------------------------------------------------------------------ inventarios
class Product(Base, CompanyScoped, DemoFlag):
    """Producto o servicio. Los productos almacenables llevan existencias y costo promedio ponderado perpetuo."""

    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200), index=True)
    barcode: Mapped[str | None] = mapped_column(String(60), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="product")  # product (almacenable) / consumable / service
    category: Mapped[str | None] = mapped_column(String(80))
    uom: Mapped[str] = mapped_column(String(20), default="Unidad")
    sale_price: Mapped[Decimal] = mapped_column(RATE, default=0)
    purchase_price: Mapped[Decimal] = mapped_column(RATE, default=0)  # último costo de compra de referencia
    qty_on_hand: Mapped[Decimal] = mapped_column(RATE, default=0)  # existencias totales (todas las bodegas)
    stock_value: Mapped[Decimal] = mapped_column(MONEY, default=0)  # valor total al costo promedio (C$)
    avg_cost: Mapped[Decimal] = mapped_column(RATE, default=0)
    sale_tax_codes: Mapped[list] = mapped_column(JSON, default=list)
    purchase_tax_codes: Mapped[list] = mapped_column(JSON, default=list)
    income_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    expense_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    inventory_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    cogs_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    tracking: Mapped[str] = mapped_column(String(8), default="none")  # none / lot
    use_expiry: Mapped[bool] = mapped_column(Boolean, default=False)
    min_stock: Mapped[Decimal] = mapped_column(RATE, default=0)
    reorder_qty: Mapped[Decimal] = mapped_column(RATE, default=0)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    weight_kg: Mapped[Decimal] = mapped_column(RATE, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Warehouse(Base, CompanyScoped, DemoFlag):
    __tablename__ = "warehouses"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    address: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Lot(Base, CompanyScoped, DemoFlag):
    __tablename__ = "stock_lots"
    __table_args__ = (UniqueConstraint("product_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    expiry_date: Mapped[_dt.date | None] = mapped_column(Date, index=True)
    notes: Mapped[str | None] = mapped_column(Text)


class StockQuant(Base, CompanyScoped):
    """Existencia por producto, bodega y lote."""

    __tablename__ = "stock_quants"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    lot_id: Mapped[int | None] = mapped_column(ForeignKey("stock_lots.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(RATE, default=0)


class StockMove(Base, CompanyScoped, DemoFlag):
    """Línea de kardex. quantity y value llevan signo (+ entrada, − salida); balance_* son los saldos del producto
    (todas las bodegas) después del movimiento."""

    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    lot_id: Mapped[int | None] = mapped_column(ForeignKey("stock_lots.id"))
    move_type: Mapped[str] = mapped_column(String(20), index=True)
    quantity: Mapped[Decimal] = mapped_column(RATE)
    unit_cost: Mapped[Decimal] = mapped_column(RATE, default=0)
    value: Mapped[Decimal] = mapped_column(MONEY, default=0)
    balance_qty: Mapped[Decimal] = mapped_column(RATE, default=0)
    balance_value: Mapped[Decimal] = mapped_column(MONEY, default=0)
    reference: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    origin_model: Mapped[str | None] = mapped_column(String(40))
    origin_id: Mapped[int | None] = mapped_column(Integer)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    picking_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    seq: Mapped[int] = mapped_column(Integer, default=0, index=True)  # orden cronológico estricto del kardex


class Picking(Base, CompanyScoped, DemoFlag):
    """Recepción (in) o despacho (out) de mercadería, con su estado de entrega para logística."""

    __tablename__ = "pickings"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(4))  # in / out
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    origin_model: Mapped[str | None] = mapped_column(String(40))
    origin_id: Mapped[int | None] = mapped_column(Integer, index=True)
    origin_number: Mapped[str | None] = mapped_column(String(40))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    state: Mapped[str] = mapped_column(String(12), default="done")
    # logística (solo despachos): pending / in_route / delivered / failed
    shipping_state: Mapped[str | None] = mapped_column(String(12))
    route_id: Mapped[int | None] = mapped_column(ForeignKey("delivery_routes.id"))
    address: Mapped[str | None] = mapped_column(String(300))
    received_by: Mapped[str | None] = mapped_column(String(120))
    delivered_at: Mapped[_dt.datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_notes: Mapped[str | None] = mapped_column(Text)
    weight_kg: Mapped[Decimal] = mapped_column(RATE, default=0)
    value: Mapped[Decimal] = mapped_column(MONEY, default=0)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    lines: Mapped[list] = mapped_column(JSON, default=list)  # [{product_id, code, name, quantity, lot}]
    partner: Mapped[Partner | None] = relationship()


# ------------------------------------------------------------------ ventas y CRM
class Pricelist(Base, CompanyScoped, DemoFlag):
    __tablename__ = "pricelists"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    discount_pct: Mapped[Decimal] = mapped_column(RATE, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Lead(Base, CompanyScoped, DemoFlag):
    __tablename__ = "crm_leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    contact_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(40))
    stage: Mapped[str] = mapped_column(String(12), default="new", index=True)
    expected_revenue: Mapped[Decimal] = mapped_column(MONEY, default=0)
    probability: Mapped[int] = mapped_column(Integer, default=10)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str | None] = mapped_column(String(60))
    expected_close: Mapped[_dt.date | None] = mapped_column(Date)
    next_activity: Mapped[str | None] = mapped_column(String(200))
    next_activity_date: Mapped[_dt.date | None] = mapped_column(Date, index=True)
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    sale_order_id: Mapped[int | None] = mapped_column(Integer)
    closed_at: Mapped[_dt.date | None] = mapped_column(Date)
    partner: Mapped[Partner | None] = relationship()


class SaleOrder(Base, CompanyScoped, DemoFlag):
    __tablename__ = "sale_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    validity_date: Mapped[_dt.date | None] = mapped_column(Date)
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    pricelist_id: Mapped[int | None] = mapped_column(ForeignKey("pricelists.id"))
    salesperson_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    commission_pct: Mapped[Decimal] = mapped_column(RATE, default=0)
    lead_id: Mapped[int | None] = mapped_column(Integer)
    # draft (cotización) / sent / confirmed / done / cancelled
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    delivery_status: Mapped[str] = mapped_column(String(10), default="none")  # none / partial / full
    invoice_status: Mapped[str] = mapped_column(String(10), default="no")  # no / partial / invoiced
    amount_untaxed: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_tax: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    invoice_ids: Mapped[list] = mapped_column(JSON, default=list)
    address: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[_dt.date | None] = mapped_column(Date)
    partner: Mapped[Partner] = relationship()
    lines: Mapped[list["SaleOrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan", order_by="SaleOrderLine.sequence")


class SaleOrderLine(Base):
    __tablename__ = "sale_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sale_orders.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(RATE, default=1)
    unit_price: Mapped[Decimal] = mapped_column(RATE, default=0)
    discount_pct: Mapped[Decimal] = mapped_column(RATE, default=0)
    tax_codes: Mapped[list] = mapped_column(JSON, default=list)
    subtotal: Mapped[Decimal] = mapped_column(MONEY, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    qty_delivered: Mapped[Decimal] = mapped_column(RATE, default=0)
    qty_invoiced: Mapped[Decimal] = mapped_column(RATE, default=0)
    order: Mapped[SaleOrder] = relationship(back_populates="lines")


# ------------------------------------------------------------------ punto de venta
class PosSession(Base, CompanyScoped, DemoFlag):
    __tablename__ = "pos_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40))
    cash_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))  # caja (BankAccount kind=cash)
    card_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))  # banco para tarjeta/transferencia
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    opened_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[_dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    opening_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    state: Mapped[str] = mapped_column(String(10), default="open")  # open / closed
    cash_sales: Mapped[Decimal] = mapped_column(MONEY, default=0)
    other_sales: Mapped[Decimal] = mapped_column(MONEY, default=0)
    expected_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    counted_cash: Mapped[Decimal | None] = mapped_column(MONEY)
    difference: Mapped[Decimal] = mapped_column(MONEY, default=0)
    difference_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    closed_at: Mapped[_dt.datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(Text)


class PosOrder(Base, CompanyScoped, DemoFlag):
    __tablename__ = "pos_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("pos_sessions.id"), index=True)
    number: Mapped[str] = mapped_column(String(40))
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    payment_method: Mapped[str] = mapped_column(String(12), default="cash")  # cash / card / transfer / mixed / credit
    payments: Mapped[list | None] = mapped_column(JSON)  # [{method, amount, payment_id}] (pagos combinados)
    authorized_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # supervisor que autorizó descuento/crédito
    amount_untaxed: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_tax: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_paid: Mapped[Decimal] = mapped_column(MONEY, default=0)
    change: Mapped[Decimal] = mapped_column(MONEY, default=0)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"))
    picking_id: Mapped[int | None] = mapped_column(ForeignKey("pickings.id"))
    lines: Mapped[list] = mapped_column(JSON, default=list)
    state: Mapped[str] = mapped_column(String(10), default="paid")  # paid / credit / refunded / partial_ref / cancelled
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    partner: Mapped[Partner] = relationship()


# ------------------------------------------------------------------ compras
class PurchaseOrder(Base, CompanyScoped, DemoFlag):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    expected_date: Mapped[_dt.date | None] = mapped_column(Date)
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("warehouses.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    # draft (solicitud de cotización) / to_approve / approved / done / rejected / cancelled
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    receipt_status: Mapped[str] = mapped_column(String(10), default="none")  # none / partial / full
    bill_status: Mapped[str] = mapped_column(String(10), default="no")  # no / partial / billed
    tender_ref: Mapped[str | None] = mapped_column(String(40), index=True)  # agrupa cotizaciones a comparar
    supplier_reference: Mapped[str | None] = mapped_column(String(60))
    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[_dt.date | None] = mapped_column(Date)
    approval_note: Mapped[str | None] = mapped_column(String(300))
    amount_untaxed: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_tax: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    withholding_codes: Mapped[list] = mapped_column(JSON, default=list)
    invoice_ids: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    partner: Mapped[Partner] = relationship()
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan",
                                                          order_by="PurchaseOrderLine.sequence")


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(RATE, default=1)
    unit_price: Mapped[Decimal] = mapped_column(RATE, default=0)
    discount_pct: Mapped[Decimal] = mapped_column(RATE, default=0)
    tax_codes: Mapped[list] = mapped_column(JSON, default=list)
    subtotal: Mapped[Decimal] = mapped_column(MONEY, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    qty_received: Mapped[Decimal] = mapped_column(RATE, default=0)
    qty_billed: Mapped[Decimal] = mapped_column(RATE, default=0)
    order: Mapped[PurchaseOrder] = relationship(back_populates="lines")


# ------------------------------------------------------------------ logística
class Vehicle(Base, CompanyScoped, DemoFlag):
    __tablename__ = "vehicles"
    id: Mapped[int] = mapped_column(primary_key=True)
    plate: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(120))
    capacity_kg: Mapped[Decimal] = mapped_column(RATE, default=0)
    driver_name: Mapped[str | None] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DeliveryRoute(Base, CompanyScoped, DemoFlag):
    __tablename__ = "delivery_routes"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id"))
    driver_name: Mapped[str | None] = mapped_column(String(120))
    zone: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(12), default="planned")  # planned / in_transit / done / cancelled
    notes: Mapped[str | None] = mapped_column(Text)


# ------------------------------------------------------------------ producción
class Bom(Base, CompanyScoped, DemoFlag):
    """Lista de materiales: componentes necesarios para fabricar `quantity` unidades del producto."""

    __tablename__ = "boms"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[Decimal] = mapped_column(RATE, default=1)
    components: Mapped[list] = mapped_column(JSON, default=list)  # [{product_id, quantity}]
    labor_cost: Mapped[Decimal] = mapped_column(MONEY, default=0)  # mano de obra / costos indirectos por lote
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text)


class ProductionOrder(Base, CompanyScoped, DemoFlag):
    __tablename__ = "production_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40))
    bom_id: Mapped[int] = mapped_column(ForeignKey("boms.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(RATE)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    state: Mapped[str] = mapped_column(String(12), default="draft")  # draft / done / cancelled
    lot_name: Mapped[str | None] = mapped_column(String(60))
    expiry_date: Mapped[_dt.date | None] = mapped_column(Date)
    material_cost: Mapped[Decimal] = mapped_column(MONEY, default=0)
    labor_cost: Mapped[Decimal] = mapped_column(MONEY, default=0)
    total_cost: Mapped[Decimal] = mapped_column(MONEY, default=0)
    unit_cost: Mapped[Decimal] = mapped_column(RATE, default=0)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
