"""API de CRM: oportunidades, embudo de ventas y conversión a cotización."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Lead, User
from ..services import sales as svc
from ..services.apps import is_active
from .common import to_dict

router = APIRouter(tags=["CRM"])


class LeadIn(BaseModel):
    name: str
    partner_id: int | None = None
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    stage: str = "new"
    expected_revenue: Decimal = Field(Decimal(0), ge=0)
    probability: int | None = Field(None, ge=0, le=100)
    owner_id: int | None = None
    source: str | None = None
    expected_close: Date | None = None
    next_activity: str | None = None
    next_activity_date: Date | None = None
    lost_reason: str | None = None
    notes: str | None = None


def lead_dict(ctx, l: Lead):
    u = ctx.db.get(User, l.owner_id) if l.owner_id else None
    return to_dict(l, partner_name=l.partner.name if l.partner else None, owner_name=u.full_name if u else None,
                   stage_label=svc.STAGES[l.stage][0],
                   overdue=bool(l.next_activity_date and l.next_activity_date < date.today() and l.stage not in ("won", "lost")))


def _get(ctx, lid) -> Lead:
    l = ctx.db.get(Lead, lid)
    if not l or l.company_id != ctx.company_id:
        raise NotFound("Oportunidad")
    return l


@router.get("/crm/leads")
def list_leads(q: str | None = None, stage: str | None = None, mine: bool = False, ctx: Ctx = Depends(require("crm.read"))):
    s = select(Lead).where(Lead.company_id == ctx.company_id)
    if q:
        s = s.where(or_(Lead.name.ilike(f"%{q}%"), Lead.contact_name.ilike(f"%{q}%"), Lead.email.ilike(f"%{q}%")))
    if stage:
        s = s.where(Lead.stage == stage)
    if mine:
        s = s.where(Lead.owner_id == ctx.user.id)
    return [lead_dict(ctx, l) for l in ctx.db.scalars(s.order_by(Lead.next_activity_date.is_(None), Lead.next_activity_date, Lead.id.desc()))]


@router.get("/crm/pipeline")
def pipeline(ctx: Ctx = Depends(require("crm.read"))):
    return svc.pipeline(ctx.db, ctx.company_id)


@router.get("/crm/stages")
def stages(ctx: Ctx = Depends(require("crm.read"))):
    return [{"code": k, "label": v[0], "probability": v[1]} for k, v in svc.STAGES.items()]


@router.post("/crm/leads")
def create_lead(data: LeadIn, ctx: Ctx = Depends(require("crm.write"))):
    l = svc.save_lead(ctx.db, ctx.company, data.model_dump(exclude_unset=True), user_id=ctx.user.id)
    ctx.db.commit()
    return lead_dict(ctx, l)


@router.put("/crm/leads/{lid}")
def update_lead(lid: int, data: LeadIn, ctx: Ctx = Depends(require("crm.write"))):
    l = svc.save_lead(ctx.db, ctx.company, data.model_dump(exclude_unset=True), _get(ctx, lid), ctx.user.id)
    ctx.db.commit()
    return lead_dict(ctx, l)


@router.post("/crm/leads/{lid}/stage")
def move_stage(lid: int, data: dict, ctx: Ctx = Depends(require("crm.write"))):
    l = _get(ctx, lid)
    svc.save_lead(ctx.db, ctx.company, {"name": l.name, "stage": data.get("stage"), "lost_reason": data.get("lost_reason")}, l)
    ctx.db.commit()
    return lead_dict(ctx, l)


@router.post("/crm/leads/{lid}/quotation")
def to_quotation(lid: int, ctx: Ctx = Depends(require("crm.write"))):
    ctx.require("sales.write")
    if not is_active(ctx.db, ctx.company_id, "ventas"):
        raise BusinessError("Active la aplicación Ventas para generar cotizaciones")
    so = svc.lead_to_quotation(ctx.db, ctx.company, _get(ctx, lid), ctx.user.id)
    ctx.db.commit()
    return {"sale_order_id": so.id, "number": so.number}


@router.delete("/crm/leads/{lid}")
def delete_lead(lid: int, ctx: Ctx = Depends(require("crm.write"))):
    l = _get(ctx, lid)
    if l.sale_order_id:
        raise BusinessError("La oportunidad tiene una cotización: márquela como perdida en lugar de eliminarla")
    ctx.db.delete(l)
    ctx.db.commit()
    return {"ok": True}
