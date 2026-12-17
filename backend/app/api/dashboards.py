"""Tableros personalizables (app Tableros e indicadores)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, Forbidden, NotFound
from ..core.widgets import TEMPLATES, WIDGET_BY_KEY, WIDGETS
from ..models import Dashboard, User
from ..services import reports

router = APIRouter(prefix="/dashboards", tags=["Tableros"])
MAX_WIDGETS = 30


def _allowed(ctx: Ctx, key: str) -> bool:
    w = WIDGET_BY_KEY.get(key)
    return bool(w) and w["perm"] in ctx.permissions


@router.get("/widgets")
def catalog(ctx: Ctx = Depends(require("dashboard.read"))):
    return {"widgets": [{**w, "allowed": _allowed(ctx, w["key"])} for w in WIDGETS],
            "templates": [{**t, "widgets": [{"key": k, "size": s} for k, s in t["widgets"]]} for t in TEMPLATES]}


class WidgetIn(BaseModel):
    id: str | None = None
    key: str
    size: int = Field(1, ge=1, le=4)


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(None, max_length=300)
    shared: bool = False
    widgets: list[WidgetIn] = []


def _clean_widgets(ctx: Ctx, widgets: list[WidgetIn]) -> list[dict]:
    if len(widgets) > MAX_WIDGETS:
        raise BusinessError(f"Un tablero admite máximo {MAX_WIDGETS} widgets")
    out = []
    for w in widgets:
        meta = WIDGET_BY_KEY.get(w.key)
        if not meta:
            raise BusinessError(f"Widget desconocido: {w.key}")
        size = w.size if w.size in meta["sizes"] else min(meta["sizes"], key=lambda s: abs(s - w.size))
        out.append({"id": w.id or uuid.uuid4().hex[:10], "key": w.key, "size": size})
    return out


def _dict(ctx: Ctx, d: Dashboard, names: dict | None = None) -> dict:
    owner = (names or {}).get(d.owner_id) or (ctx.db.get(User, d.owner_id).full_name if ctx.db.get(User, d.owner_id) else "")
    return {"id": d.id, "name": d.name, "description": d.description, "shared": d.shared, "widgets": d.widgets or [],
            "owner_id": d.owner_id, "owner_name": owner, "is_demo": d.is_demo, "updated_at": d.updated_at,
            "can_edit": d.owner_id == ctx.user.id or ctx.user.is_superadmin}


def _get(ctx: Ctx, did: int, edit=False) -> Dashboard:
    d = ctx.db.get(Dashboard, did)
    if not d or d.company_id != ctx.company_id or (not d.shared and d.owner_id != ctx.user.id and not ctx.user.is_superadmin):
        raise NotFound("Tablero no encontrado")
    if edit and d.owner_id != ctx.user.id and not ctx.user.is_superadmin:
        raise Forbidden("Solo el propietario puede modificar este tablero. Puede duplicarlo para tener su propia copia.")
    return d


@router.get("")
def list_dashboards(ctx: Ctx = Depends(require("dashboard.read"))):
    rows = ctx.db.scalars(select(Dashboard).where(Dashboard.company_id == ctx.company_id,
                                                  or_(Dashboard.owner_id == ctx.user.id, Dashboard.shared.is_(True)))
                          .order_by(Dashboard.name))
    rows = list(rows)
    names = {u.id: u.full_name for u in ctx.db.scalars(select(User).where(User.id.in_({r.owner_id for r in rows} or {0})))}
    return [_dict(ctx, d, names) for d in rows]


@router.get("/data")
def data(as_of: date | None = None, ctx: Ctx = Depends(require("dashboard.read"))):
    """Valores de todos los widgets que el usuario puede ver, a la fecha indicada."""
    as_of = as_of or date.today()
    d = reports.dashboard(ctx.db, ctx.company_id, as_of)
    ap = reports.aging(ctx.db, ctx.company_id, "payable", as_of)
    src = {**d["kpis"], "monthly_pnl": d["monthly"], "monthly_result": d["monthly"], "expense_mix": d["expense_mix"],
           "banks": d["banks"], "aging": {"receivable": d["aging_receivable"], "payable": d["aging_payable"]},
           "top_customers": d["top_customers"],
           "top_suppliers": [{"partner": r["partner"], "total": r["total"]} for r in sorted(ap["rows"], key=lambda r: -r["total"])[:5]]}
    return {"as_of": as_of, "values": {k: v for k, v in src.items() if k in WIDGET_BY_KEY and _allowed(ctx, k)}}


@router.get("/{did}")
def get_dashboard(did: int, ctx: Ctx = Depends(require("dashboard.read"))):
    return _dict(ctx, _get(ctx, did))


@router.post("")
def create(data: DashboardIn, ctx: Ctx = Depends(require("dashboard.read"))):
    d = Dashboard(company_id=ctx.company_id, owner_id=ctx.user.id, name=data.name.strip(), description=data.description,
                  shared=data.shared, widgets=_clean_widgets(ctx, data.widgets))
    ctx.db.add(d)
    ctx.db.commit()
    return _dict(ctx, d)


@router.put("/{did}")
def update(did: int, data: DashboardIn, ctx: Ctx = Depends(require("dashboard.read"))):
    d = _get(ctx, did, edit=True)
    d.name, d.description, d.shared = data.name.strip(), data.description, data.shared
    d.widgets = _clean_widgets(ctx, data.widgets)
    ctx.db.commit()
    return _dict(ctx, d)


@router.post("/{did}/duplicate")
def duplicate(did: int, ctx: Ctx = Depends(require("dashboard.read"))):
    src = _get(ctx, did)
    d = Dashboard(company_id=ctx.company_id, owner_id=ctx.user.id, name=f"{src.name} (copia)"[:80], description=src.description,
                  shared=False, widgets=[{**w, "id": uuid.uuid4().hex[:10]} for w in (src.widgets or [])])
    ctx.db.add(d)
    ctx.db.commit()
    return _dict(ctx, d)


@router.delete("/{did}")
def delete(did: int, ctx: Ctx = Depends(require("dashboard.read"))):
    d = _get(ctx, did, edit=True)
    ctx.db.delete(d)
    ctx.db.commit()
    return {"ok": True}
