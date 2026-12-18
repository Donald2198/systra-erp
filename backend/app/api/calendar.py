"""API de la app Calendario: reuniones, participantes, recordatorios y Google Meet."""
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.deps import Ctx, require_app
from ..core.errors import BusinessError
from ..models import Partner, User, UserCompany
from ..models.calendar import EVENT_KINDS, RECURRENCE_FREQ, RESPONSES
from ..services import calendar as svc
from ..services import google_calendar as gcal
from ..services import mailer

router = APIRouter(prefix="/calendar", tags=["Calendario"])
# Retorno de Google OAuth: llega desde el navegador sin encabezados de sesión (se valida con el parámetro state firmado)
public_router = APIRouter(prefix="/calendar", tags=["Calendario"])
app_ctx = require_app("calendario")


class AttendeeIn(BaseModel):
    user_id: int | None = None
    partner_id: int | None = None
    email: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    location: str | None = Field(default=None, max_length=300)
    kind: str = "meeting"
    start_at: datetime
    end_at: datetime
    all_day: bool = False
    visibility: str = "public"
    reminder_minutes: int | None = 15
    meet_link: str | None = Field(default=None, max_length=300)
    create_meet: bool = False
    sync_google: bool = False
    attendees: list[AttendeeIn] = []
    reminder_email: bool = True
    send_invitations: bool = True
    # Solo al crear: regla de repetición {"freq": "daily|weekly|monthly", "interval": 1, "until": "AAAA-MM-DD", "count": n, "weekdays": [0..6]}
    recurrence: dict | None = None
    # Al editar una ocurrencia de una serie: "this" (solo esta) o "following" (esta y las siguientes)
    scope: str = "this"


def _out(ctx: Ctx, ev, warning=None):
    d = svc.serialize(ctx.db, ev, ctx.user, ctx.permissions)
    if warning:
        d["warning"] = warning
    return d


@router.get("/meta")
def meta(ctx: Ctx = Depends(app_ctx)):
    acct = gcal.account(ctx.db, ctx.user.id)
    return {"kinds": EVENT_KINDS, "responses": RESPONSES, "timezone": "America/Managua", "recurrence_freq": RECURRENCE_FREQ,
            "mail": mailer.status(),
            "google": {"configured": gcal.configured(), "connected": bool(acct), "email": acct.email if acct else None}}


@router.get("/events")
def events(start: datetime, end: datetime, user_id: int | None = None, mine: bool = False, ctx: Ctx = Depends(app_ctx)):
    if end <= start or end - start > timedelta(days=62):
        raise BusinessError("Rango de fechas inválido (máximo 62 días)")
    svc.dispatch_reminders(ctx.db, ctx.company_id)
    ctx.db.commit()
    rows = svc.list_events(ctx.db, ctx.company_id, ctx.user, start, end, only_user=ctx.user.id if mine else user_id)
    names = svc.user_names(ctx.db, [e.organizer_id for e in rows])
    return [svc.serialize(ctx.db, e, ctx.user, ctx.permissions, names) for e in rows]


@router.get("/upcoming")
def upcoming(hours: int = 48, ctx: Ctx = Depends(app_ctx)):
    """Próximos eventos del usuario (organizador o participante) y despacho de recordatorios vencidos."""
    svc.dispatch_reminders(ctx.db, ctx.company_id)
    ctx.db.commit()
    t = svc.now()
    rows = svc.list_events(ctx.db, ctx.company_id, ctx.user, t - timedelta(hours=1), t + timedelta(hours=min(hours, 24 * 14)),
                           only_user=ctx.user.id, include_cancelled=False)
    names = svc.user_names(ctx.db, [e.organizer_id for e in rows])
    return [svc.serialize(ctx.db, e, ctx.user, ctx.permissions, names) for e in rows if svc.utc(e.end_at) > t]


@router.get("/people")
def people(ctx: Ctx = Depends(app_ctx)):
    """Posibles participantes: usuarios de la empresa y contactos con correo."""
    users = []
    for uc in ctx.db.scalars(select(UserCompany).where(UserCompany.company_id == ctx.company_id)):
        u = ctx.db.get(User, uc.user_id)
        if u and u.active:
            users.append({"id": u.id, "name": u.full_name, "email": u.email, "role": uc.role.name})
    partners = [{"id": p.id, "name": p.name, "email": p.email,
                 "kind": "Cliente" if p.is_customer else "Proveedor" if p.is_supplier else "Empleado" if p.is_employee else "Contacto"}
                for p in ctx.db.scalars(select(Partner).where(Partner.company_id == ctx.company_id, Partner.active.is_(True))
                                        .order_by(Partner.name).limit(500))]
    return {"users": sorted(users, key=lambda x: x["name"]), "partners": partners}


@router.get("/events/{event_id}")
def get_event(event_id: int, ctx: Ctx = Depends(app_ctx)):
    return _out(ctx, svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id))


@router.post("/events")
def create(data: EventIn, ctx: Ctx = Depends(app_ctx)):
    ev, warning = svc.save_event(ctx.db, ctx.company_id, ctx.user, ctx.permissions, data.model_dump())
    ctx.db.commit()
    return _out(ctx, ev, warning)


