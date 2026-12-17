"""Portal: aplicaciones de la empresa y actividades pendientes del usuario."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..core.apps import APP_BY_CODE, CATEGORIES
from ..core.deps import Ctx, company_ctx, require
from ..services import activities
from ..services import apps as svc
from ..services.notify import notify, users_with

router = APIRouter(tags=["Aplicaciones"])


@router.get("/apps")
def list_apps(ctx: Ctx = Depends(company_ctx)):
    """Todas las aplicaciones con su estado en la empresa y si el usuario actual tiene acceso."""
    return {"categories": CATEGORIES, "apps": svc.list_apps(ctx.db, ctx.company_id, ctx.permissions)}


def _announce(ctx: Ctx, codes: list[str], verb: str, level="info"):
    names = ", ".join(APP_BY_CODE[c]["name"] for c in codes)
    notify(ctx.db, ctx.company_id, users_with(ctx.db, ctx.company_id, exclude=ctx.user.id),
           f"{ctx.user.full_name} {verb}: {names}", None, "/", level)


@router.post("/apps/{code}/install")
def install(code: str, ctx: Ctx = Depends(require("apps.manage"))):
    changed = svc.install(ctx.db, ctx.company_id, code, ctx.user.id)
    if changed:
        _announce(ctx, changed, "activó aplicaciones", "success")
    ctx.db.commit()
    return {"activated": changed, "apps": svc.list_apps(ctx.db, ctx.company_id, ctx.permissions)}


@router.post("/apps/{code}/deactivate")
def deactivate(code: str, ctx: Ctx = Depends(require("apps.manage"))):
    svc.deactivate(ctx.db, ctx.company_id, code)
    _announce(ctx, [code], "desactivó la aplicación", "warning")
    ctx.db.commit()
    return {"apps": svc.list_apps(ctx.db, ctx.company_id, ctx.permissions)}


class AppConfig(BaseModel):
    label: str | None = None
    sequence: int | None = None


@router.put("/apps/{code}")
def configure(code: str, data: AppConfig, ctx: Ctx = Depends(require("apps.manage"))):
    svc.configure(ctx.db, ctx.company_id, code, data.label, data.sequence)
    ctx.db.commit()
    return {"apps": svc.list_apps(ctx.db, ctx.company_id, ctx.permissions)}


@router.get("/activities")
def pending_activities(ctx: Ctx = Depends(company_ctx)):
    return activities.pending(ctx.db, ctx.company_id, ctx.user.id, ctx.permissions)
