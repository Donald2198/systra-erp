"""Correo saliente por SMTP con bandeja de salida.

Los correos se encolan en email_outbox dentro de la misma transacción del evento que los origina y los envía
flush() (tarea periódica del servidor o botón «Enviar ahora»). Sin servidor SMTP configurado (SYSTRA_SMTP_HOST)
quedan pendientes: nada se pierde y se envían cuando se configure.
"""
import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models.mail import EmailOutbox

log = logging.getLogger("systra")
MAX_ATTEMPTS = 5


def configured() -> bool:
    return bool(get_settings().smtp_host)


def status() -> dict:
    s = get_settings()
    return {"configured": configured(), "host": s.smtp_host or None, "from": sender() if configured() else None,
            "public_url": s.public_url or None}


def sender() -> str:
    s = get_settings()
    return s.smtp_from or s.smtp_user or "no-reply@systra.local"


def link(path: str) -> str:
    base = (get_settings().public_url or "").rstrip("/")
    return f"{base}{path}" if base else path


def queue(db: Session, *, to: str, subject: str, body: str, company_id: int | None = None, to_name: str | None = None,
          ics: str | None = None, category="general", ref: str | None = None) -> EmailOutbox | None:
    to = (to or "").strip()
    if not to or "@" not in to or to.endswith(".local"):
        return None  # sin correo real (usuarios de demostración @*.local): no se encola
    m = EmailOutbox(company_id=company_id, to_email=to[:200], to_name=(to_name or "")[:200] or None, subject=subject[:300],
                    body=body, ics=ics, category=category, ref=ref)
    db.add(m)
    db.flush()
    return m


def _message(m: EmailOutbox) -> EmailMessage:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = formataddr(("SyStra ERP", sender()))
    msg["To"] = formataddr((m.to_name, m.to_email)) if m.to_name else m.to_email
    msg["Subject"] = m.subject
    msg.set_content(m.body + "\n\n—\nSyStra ERP · SyStra Solutions" + (f"\n{s.public_url}" if s.public_url else ""))
    if m.ics:
        msg.add_attachment(m.ics.encode(), maintype="text", subtype="calendar", filename="invitacion.ics",
                           params={"method": "REQUEST"})
    return msg


def _connect():
    s = get_settings()
    if s.smtp_ssl:
        smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=ssl.create_default_context())
    else:
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
        if s.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
    if s.smtp_user:
        smtp.login(s.smtp_user, s.smtp_password)
    return smtp


def flush(db: Session, limit: int = 50, company_id: int | None = None) -> dict:
    """Envía los correos pendientes. Devuelve {"sent", "failed", "pending"}."""
    q = select(EmailOutbox).where(EmailOutbox.state == "pending")
    if company_id:
        q = q.where(EmailOutbox.company_id == company_id)
    rows = list(db.scalars(q.order_by(EmailOutbox.id).limit(limit)))
    out = {"sent": 0, "failed": 0, "pending": len(rows)}
    if not rows or not configured():
        return out
    try:
        smtp = _connect()
    except Exception as e:  # servidor inaccesible o credenciales inválidas: se reintenta en la próxima pasada
        log.warning("SMTP no disponible: %s", e)
        for m in rows:
            m.attempts = (m.attempts or 0) + 1
            m.error = f"Conexión SMTP: {e}"[:500]
            if m.attempts >= MAX_ATTEMPTS:
                m.state = "failed"
                out["failed"] += 1
        db.flush()
        return out
    try:
        for m in rows:
            m.attempts = (m.attempts or 0) + 1
            try:
                smtp.send_message(_message(m))
                m.state, m.sent_at, m.error = "sent", datetime.now(timezone.utc), None
                out["sent"] += 1
            except Exception as e:
                m.error = str(e)[:500]
                if m.attempts >= MAX_ATTEMPTS:
                    m.state = "failed"
                    out["failed"] += 1
    finally:
        try:
            smtp.quit()
        except Exception:
            pass
    out["pending"] -= out["sent"] + out["failed"]
    db.flush()
    return out


def purge_old(db: Session, days: int = 90):
    """Elimina correos enviados con más de N días (la bitácora de auditoría conserva el resto)."""
    lim = datetime.now(timezone.utc) - timedelta(days=days)
    for m in db.scalars(select(EmailOutbox).where(EmailOutbox.state == "sent", EmailOutbox.sent_at < lim)):
        db.delete(m)
