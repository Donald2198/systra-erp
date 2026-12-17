import datetime as _dt
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import MONEY, CompanyScoped, DemoFlag


class FixedAsset(Base, CompanyScoped, DemoFlag):
    __tablename__ = "fixed_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    acquisition_date: Mapped[_dt.date] = mapped_column(Date)
    depreciation_start: Mapped[_dt.date] = mapped_column(Date)
    cost: Mapped[Decimal] = mapped_column(MONEY)
    salvage_value: Mapped[Decimal] = mapped_column(MONEY, default=0)
    useful_life_months: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20), default="straight_line")
    asset_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    depreciation_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))  # acumulada (contra-activo)
    expense_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    cost_center_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    state: Mapped[str] = mapped_column(String(12), default="running")  # draft/running/fully_depreciated/disposed
    disposal_date: Mapped[_dt.date | None] = mapped_column(Date)
    disposal_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    depreciation_lines: Mapped[list["DepreciationLine"]] = relationship(back_populates="asset", cascade="all, delete-orphan", order_by="DepreciationLine.date")


class DepreciationLine(Base):
    __tablename__ = "depreciation_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("fixed_assets.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    accumulated: Mapped[Decimal] = mapped_column(MONEY)
    book_value: Mapped[Decimal] = mapped_column(MONEY)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", ondelete="SET NULL"))
    asset: Mapped[FixedAsset] = relationship(back_populates="depreciation_lines")
