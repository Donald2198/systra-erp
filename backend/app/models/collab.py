"""Aplicaciones instaladas por empresa, mensajería interna y notificaciones de usuario."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base
from .base import CompanyScoped, DemoFlag


class CompanyApp(Base, CompanyScoped):
    """Estado de una aplicación en una empresa. Sin fila = no instalada."""

    __tablename__ = "company_apps"
    __table_args__ = (UniqueConstraint("company_id", "app_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    app_code: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(12), default="active")  # active / inactive
    # Personalización por empresa: label (nombre visible), sequence (orden en el portal)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    installed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Message(Base, CompanyScoped, DemoFlag):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base, CompanyScoped, DemoFlag):
    """Aviso dirigido a un usuario por un evento del sistema (cierre, contabilización, cambios de módulos…)."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(10), default="info")  # info / success / warning
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)


class Dashboard(Base, CompanyScoped, DemoFlag):
    """Tablero personalizado: lista ordenada de widgets [{id, key, size}]. Privado del dueño o compartido con la empresa."""

    __tablename__ = "dashboards"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    widgets: Mapped[list] = mapped_column(JSON, default=list)


class UserPreference(Base, CompanyScoped):
    """Preferencias personales de un usuario dentro de una empresa (p. ej. orden de las aplicaciones del portal)."""

    __tablename__ = "user_preferences"
    __table_args__ = (UniqueConstraint("user_id", "company_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    value: Mapped[dict | list | None] = mapped_column(JSON)
