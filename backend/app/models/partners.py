from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base
from .base import MONEY, CompanyScoped, DemoFlag


class Partner(Base, CompanyScoped, DemoFlag):
    """Tercero: cliente, proveedor, empleado (o varios a la vez)."""

    __tablename__ = "partners"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200), index=True)  # razón social / nombre legal
    trade_name: Mapped[str | None] = mapped_column(String(200))  # nombre comercial
    image: Mapped[str | None] = mapped_column(Text)  # fotografía o logotipo (data URL, máx. ~300 KB)
    ruc: Mapped[str | None] = mapped_column(String(30), index=True)
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=False)
    is_employee: Mapped[bool] = mapped_column(Boolean, default=False)
    person_type: Mapped[str] = mapped_column(String(10), default="juridica")  # natural/juridica
    email: Mapped[str | None] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str] = mapped_column(String(2), default="NI")
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=0)
    credit_limit: Mapped[Decimal] = mapped_column(MONEY, default=0)
    receivable_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    payable_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    # Retenciones: grandes contribuyentes/agentes retenedores retienen IR 2%; exento IVA, etc.
    is_withholding_agent: Mapped[bool] = mapped_column(Boolean, default=False)
    vat_exempt: Mapped[bool] = mapped_column(Boolean, default=False)
    # Datos de empleado (para futura nómina)
    job_title: Mapped[str | None] = mapped_column(String(120))
    monthly_salary: Mapped[Decimal] = mapped_column(MONEY, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
