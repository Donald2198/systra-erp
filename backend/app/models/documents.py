"""Gestor documental: carpetas, documentos con versiones y firmas electrónicas internas."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import CompanyScoped, DemoFlag


class DocFolder(Base, CompanyScoped, DemoFlag):
    __tablename__ = "doc_folders"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("doc_folders.id", ondelete="CASCADE"))
    description: Mapped[str | None] = mapped_column(String(300))


class Document(Base, CompanyScoped, DemoFlag):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("doc_folders.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    # draft (en edición) / to_sign (en firma) / signed (firmado por todos) / rejected / archived
    state: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    current_version: Mapped[int] = mapped_column(Integer, default=0)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # vínculo opcional con un registro contable (Invoice, JournalEntry, Partner…)
    res_model: Mapped[str | None] = mapped_column(String(60))
    res_id: Mapped[int | None] = mapped_column(Integer)
    versions: Mapped[list["DocumentVersion"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                              order_by="DocumentVersion.version")
    signatures: Mapped[list["DocumentSignature"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                                  order_by="DocumentSignature.id")


class DocumentVersion(Base, CompanyScoped):
    __tablename__ = "document_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    note: Mapped[str | None] = mapped_column(String(300))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    document: Mapped[Document] = relationship(back_populates="versions")


class DocumentSignature(Base, CompanyScoped):
    """Firma electrónica interna: deja constancia de quién aprobó qué versión exacta (huella SHA-256), cuándo y desde dónde.
    No es una firma electrónica certificada (Ley 729); sirve como aprobación interna con trazabilidad."""

    __tablename__ = "document_signatures"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(10), default="pending")  # pending / signed / rejected
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sha256: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(60))
    comment: Mapped[str | None] = mapped_column(String(300))
    document: Mapped[Document] = relationship(back_populates="signatures")
