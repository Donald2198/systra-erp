from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column

MONEY = Numeric(18, 2)
RATE = Numeric(18, 6)


def utcnow():
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CompanyScoped(TimestampMixin):
    """Toda tabla de negocio pertenece a una empresa: base del aislamiento multiempresa."""

    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)


class DemoFlag:
    """Marca los registros de demostración para poder eliminarlos sin tocar la configuración."""

    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


__all__ = ["MONEY", "RATE", "utcnow", "TimestampMixin", "CompanyScoped", "DemoFlag", "Integer"]
