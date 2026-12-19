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


# ------------------------------------------------------------------ orden personal del portal (v0.7)
LAYOUT_KEY = "portal_layout"


def _pref(ctx: Ctx):
    from sqlalchemy import select

    from ..models import UserPreference
    return ctx.db.scalar(select(UserPreference).where(UserPreference.user_id == ctx.user.id, UserPreference.company_id == ctx.company_id,
                                                      UserPreference.key == LAYOUT_KEY))


@router.get("/portal/layout")
def get_layout(ctx: Ctx = Depends(company_ctx)):
    """Orden de los iconos del portal elegido por el usuario en esta empresa (vacío = orden predeterminado)."""
    p = _pref(ctx)
    return {"order": (p.value or {}).get("order", []) if p else []}


class LayoutIn(BaseModel):
    order: list[str]


@router.put("/portal/layout")
def put_layout(data: LayoutIn, ctx: Ctx = Depends(company_ctx)):
    from ..core.apps import APP_BY_CODE
    from ..models import UserPreference

    order = []
    for c in data.order:  # solo códigos de aplicaciones reales y sin repetir; mover un icono no cambia permisos ni rutas
        if c in APP_BY_CODE and c not in order:
            order.append(c)
    p = _pref(ctx)
    if not p:
        p = UserPreference(user_id=ctx.user.id, company_id=ctx.company_id, key=LAYOUT_KEY)
        ctx.db.add(p)
    p.value = {"order": order}
    ctx.db.commit()
    return {"order": order}


@router.delete("/portal/layout")
def reset_layout(ctx: Ctx = Depends(company_ctx)):
    p = _pref(ctx)
    if p:
        ctx.db.delete(p)
        ctx.db.commit()
    return {"order": []}
