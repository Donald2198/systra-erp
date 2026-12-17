"""Mensajería interna (app Conversaciones) y notificaciones del usuario."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update

from ..core.deps import Ctx, company_ctx, require_app
from ..core.errors import BusinessError, NotFound
from ..models import Message, Notification, User, UserCompany

router = APIRouter(tags=["Conversaciones y notificaciones"])


def _msg(m: Message):
    return {"id": m.id, "sender_id": m.sender_id, "recipient_id": m.recipient_id, "body": m.body,
            "created_at": m.created_at, "read_at": m.read_at, "is_demo": m.is_demo}


@router.get("/messages/conversations")
def conversations(ctx: Ctx = Depends(require_app("conversaciones"))):
    """Usuarios de la empresa con el último mensaje intercambiado y los no leídos."""
    db, me, cid = ctx.db, ctx.user.id, ctx.company_id
    out = []
    for uc in db.scalars(select(UserCompany).where(UserCompany.company_id == cid)):
        u = db.get(User, uc.user_id)
        if not u or u.id == me or not u.active:
            continue
        pair = or_(and_(Message.sender_id == me, Message.recipient_id == u.id), and_(Message.sender_id == u.id, Message.recipient_id == me))
        last = db.scalar(select(Message).where(Message.company_id == cid, pair).order_by(Message.id.desc()).limit(1))
        unread = db.scalar(select(func.count()).select_from(Message).where(Message.company_id == cid, Message.sender_id == u.id,
                                                                           Message.recipient_id == me, Message.read_at.is_(None)))
        out.append({"user_id": u.id, "name": u.full_name, "email": u.email, "role": uc.role.name,
                    "last": _msg(last) if last else None, "unread": unread})
    out.sort(key=lambda c: (c["last"] is None, -(c["last"]["id"] if c["last"] else 0), c["name"]))
    return out


@router.get("/messages/with/{user_id}")
def thread(user_id: int, ctx: Ctx = Depends(require_app("conversaciones"))):
    db, me, cid = ctx.db, ctx.user.id, ctx.company_id
    pair = or_(and_(Message.sender_id == me, Message.recipient_id == user_id), and_(Message.sender_id == user_id, Message.recipient_id == me))
    rows = list(db.scalars(select(Message).where(Message.company_id == cid, pair).order_by(Message.id.desc()).limit(200)))
    db.execute(update(Message).where(Message.company_id == cid, Message.sender_id == user_id, Message.recipient_id == me,
                                     Message.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))
    db.commit()
    return [_msg(m) for m in reversed(rows)]


class MessageIn(BaseModel):
    recipient_id: int
    body: str = Field(min_length=1, max_length=4000)


@router.post("/messages")
def send(data: MessageIn, ctx: Ctx = Depends(require_app("conversaciones"))):
    db = ctx.db
    if data.recipient_id == ctx.user.id:
        raise BusinessError("No puede enviarse mensajes a sí mismo")
    if not db.scalar(select(UserCompany.id).where(UserCompany.company_id == ctx.company_id, UserCompany.user_id == data.recipient_id)):
        raise NotFound("El destinatario no pertenece a esta empresa")
    body = data.body.strip()
    if not body:
        raise BusinessError("El mensaje está vacío")
    m = Message(company_id=ctx.company_id, sender_id=ctx.user.id, recipient_id=data.recipient_id, body=body)
    db.add(m)
    db.commit()
    return _msg(m)


@router.get("/messages/unread")
def unread(ctx: Ctx = Depends(require_app("conversaciones"))):
    db = ctx.db
    q = select(Message).where(Message.company_id == ctx.company_id, Message.recipient_id == ctx.user.id, Message.read_at.is_(None))
    rows = list(db.scalars(q.order_by(Message.id.desc()).limit(6)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({m.sender_id for m in rows} or {0})))}
    return {"total": total, "latest": [{**_msg(m), "sender_name": names.get(m.sender_id)} for m in rows]}


# ------------------------------------------------------------------ notificaciones
@router.get("/notifications")
def notifications(ctx: Ctx = Depends(company_ctx)):
    from ..services import apps as app_svc
    from ..services.calendar import dispatch_reminders
    if app_svc.is_active(ctx.db, ctx.company_id, "calendario") and dispatch_reminders(ctx.db, ctx.company_id):
        ctx.db.commit()
    q = select(Notification).where(Notification.company_id == ctx.company_id, Notification.user_id == ctx.user.id)
    rows = ctx.db.scalars(q.order_by(Notification.id.desc()).limit(30))
    unread = ctx.db.scalar(select(func.count()).select_from(q.where(Notification.is_read.is_(False)).subquery()))
    return {"unread": unread, "items": [{"id": n.id, "level": n.level, "title": n.title, "body": n.body, "link": n.link,
                                         "is_read": n.is_read, "created_at": n.created_at} for n in rows]}


@router.post("/notifications/read")
def mark_read(data: dict | None = None, ctx: Ctx = Depends(company_ctx)):
    """Marca como leídas las notificaciones indicadas en `ids`, o todas si no se envían."""
    ids = (data or {}).get("ids")
    q = update(Notification).where(Notification.company_id == ctx.company_id, Notification.user_id == ctx.user.id)
    if ids:
        q = q.where(Notification.id.in_([int(i) for i in ids]))
    ctx.db.execute(q.values(is_read=True))
    ctx.db.commit()
    return {"ok": True}
