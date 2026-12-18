"""Bitácora automática: registra creación, modificación y eliminación de registros de negocio."""
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

current_actor: ContextVar[dict | None] = ContextVar("current_actor", default=None)

_SKIP_MODELS = {"AuditLog", "EmailOutbox", "JournalLine", "InvoiceLine", "BudgetLine", "DepreciationLine", "BankStatementLine", "PaymentAllocation", "Payslip", "Attendance"}
_SKIP_FIELDS = {"updated_at", "created_at", "password_hash", "next_number", "last_login", "failed_logins", "locked_until",
                "totp_secret", "totp_recovery", "totp_last_step", "refresh_token_enc", "access_token_enc"}


def _jsonable(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def log(db: Session, action: str, model: str, record_id=None, summary: str | None = None, changes: dict | None = None,
        company_id: int | None = None):
    from ..models import AuditLog

    actor = current_actor.get() or {}
    db.add(AuditLog(
        company_id=company_id if company_id is not None else actor.get("company_id"),
        user_id=actor.get("user_id"), user_email=actor.get("email"), ip=actor.get("ip"),
        action=action, model=model, record_id=str(record_id) if record_id is not None else None,
        summary=(summary or "")[:400], changes=changes,
    ))


def install(session_cls):
    @event.listens_for(session_cls, "before_flush")
    def _before_flush(session: Session, flush_context, instances):
        from ..models import AuditLog

        actor = current_actor.get()
        if actor is None:  # procesos internos sin usuario (seed) no se registran
            return
        pending = []
        for obj in list(session.new):
            name = type(obj).__name__
            if name in _SKIP_MODELS or isinstance(obj, AuditLog):
                continue
            pending.append(("create", obj, None))
        for obj in list(session.dirty):
            name = type(obj).__name__
            if name in _SKIP_MODELS or not session.is_modified(obj, include_collections=False):
                continue
            changes = {}
            state = inspect(obj)
            for attr in state.mapper.column_attrs:
                if attr.key in _SKIP_FIELDS:
                    continue
                hist = state.attrs[attr.key].history
                if hist.has_changes():
                    old = hist.deleted[0] if hist.deleted else None
                    new = hist.added[0] if hist.added else None
                    changes[attr.key] = [_jsonable(old), _jsonable(new)]
            if changes:
                pending.append(("update", obj, changes))
        for obj in list(session.deleted):
            if type(obj).__name__ in _SKIP_MODELS:
                continue
            pending.append(("delete", obj, None))
        session.info.setdefault("audit_pending", []).extend(pending)

    @event.listens_for(session_cls, "after_flush_postexec")
    def _after_flush(session: Session, flush_context):
        pending = session.info.pop("audit_pending", [])
        if not pending:
            return
        from ..models import AuditLog

        actor = current_actor.get() or {}
        for action, obj, changes in pending:
            label = getattr(obj, "number", None) or getattr(obj, "code", None) or getattr(obj, "name", None) or getattr(obj, "email", None)
            session.add(AuditLog(
                company_id=getattr(obj, "company_id", None) or actor.get("company_id"),
                user_id=actor.get("user_id"), user_email=actor.get("email"), ip=actor.get("ip"),
                action=action, model=type(obj).__name__, record_id=str(getattr(obj, "id", "")),
                summary=f"{action} {type(obj).__name__} {label or ''}"[:400], changes=changes,
            ))
