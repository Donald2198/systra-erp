"""Notificaciones de usuario generadas por eventos del sistema."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Notification, User, UserCompany


def users_with(db: Session, cid: int, perm: str | None = None, exclude: int | None = None) -> list[int]:
    out = []
    for uc in db.scalars(select(UserCompany).where(UserCompany.company_id == cid)):
        u = db.get(User, uc.user_id)
        if not u or not u.active or u.id == exclude:
            continue
        if perm is None or u.is_superadmin or perm in (uc.role.permissions or []):
            out.append(u.id)
    return out


def notify(db: Session, cid: int, user_ids, title: str, body: str | None = None, link: str | None = None, level="info", is_demo=False):
    for uid in set(user_ids):
        db.add(Notification(company_id=cid, user_id=uid, title=title[:200], body=body, link=link, level=level, is_demo=is_demo))
    db.flush()
