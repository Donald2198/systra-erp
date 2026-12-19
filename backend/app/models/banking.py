import datetime as _dt
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .accounting import Account
from .base import MONEY, CompanyScoped, DemoFlag


class BankAccount(Base, CompanyScoped, DemoFlag):
    """Caja o cuenta bancaria ligada a una cuenta contable de efectivo."""

    __tablename__ = "bank_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="bank")  # bank/cash
    cash_type: Mapped[str | None] = mapped_column(String(12))  # cajas: general / petty (caja chica) / pos
    bank_name: Mapped[str | None] = mapped_column(String(80))
    account_number: Mapped[str | None] = mapped_column(String(40))
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journals.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    account: Mapped[Account] = relationship()


class BankStatement(Base, CompanyScoped, DemoFlag):
    __tablename__ = "bank_statements"
    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    date_from: Mapped[_dt.date] = mapped_column(Date)
    date_to: Mapped[_dt.date] = mapped_column(Date)
    balance_start: Mapped[Decimal] = mapped_column(MONEY, default=0)
    balance_end: Mapped[Decimal] = mapped_column(MONEY, default=0)
    state: Mapped[str] = mapped_column(String(12), default="open")  # open/reconciled
    lines: Mapped[list["BankStatementLine"]] = relationship(back_populates="statement", cascade="all, delete-orphan", order_by="BankStatementLine.date")


class BankStatementLine(Base):
    __tablename__ = "bank_statement_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    statement_id: Mapped[int] = mapped_column(ForeignKey("bank_statements.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(300))
    reference: Mapped[str | None] = mapped_column(String(80))
    amount: Mapped[Decimal] = mapped_column(MONEY)  # + depósito / - retiro (moneda de la cuenta)
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False)
    journal_line_id: Mapped[int | None] = mapped_column(ForeignKey("journal_lines.id", ondelete="SET NULL"))
    statement: Mapped[BankStatement] = relationship(back_populates="lines")
