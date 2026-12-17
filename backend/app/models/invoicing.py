import datetime as _dt
from datetime import date
from decimal import Decimal

from sqlalchemy import JSON, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import MONEY, RATE, CompanyScoped, DemoFlag
from .partners import Partner


class Invoice(Base, CompanyScoped, DemoFlag):
    """Documento comercial: factura de venta, factura de compra/gasto y sus notas de crédito."""

    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    # out_invoice (venta), in_invoice (compra/gasto), out_refund, in_refund
    move_type: Mapped[str] = mapped_column(String(12), index=True)
    number: Mapped[str | None] = mapped_column(String(40), index=True)
    supplier_reference: Mapped[str | None] = mapped_column(String(60))  # Nº factura del proveedor
    fiscal_number: Mapped[str | None] = mapped_column(String(40))  # numeración autorizada DGI (serie + correlativo)
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    due_date: Mapped[_dt.date] = mapped_column(Date, index=True)
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    exchange_rate: Mapped[Decimal] = mapped_column(RATE, default=1)
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft/posted/cancelled
    payment_state: Mapped[str] = mapped_column(String(12), default="not_paid")  # not_paid/partial/paid
    amount_untaxed: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_tax: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    amount_residual: Mapped[Decimal] = mapped_column(MONEY, default=0)  # en moneda del documento
    # retenciones aplicables al pago (códigos de impuestos), p.ej. ["RET-IR-2"]
    withholding_codes: Mapped[list] = mapped_column(JSON, default=list)
    expense_category: Mapped[str | None] = mapped_column(String(40))  # compra / gasto / servicio
    notes: Mapped[str | None] = mapped_column(Text)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    refund_of_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    partner: Mapped[Partner] = relationship()
    lines: Mapped[list["InvoiceLine"]] = relationship(back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.sequence")


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(String(300))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    cost_center_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id"))
    quantity: Mapped[Decimal] = mapped_column(RATE, default=1)
    unit_price: Mapped[Decimal] = mapped_column(RATE, default=0)
    discount_pct: Mapped[Decimal] = mapped_column(RATE, default=0)
    tax_codes: Mapped[list] = mapped_column(JSON, default=list)  # p.ej. ["IVA-15"]
    subtotal: Mapped[Decimal] = mapped_column(MONEY, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    total: Mapped[Decimal] = mapped_column(MONEY, default=0)
    # Integración futura: producto de inventario, proyecto, etc.
    product_ref: Mapped[str | None] = mapped_column(String(60))
    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Payment(Base, CompanyScoped, DemoFlag):
    """Cobro (inbound) o pago (outbound), en caja o banco, con aplicación a facturas y retenciones."""

    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str | None] = mapped_column(String(40), index=True)
    payment_type: Mapped[str] = mapped_column(String(10))  # inbound/outbound
    partner_id: Mapped[int] = mapped_column(ForeignKey("partners.id"), index=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    exchange_rate: Mapped[Decimal] = mapped_column(RATE, default=1)
    amount: Mapped[Decimal] = mapped_column(MONEY)  # monto neto que entra/sale de caja/banco
    withholding_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    method: Mapped[str] = mapped_column(String(20), default="transfer")  # cash/transfer/check/card
    reference: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(12), default="posted")  # posted/cancelled
    notes: Mapped[str | None] = mapped_column(Text)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    partner: Mapped[Partner] = relationship()
    allocations: Mapped[list["PaymentAllocation"]] = relationship(back_populates="payment", cascade="all, delete-orphan")


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), index=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)  # monto liquidado de la factura (incluye retenciones)
    withholding_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    withholding_detail: Mapped[dict | None] = mapped_column(JSON)
    payment: Mapped[Payment] = relationship(back_populates="allocations")
    invoice: Mapped["Invoice"] = relationship()
