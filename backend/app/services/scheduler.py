"""Tarea periódica del servidor: recordatorios del Calendario y envío de la bandeja de salida de correo.

Corre dentro del proceso web (un solo worker). En planes que «duermen» el servidor por inactividad (Render gratuito)
la tarea se detiene mientras duerme; al despertar se ponen al día los recordatorios de los últimos 30 minutos.
"""
import asyncio
import logging

from sqlalchemy import select

from ..core.config import get_settings
from ..core.db import SessionLocal

log = logging.getLogger("systra")


def tick() -> dict:
    from ..models import Company
    from . import apps as app_svc
    from . import mailer
    from .calendar import dispatch_reminders

    out = {"reminders": 0}
    with SessionLocal() as db:
        for c in db.scalars(select(Company).where(Company.active.is_(True))):
            try:
                if app_svc.is_active(db, c.id, "calendario"):
                    with db.begin_nested():
                        out["reminders"] += dispatch_reminders(db, c.id)
            except Exception:
                log.exception("Recordatorios de %s", c.name)
        db.commit()
        out.update(mailer.flush(db, limit=100))
        db.commit()
    return out


async def run_forever():
    seconds = max(15, get_settings().scheduler_seconds)
    while True:
        await asyncio.sleep(seconds)
        try:
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("Fallo en la tarea periódica")
