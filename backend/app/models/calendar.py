"""App Calendario: reuniones y eventos con participantes, recordatorios y enlaces de Google Meet."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import CompanyScoped, DemoFlag, TimestampMixin

EVENT_KINDS = {"meeting": "Reunión", "call": "Llamada", "deadline": "Vencimiento", "task": "Tarea", "other": "Otro"}
RECURRENCE_FREQ = {"daily": "Diaria", "weekly": "Semanal", "monthly": "Mensual"}
RESPONSES = {"pending": "Sin responder", "accepted": "Asistirá", "declined": "No asistirá", "tentative": "Tal vez"}


class CalendarEvent(Base, CompanyScoped, DemoFlag):
    __tablename__ = "calendar_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="meeting")
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    organizer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # public: visible para todos los usuarios de la empresa; private: solo organizador y participantes
    visibility: Mapped[str] = mapped_column(String(10), default="public")
    state: Mapped[str] = mapped_column(String(12), default="confirmed")  # confirmed / cancelled
    # Recordatorio: minutos antes del inicio (None = sin recordatorio). reminder_sent evita duplicarlo.
    reminder_minutes: Mapped[int | None] = mapped_column(Integer, default=15)
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    # Videoconferencia: google (creada por la API de Google Calendar) o manual (enlace pegado por el usuario)
    meet_link: Mapped[str | None] = mapped_column(String(300))
    meet_provider: Mapped[str | None] = mapped_column(String(10))
    google_event_id: Mapped[str | None] = mapped_column(String(200))
    google_html_link: Mapped[str | None] = mapped_column(String(500))
    # Recordatorio también por correo a los participantes con correo (además de la notificación interna)
    reminder_email: Mapped[bool | None] = mapped_column(Boolean, default=True)
    # Reuniones recurrentes: cada ocurrencia es un evento; series_id = id de la primera ocurrencia (la "maestra"),
    # que guarda la regla en recurrence: {"freq": daily|weekly|monthly, "interval": n, "until": "AAAA-MM-DD", "count": n,
    # "weekdays": [0..6]}
    series_id: Mapped[int | None] = mapped_column(ForeignKey("calendar_events.id", ondelete="SET NULL"), index=True)
    recurrence: Mapped[dict | None] = mapped_column(JSON)
    attendees: Mapped[list["CalendarAttendee"]] = relationship(back_populates="event", cascade="all, delete-orphan",
                                                               order_by="CalendarAttendee.id")


class CalendarAttendee(Base, TimestampMixin):
    """Participante: un usuario del sistema, un contacto (cliente/proveedor) o un correo externo."""

    __tablename__ = "calendar_attendees"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("calendar_events.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    response: Mapped[str] = mapped_column(String(12), default="pending")
    event: Mapped[CalendarEvent] = relationship(back_populates="attendees")


class GoogleAccount(Base, TimestampMixin):
    """Cuenta de Google conectada por un usuario (OAuth) para crear eventos con Google Meet en su calendario."""

    __tablename__ = "google_accounts"
    __table_args__ = (UniqueConstraint("user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    email: Mapped[str | None] = mapped_column(String(200))
    refresh_token_enc: Mapped[str] = mapped_column(Text)
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scopes: Mapped[list] = mapped_column(JSON, default=list)