@router.put("/events/{event_id}")
def update(event_id: int, data: EventIn, ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    ev, warning = svc.save_event(ctx.db, ctx.company_id, ctx.user, ctx.permissions, data.model_dump(), ev)
    ctx.db.commit()
    return _out(ctx, ev, warning)


class RespondIn(BaseModel):
    response: str


@router.post("/events/{event_id}/respond")
def respond(event_id: int, data: RespondIn, ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    svc.respond(ctx.db, ev, ctx.user, data.response)
    ctx.db.commit()
    return _out(ctx, ev)


@router.post("/events/{event_id}/meet")
def create_meet(event_id: int, ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    svc.create_meet(ctx.db, ev, ctx.user, ctx.permissions)
    ctx.db.commit()
    return _out(ctx, ev)


@router.post("/events/{event_id}/cancel")
def cancel(event_id: int, scope: str = "this", ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    warning = svc.cancel_event(ctx.db, ev, ctx.user, ctx.permissions, scope)
    ctx.db.commit()
    return _out(ctx, ev, warning)


@router.delete("/events/{event_id}")
def remove(event_id: int, scope: str = "this", ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    svc.delete_event(ctx.db, ev, ctx.user, ctx.permissions, scope)
    ctx.db.commit()
    return {"ok": True}


@router.get("/events/{event_id}/ics")
def ics(event_id: int, ctx: Ctx = Depends(app_ctx)):
    ev = svc.get_event(ctx.db, ctx.company_id, ctx.user, event_id)
    return Response(svc.to_ics(ev, ctx.company), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(ev.title[:60])}.ics"})


# ------------------------------------------------------------------ cuenta de Google
@router.get("/google/connect")
def google_connect(request: Request, ctx: Ctx = Depends(app_ctx)):
    url = gcal.auth_url(gcal.make_state(ctx.user.id, ctx.company_id), gcal.redirect_uri(str(request.base_url)))
    return {"url": url}


@router.post("/google/disconnect")
def google_disconnect(ctx: Ctx = Depends(app_ctx)):
    acct = gcal.account(ctx.db, ctx.user.id)
    if acct:
        gcal.disconnect(ctx.db, acct)
        ctx.db.commit()
    return {"ok": True}


@public_router.get("/google/callback", include_in_schema=False)
def google_callback(request: Request, state: str = "", code: str | None = None, error: str | None = None,
                    db: Session = Depends(get_db)):
    def back(status: str, msg: str = ""):
        return RedirectResponse(f"/calendario?google={status}" + (f"&msg={quote(msg)}" if msg else ""), status_code=303)

    if error or not code:
        return back("error", "Se canceló la autorización en Google" if error == "access_denied" else (error or "Sin código"))
    try:
        user_id, _cid = gcal.read_state(state)
        user = db.get(User, user_id)
        if not user or not user.active:
            raise BusinessError("Usuario inválido")
        gcal.connect(db, user_id, code, gcal.redirect_uri(str(request.base_url)))
        db.commit()
    except BusinessError as e:
        db.rollback()
        return back("error", e.message)
    return back("ok")


# ------------------------------------------------------------------ correo saliente
@router.get("/mail/outbox")
def outbox(state: str | None = None, ctx: Ctx = Depends(app_ctx)):
    """Bandeja de salida de la empresa (invitaciones, recordatorios y cancelaciones por correo)."""
    from ..models.mail import MAIL_STATES, EmailOutbox

    q = select(EmailOutbox).where(EmailOutbox.company_id == ctx.company_id)
    if state:
        q = q.where(EmailOutbox.state == state)
    rows = ctx.db.scalars(q.order_by(EmailOutbox.id.desc()).limit(200))
    return {"status": mailer.status(), "items": [
        {"id": m.id, "to": m.to_email, "to_name": m.to_name, "subject": m.subject, "category": m.category, "state": m.state,
         "state_label": MAIL_STATES.get(m.state, m.state), "attempts": m.attempts, "error": m.error, "created_at": m.created_at,
         "sent_at": m.sent_at} for m in rows]}


class TestMailIn(BaseModel):
    to: str = Field(min_length=3, max_length=200)


@router.post("/mail/test")
def mail_test(data: TestMailIn, ctx: Ctx = Depends(app_ctx)):
    if not (ctx.user.is_superadmin or "settings.manage" in ctx.permissions):
        raise BusinessError("Solo un administrador puede enviar correos de prueba", "forbidden", 403)
    m = mailer.queue(ctx.db, to=data.to, subject="Prueba de correo — SyStra ERP", category="test", company_id=ctx.company_id,
                     body=f"Este es un correo de prueba enviado por {ctx.user.full_name} desde SyStra ERP.")
    if not m:
        raise BusinessError("Indique un correo válido")
    res = mailer.flush(ctx.db, company_id=ctx.company_id)
    ctx.db.commit()
    return {"queued": m.id, "state": m.state, "error": m.error, "configured": mailer.configured(), **res}


@router.post("/mail/send-now")
def mail_send_now(ctx: Ctx = Depends(app_ctx)):
    res = mailer.flush(ctx.db, company_id=ctx.company_id)
    ctx.db.commit()
    return {"configured": mailer.configured(), **res}
