"""API del Punto de venta: sesiones de caja, tickets y arqueo."""
from datetime import date
from datetime import date as Date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import NotFound
from ..models import BankAccount, PosOrder, PosSession, User
from ..services import sales as svc
from .common import to_dict

router = APIRouter(tags=["Punto de venta"])


def session_dict(ctx, s: PosSession, full=False):
    cash = ctx.db.get(BankAccount, s.cash_account_id)
    u = ctx.db.get(User, s.opened_by) if s.opened_by else None
    d = to_dict(s, cash_name=cash.name if cash else None, opened_by_name=u.full_name if u else None)
    if full:
        d["orders"] = [to_dict(o, partner_name=o.partner.name) for o in ctx.db.scalars(
            select(PosOrder).where(PosOrder.session_id == s.id).order_by(PosOrder.id.desc()))]
    return d


def _get(ctx, sid) -> PosSession:
    s = ctx.db.get(PosSession, sid)
    if not s or s.company_id != ctx.company_id:
        raise NotFound("Sesión de caja")
    return s


@router.get("/pos/sessions")
def sessions(state: str | None = None, ctx: Ctx = Depends(require("pos.use"))):
    s = select(PosSession).where(PosSession.company_id == ctx.company_id)
    if state:
        s = s.where(PosSession.state == state)
    if ctx.branch_id:
        s = s.where(PosSession.branch_id == ctx.branch_id)
    return [session_dict(ctx, x) for x in ctx.db.scalars(s.order_by(PosSession.id.desc()).limit(200))]


@router.get("/pos/sessions/{sid}")
def get_session(sid: int, ctx: Ctx = Depends(require("pos.use"))):
    return session_dict(ctx, _get(ctx, sid), True)


class OpenIn(BaseModel):
    cash_account_id: int
    card_account_id: int | None = None
    warehouse_id: int | None = None
    opening_cash: Decimal = Field(Decimal(0), ge=0)


@router.post("/pos/sessions")
def open_session(data: OpenIn, ctx: Ctx = Depends(require("pos.use"))):
    s = svc.open_session(ctx.db, ctx.company, {**data.model_dump(), "branch_id": ctx.branch_id}, ctx.user.id)
    ctx.db.commit()
    return session_dict(ctx, s)


class PosLine(BaseModel):
    product_id: int
    quantity: Decimal = Field(Decimal(1), gt=0)
    unit_price: Decimal | None = Field(None, ge=0)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)


class SaleIn(BaseModel):
    partner_id: int | None = None
    payment_method: str = "cash"
    amount_paid: Decimal | None = None
    lines: list[PosLine]


@router.post("/pos/sessions/{sid}/orders")
def sale(sid: int, data: SaleIn, ctx: Ctx = Depends(require("pos.use"))):
    o = svc.pos_sale(ctx.db, ctx.company, _get(ctx, sid), {**data.model_dump(), "lines": [l.model_dump() for l in data.lines]}, ctx.user.id)
    ctx.db.commit()
    return to_dict(o, partner_name=o.partner.name)


class CloseIn(BaseModel):
    counted_cash: Decimal = Field(ge=0)
    notes: str | None = None


@router.post("/pos/sessions/{sid}/close")
def close(sid: int, data: CloseIn, ctx: Ctx = Depends(require("pos.use"))):
    s = svc.close_session(ctx.db, ctx.company, _get(ctx, sid), data.counted_cash, data.notes, ctx.user.id)
    ctx.db.commit()
    return session_dict(ctx, s, True)


@router.get("/pos/orders/{oid}")
def get_order(oid: int, ctx: Ctx = Depends(require("pos.use"))):
    o = ctx.db.get(PosOrder, oid)
    if not o or o.company_id != ctx.company_id:
        raise NotFound("Ticket")
    s = ctx.db.get(PosSession, o.session_id)
    return to_dict(o, partner_name=o.partner.name, session_number=s.number, company=ctx.company.name, company_ruc=ctx.company.ruc,
                   company_address=ctx.company.address)


@router.get("/pos/summary")
def summary(ctx: Ctx = Depends(require("pos.use"))):
    from sqlalchemy import func
    today = date.today()
    tot = ctx.db.execute(select(func.count(), func.coalesce(func.sum(PosOrder.amount_total), 0)).where(
        PosOrder.company_id == ctx.company_id, PosOrder.date == today, PosOrder.state == "paid")).one()
    return {"tickets_today": tot[0], "sales_today": round(float(tot[1]), 2)}
