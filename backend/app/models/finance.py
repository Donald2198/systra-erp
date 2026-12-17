"""Finanzas (líneas de crédito, préstamos, inversiones y flujo proyectado) y Caja de resguardo (bóveda, arqueos)."""
import datetime as _dt
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .accounting import Account
from .base import MONEY, RATE, CompanyScoped, DemoFlag


# ------------------------------------------------------------------ finanzas
class FinInstrument(Base, CompanyScoped, DemoFlag):
    """Instrumento financiero: línea de crédito o préstamo (pasivo) o inversión/depósito a plazo (activo).
    El saldo se obtiene SIEMPRE del libro mayor de su cuenta contable, no de un campo guardado."""

    __tablename__ = "fin_instruments"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # credit_line / loan / investment
    name: Mapped[str] = mapped_column(String(120))
    institution: Mapped[str | None] = mapped_column(String(120))
    reference: Mapped[str | None] = mapped_column(String(60))  # n.º de contrato / certificado
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    limit_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)  # cupo (crédito) o monto pactado
    rate: Mapped[Decimal] = mapped_column(RATE, default=0)  # tasa nominal anual %
    start_date: Mapped[_dt.date] = mapped_column(Date)
    maturity_date: Mapped[_dt.date | None] = mapped_column(Date)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))  # pasivo o activo del instrumento
    interest_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))  # gasto o ingreso por intereses
    state: Mapped[str] = mapped_column(String(10), default="active")  # active / closed
    notes: Mapped[str | None] = mapped_column(Text)
    account: Mapped[Account] = relationship(foreign_keys=[account_id])
    movements: Mapped[list["FinMovement"]] = relationship(back_populates="instrument", cascade="all, delete-orphan",
                                                          order_by="FinMovement.date")


class FinMovement(Base, CompanyScoped, DemoFlag):
    """Movimiento de un instrumento; cada uno genera su asiento contable."""

    __tablename__ = "fin_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("fin_instruments.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date)
    # crédito: draw (desembolso), repay (abono a capital), interest (pago de intereses)
    # inversión: invest (aporte), withdraw (retiro/vencimiento), interest (rendimiento cobrado)
    kind: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(MONEY)  # en moneda del instrumento
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    description: Mapped[str | None] = mapped_column(String(300))
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    instrument: Mapped[FinInstrument] = relationship(back_populates="movements")


class CashPlanItem(Base, CompanyScoped, DemoFlag):
    """Partida manual del flujo de caja proyectado (lo que no está en facturas: planilla, impuestos, préstamos…)."""

    __tablename__ = "cash_plan_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40), default="otros")
    direction: Mapped[str] = mapped_column(String(3))  # in / out
    amount: Mapped[Decimal] = mapped_column(MONEY)  # en córdobas
    recurrence: Mapped[str] = mapped_column(String(10), default="none")  # none / monthly
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ------------------------------------------------------------------ caja de resguardo
class Vault(Base, CompanyScoped, DemoFlag):
    """Bóveda o caja fuerte. Su saldo es el saldo contable de su cuenta de efectivo."""

    __tablename__ = "vaults"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    currency_code: Mapped[str] = mapped_column(String(3), default="NIO")
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    custodian_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    max_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)  # tope asegurado (0 = sin tope)
    location: Mapped[str | None] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    account: Mapped[Account] = relationship()


class VaultMovement(Base, CompanyScoped, DemoFlag):
    """Ingreso o retiro de efectivo de la bóveda contra una caja/banco, o fondo en custodia de un tercero."""

    __tablename__ = "vault_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date)
    direction: Mapped[str] = mapped_column(String(3))  # in / out
    amount: Mapped[Decimal] = mapped_column(MONEY)  # moneda de la bóveda
    counterpart: Mapped[str] = mapped_column(String(10), default="bank")  # bank / custody
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    custody_partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id"))  # dueño del fondo en custodia
    description: Mapped[str] = mapped_column(String(300))
    reference: Mapped[str | None] = mapped_column(String(80))  # n.º de bolsa/sello/remesa
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class VaultCount(Base, CompanyScoped, DemoFlag):
    """Arqueo por denominaciones. Al aprobarlo, la diferencia contra libros se contabiliza (faltante/sobrante)."""

    __tablename__ = "vault_counts"
    id: Mapped[int] = mapped_column(primary_key=True)
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date)
    denominations: Mapped[dict] = mapped_column(JSON, default=dict)  # {"1000": 3, "0.25": 10}
    counted: Mapped[Decimal] = mapped_column(MONEY, default=0)
    book_balance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    difference: Mapped[Decimal] = mapped_column(MONEY, default=0)  # contado − libros
    state: Mapped[str] = mapped_column(String(10), default="draft")  # draft / approved
    counted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    witness: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
