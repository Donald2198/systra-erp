import datetime as _dt
from datetime import date
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import MONEY, RATE, CompanyScoped, DemoFlag

# Tipos internos de cuenta (determinan comportamiento en reportes y procesos automáticos)
ACCOUNT_TYPES = {
    "asset_cash": ("Banco y efectivo", "asset", "debit"),
    "asset_receivable": ("Por cobrar", "asset", "debit"),
    "asset_current": ("Activos corrientes", "asset", "debit"),
    "asset_inventory": ("Inventarios", "asset", "debit"),
    "asset_fixed": ("Activos fijos", "asset", "debit"),
    "asset_contra": ("Depreciación/amortización acumulada", "asset", "credit"),
    "asset_noncurrent": ("Activos no circulantes", "asset", "debit"),
    "liability_payable": ("Por pagar", "liability", "credit"),
    "liability_credit_card": ("Tarjeta de crédito", "liability", "credit"),
    "liability_current": ("Pasivos corrientes", "liability", "credit"),
    "liability_noncurrent": ("Pasivos no corrientes", "liability", "credit"),
    "equity": ("Capital", "equity", "credit"),
    "equity_current_year": ("Ganancias del año corriente", "equity", "credit"),
    "income": ("Ingreso", "income", "credit"),
    "income_contra": ("Descuentos/devoluciones sobre ventas", "income", "debit"),
    "income_other": ("Otro ingreso", "income", "credit"),
    "cost_of_revenue": ("Costo de ingresos", "expense", "debit"),
    "expense": ("Gastos", "expense", "debit"),
    "expense_depreciation": ("Depreciación", "expense", "debit"),
    "expense_other": ("Otros gastos", "expense", "debit"),
    "expense_income_tax": ("Impuesto sobre la renta", "expense", "debit"),
}
BALANCE_SHEET_CLASSES = {"asset", "liability", "equity"}


class Account(Base, CompanyScoped):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(200))
    level: Mapped[int] = mapped_column(Integer)  # 1 clase, 2 grupo, 3 subgrupo, 4 cuenta de detalle
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    is_group: Mapped[bool] = mapped_column(Boolean, default=False)  # las cuentas de grupo no reciben movimientos
    account_type: Mapped[str] = mapped_column(String(40))
    account_class: Mapped[str] = mapped_column(String(20))  # asset/liability/equity/income/expense
    nature: Mapped[str] = mapped_column(String(6))  # debit/credit
    currency_code: Mapped[str | None] = mapped_column(String(3))  # restringe la moneda de los movimientos
    reconcile: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    source_type: Mapped[str | None] = mapped_column(String(80))  # "Tipo" original del Excel
    source_group: Mapped[str | None] = mapped_column(String(160))  # "Grupo" original del Excel
    notes: Mapped[str | None] = mapped_column(Text)
    parent: Mapped["Account | None"] = relationship(remote_side="Account.id")


class CostCenter(Base, CompanyScoped, DemoFlag):
    __tablename__ = "cost_centers"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Journal(Base, CompanyScoped):
    __tablename__ = "journals"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    # general, sale, purchase, cash, bank, opening, closing, depreciation, fx
    journal_type: Mapped[str] = mapped_column(String(20))
    default_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    next_number: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class FiscalYear(Base, CompanyScoped):
    __tablename__ = "fiscal_years"
    __table_args__ = (UniqueConstraint("company_id", "year"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer)
    date_start: Mapped[_dt.date] = mapped_column(Date)
    date_end: Mapped[_dt.date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(10), default="open")  # open/closed
    closing_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", use_alter=True, ondelete="SET NULL"))
    opening_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", use_alter=True, ondelete="SET NULL"))
    periods: Mapped[list["Period"]] = relationship(back_populates="fiscal_year", cascade="all, delete-orphan", order_by="Period.month")


class Period(Base, CompanyScoped):
    __tablename__ = "periods"
    __table_args__ = (UniqueConstraint("company_id", "fiscal_year_id", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    fiscal_year_id: Mapped[int] = mapped_column(ForeignKey("fiscal_years.id", ondelete="CASCADE"))
    month: Mapped[int] = mapped_column(Integer)
    date_start: Mapped[_dt.date] = mapped_column(Date)
    date_end: Mapped[_dt.date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(10), default="open")  # open/closed
    fiscal_year: Mapped[FiscalYear] = relationship(back_populates="periods")


class JournalEntry(Base, CompanyScoped, DemoFlag):
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    journal_id: Mapped[int] = mapped_column(ForeignKey("journals.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    number: Mapped[str | None] = mapped_column(String(40), index=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    reference: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(400))
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft/posted/cancelled
    # manual / invoice / payment / depreciation / fx_revaluation / closing / opening / bank / reversal / import
    origin: Mapped[str] = mapped_column(String(30), default="manual")
    origin_model: Mapped[str | None] = mapped_column(String(40))
    origin_id: Mapped[int | None] = mapped_column(Integer)
    is_closing: Mapped[bool] = mapped_column(Boolean, default=False)
    reversed_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    reversal_of_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    exchange_rate: Mapped[Decimal] = mapped_column(RATE, default=1)
    total_debit: Mapped[Decimal] = mapped_column(MONEY, default=0)
    total_credit: Mapped[Decimal] = mapped_column(MONEY, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[_dt.date | None] = mapped_column(Date)
    journal: Mapped[Journal] = relationship()
    lines: Mapped[list["JournalLine"]] = relationship(back_populates="entry", cascade="all, delete-orphan", order_by="JournalLine.sequence")


class JournalLine(Base, CompanyScoped, DemoFlag):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0", name="ck_line_non_negative"),
        CheckConstraint("NOT (debit > 0 AND credit > 0)", name="ck_line_one_side"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"), index=True)
    cost_center_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id"), index=True)
    description: Mapped[str | None] = mapped_column(String(300))
    debit: Mapped[Decimal] = mapped_column(MONEY, default=0)  # en moneda de la empresa (NIO)
    credit: Mapped[Decimal] = mapped_column(MONEY, default=0)
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    amount_currency: Mapped[Decimal] = mapped_column(MONEY, default=0)  # con signo (+debe / -haber)
    # copia desnormalizada para reportes rápidos e índices
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    posted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    bank_reconciled: Mapped[bool] = mapped_column(Boolean, default=False)
    entry: Mapped[JournalEntry] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship()


class Tax(Base, CompanyScoped):
    __tablename__ = "taxes"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    # vat_sale, vat_purchase, withholding_ir, withholding_municipal, payroll, other
    tax_kind: Mapped[str] = mapped_column(String(30))
    scope: Mapped[str] = mapped_column(String(10))  # sale/purchase/payroll/both
    rate: Mapped[Decimal] = mapped_column(RATE)  # porcentaje, p.ej. 15.0
    is_withholding: Mapped[bool] = mapped_column(Boolean, default=False)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    legal_basis: Mapped[str | None] = mapped_column(String(300))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # validado por contador contra normativa
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    account: Mapped[Account | None] = relationship()


class Budget(Base, CompanyScoped, DemoFlag):
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    year: Mapped[int] = mapped_column(Integer)
    cost_center_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id"))
    state: Mapped[str] = mapped_column(String(12), default="draft")  # draft/approved
    notes: Mapped[str | None] = mapped_column(Text)
    lines: Mapped[list["BudgetLine"]] = relationship(back_populates="budget", cascade="all, delete-orphan")


class BudgetLine(Base):
    __tablename__ = "budget_lines"
    __table_args__ = (UniqueConstraint("budget_id", "account_id", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE"))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    month: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    budget: Mapped[Budget] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship()
