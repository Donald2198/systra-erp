"""API de Control de compras: aprobaciones, límites por comprador y comparación de cotizaciones."""
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

from ..core.deps import Ctx, require
from ..models import PurchaseOrder, User, UserCompany
from ..services import purchases as svc
from .purchases import _get, order_dict

router = APIRouter(tags=["Control de compras"])


@router.get("/purchase-control/settings")
def get_settings(ctx: Ctx = Depends(require("purchases.read"))):
    s = svc.control_settings(ctx.db, ctx.company_id)
    users = [{"id": u.id, "full_name": u.full_name, "email": u.email} for u in ctx.db.scalars(
        select(User).join(UserCompany, UserCompany.user_id == User.id).where(UserCompany.company_id == ctx.company_id, User.active.is_(True))
        .order_by(User.full_name))]
    return {**s, "users": users}


class SettingsIn(BaseModel):
    approval_limit: Decimal | None = None
    min_quotes_over: Decimal | None = None
    buyer_limits: dict[str, Decimal | None] | None = None


@router.put("/purchase-control/settings")
def put_settings(data: SettingsIn, ctx: Ctx = Depends(require("apps.manage"))):
    s = svc.save_control_settings(ctx.db, ctx.company_id, data.model_dump(exclude_none=True))
    ctx.db.commit()
    return s


@router.get("/purchase-control/pending")
def pending(ctx: Ctx = Depends(require("purchases.read"))):
    return [order_dict(ctx, po) for po in ctx.db.scalars(select(PurchaseOrder).where(
        PurchaseOrder.company_id == ctx.company_id, PurchaseOrder.state == "to_approve").order_by(PurchaseOrder.date))]


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = None


@router.post("/purchase-control/{oid}/decide")
def decide(oid: int, data: DecisionIn, ctx: Ctx = Depends(require("purchases.approve"))):
    po = svc.approve(ctx.db, ctx.company, _get(ctx, oid), ctx.user.id, data.approve, data.note, ctx.user)
    ctx.db.commit()
    return order_dict(ctx, po)


@router.get("/purchase-control/tenders")
def tenders(ctx: Ctx = Depends(require("purchases.read"))):
    rows = ctx.db.execute(select(PurchaseOrder.tender_ref, func.count(), func.min(PurchaseOrder.date))
                          .where(PurchaseOrder.company_id == ctx.company_id, PurchaseOrder.tender_ref.is_not(None))
                          .group_by(PurchaseOrder.tender_ref).order_by(func.min(PurchaseOrder.date).desc())).all()
    return [{"tender_ref": r[0], "quotes": r[1], "date": r[2]} for r in rows]


@router.get("/purchase-control/compare/{ref}")
def compare(ref: str, ctx: Ctx = Depends(require("purchases.read"))):
    return svc.compare(ctx.db, ctx.company_id, ref)
