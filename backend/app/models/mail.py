"""Bandeja de salida de correo: todo correo del sistema se registra aquí antes de enviarse (trazabilidad y reintentos)."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base
from .base import TimestampMixin

MAIL_STATES = {"pending": "Pendiente", "sent": "Enviado", "failed": "Falló", "cancelled": "Anulado"}


class EmailOutbox(Base, TimestampMixin):
    __tablename__ = "email_outbox"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    to_email: Mapped[str] = mapped_column(String(200))
    to_name: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    ics: Mapped[str | None] = mapped_column(Text)  # invitación de calendario adjunta (text/calendar)
    category: Mapped[str] = mapped_column(String(30), default="general")  # reminder/invitation/test/2fa…
    ref: Mapped[str | None] = mapped_column(String(60))  # p. ej. calendar_event:12
    state: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(500))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
