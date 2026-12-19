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
        d["orders"] = [order_dict(ctx, o) for o in ctx.db.scalars(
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


class PayIn(BaseModel):
    method: str = Field(pattern="^(cash|card|transfer)$")
    amount: Decimal = Field(ge=0)


class AuthIn(BaseModel):
    email: str
    password: str


class SaleIn(BaseModel):
    partner_id: int | None = None
    payment_method: str = "cash"
    amount_paid: Decimal | None = None
    payments: list[PayIn] = []  # pagos combinados (efectivo + tarjeta + transferencia)
    credit: bool = False  # venta a crédito (total o el saldo no pagado)
    authorization: AuthIn | None = None  # credenciales del supervisor que autoriza descuento o crédito
    lines: list[PosLine]


def order_dict(ctx, o: PosOrder):
    from ..models import Invoice
    inv = ctx.db.get(Invoice, o.invoice_id) if o.invoice_id else None
    u = ctx.db.get(User, o.created_by) if o.created_by else None
    a = ctx.db.get(User, o.authorized_by) if o.authorized_by else None
    return to_dict(o, partner_name=o.partner.name, partner_ruc=o.partner.ruc, invoice_number=inv.number if inv else None,
                   fiscal_number=inv.fiscal_number if inv else None, invoice_residual=inv.amount_residual if inv else None,
                   cashier=u.full_name if u else None, authorized_by_name=a.full_name if a else None)


@router.post("/pos/sessions/{sid}/orders")
def sale(sid: int, data: SaleIn, ctx: Ctx = Depends(require("pos.use"))):
    payload = {**data.model_dump(exclude={"authorization"}), "lines": [l.model_dump() for l in data.lines],
               "payments": [p.model_dump() for p in data.payments],
               "authorization": data.authorization.model_dump() if data.authorization else None}
    o = svc.pos_sale(ctx.db, ctx.company, _get(ctx, sid), payload, ctx.user.id)
    ctx.db.commit()
    return order_dict(ctx, o)


@router.get("/pos/orders")
def list_orders(q: str | None = None, date_from: Date | None = None, date_to: Date | None = None, session_id: int | None = None,
                state: str | None = None, ctx: Ctx = Depends(require("pos.use"))):
    """Historial de ventas del punto de venta."""
    from sqlalchemy import or_
    from ..models import Partner
    s = select(PosOrder).where(PosOrder.company_id == ctx.company_id)
    if q:
        s = s.join(Partner, PosOrder.partner_id == Partner.id).where(or_(PosOrder.number.ilike(f"%{q}%"), Partner.name.ilike(f"%{q}%")))
    if date_from:
        s = s.where(PosOrder.date >= date_from)
    if date_to:
        s = s.where(PosOrder.date <= date_to)
    if session_id:
        s = s.where(PosOrder.session_id == session_id)
    if state:
        s = s.where(PosOrder.state == state)
    if ctx.branch_id:
        s = s.where(PosOrder.session_id.in_(select(PosSession.id).where(PosSession.branch_id == ctx.branch_id)))
    return [order_dict(ctx, o) for o in ctx.db.scalars(s.order_by(PosOrder.id.desc()).limit(500))]


class ReturnLine(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    condition: str = "good"


class PosReturnIn(BaseModel):
    lines: list[ReturnLine]
    reason: str = "return"
    notes: str | None = None
    refund_method: str = Field("cash", pattern="^(cash|card|transfer|credit)$")
    session_id: int | None = None
    authorization: AuthIn | None = None


@router.post("/pos/orders/{oid}/return")
def pos_return(oid: int, data: PosReturnIn, ctx: Ctx = Depends(require("pos.use"))):
    o = ctx.db.get(PosOrder, oid)
    if not o or o.company_id != ctx.company_id:
        raise NotFound("Ticket")
    payload = {**data.model_dump(exclude={"authorization"}), "lines": [l.model_dump() for l in data.lines],
               "authorization": data.authorization.model_dump() if data.authorization else None}
    r = svc.pos_return(ctx.db, ctx.company, o, payload, ctx.user.id)
    ctx.db.commit()
    return {"return_id": r.id, "number": r.number, "credit_note_id": r.credit_note_id, "order": order_dict(ctx, o)}


@router.get("/pos/settings")
def get_settings(ctx: Ctx = Depends(require("pos.use"))):
    c = svc.pos_settings(ctx.company)
    return {**c, "can_discount": ctx.can("pos.discount"), "can_credit": ctx.can("pos.credit"), "can_return": ctx.can("returns.write")}


class PosSettingsIn(BaseModel):
    max_discount_pct: Decimal = Field(ge=0, le=100)
    allow_credit: bool = True


@router.put("/pos/settings")
def put_settings(data: PosSettingsIn, ctx: Ctx = Depends(require("settings.manage"))):
    st = dict(ctx.company.settings or {})
    st["pos"] = {"max_discount_pct": str(data.max_discount_pct), "allow_credit": data.allow_credit}
    ctx.company.settings = st
    ctx.db.commit()
    return get_settings(ctx)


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
    return {**order_dict(ctx, o), "session_number": s.number, "company": ctx.company.name, "company_ruc": ctx.company.ruc,
            "company_address": ctx.company.address, "company_phone": ctx.company.phone}


@router.get("/pos/summary")
def summary(ctx: Ctx = Depends(require("pos.use"))):
    from sqlalchemy import func
    today = date.today()
    tot = ctx.db.execute(select(func.count(), func.coalesce(func.sum(PosOrder.amount_total), 0)).where(
        PosOrder.company_id == ctx.company_id, PosOrder.date == today, PosOrder.state == "paid")).one()
    return {"tickets_today": tot[0], "sales_today": round(float(tot[1]), 2)}
