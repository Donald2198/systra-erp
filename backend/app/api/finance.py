"""Finanzas: análisis financiero, flujo de caja proyectado, créditos, préstamos e inversiones."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import CashPlanItem, FinInstrument
from ..services import finance as svc
from .common import to_dict

router = APIRouter(prefix="/finance", tags=["Finanzas"])


@router.get("/analysis")
def analysis(as_of: date | None = None, date_from: date | None = None, ctx: Ctx = Depends(require("finance.read"))):
    return svc.analysis(ctx.db, ctx.company_id, as_of or date.today(), date_from)


@router.get("/forecast")
def forecast(start: date | None = None, weeks: int = 13, ctx: Ctx = Depends(require("finance.read"))):
    return svc.forecast(ctx.db, ctx.company_id, start or date.today(), weeks)


# ------------------------------------------------------------------ partidas planificadas
class PlanIn(BaseModel):
    date: date
    description: str = Field(min_length=1, max_length=200)
    category: str = "otros"
    direction: str = Field(pattern="^(in|out)$")
    amount: Decimal = Field(gt=0)
    recurrence: str = Field("none", pattern="^(none|monthly)$")
    active: bool = True


@router.get("/plan")
def plan_items(ctx: Ctx = Depends(require("finance.read"))):
    return [to_dict(p) for p in ctx.db.scalars(select(CashPlanItem).where(CashPlanItem.company_id == ctx.company_id).order_by(CashPlanItem.date))]


def _plan(ctx, pid) -> CashPlanItem:
    p = ctx.db.get(CashPlanItem, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Partida")
    return p


@router.post("/plan")
def create_plan(data: PlanIn, ctx: Ctx = Depends(require("finance.write"))):
    p = CashPlanItem(company_id=ctx.company_id, **data.model_dump())
    ctx.db.add(p)
    ctx.db.commit()
    return to_dict(p)


@router.put("/plan/{pid}")
def update_plan(pid: int, data: PlanIn, ctx: Ctx = Depends(require("finance.write"))):
    p = _plan(ctx, pid)
    for k, v in data.model_dump().items():
        setattr(p, k, v)
    ctx.db.commit()
    return to_dict(p)


@router.delete("/plan/{pid}")
def delete_plan(pid: int, ctx: Ctx = Depends(require("finance.write"))):
    ctx.db.delete(_plan(ctx, pid))
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ instrumentos
class InstrumentIn(BaseModel):
    kind: str = Field(pattern="^(credit_line|loan|investment)$")
    name: str
    institution: str | None = None
    reference: str | None = None
    currency_code: str = "NIO"
    limit_amount: Decimal = Decimal(0)
    rate: Decimal = Decimal(0)
    start_date: date
    maturity_date: date | None = None
    account_id: int | None = None
    interest_account_id: int | None = None
    notes: str | None = None


def _inst(ctx, iid) -> FinInstrument:
    i = ctx.db.get(FinInstrument, iid)
    if not i or i.company_id != ctx.company_id:
        raise NotFound("Instrumento financiero")
    return i


def _inst_dict(ctx, i: FinInstrument, full=False):
    d = to_dict(i, **svc.instrument_summary(ctx.db, i))
    if full:
        labels = svc.MOVE_KINDS[i.kind]
        d["movements"] = [to_dict(m, kind_label=labels.get(m.kind, m.kind)) for m in reversed(i.movements)]
        d["move_kinds"] = labels
    return d


@router.get("/instruments")
def instruments(kind: str | None = None, ctx: Ctx = Depends(require("finance.read"))):
    q = select(FinInstrument).where(FinInstrument.company_id == ctx.company_id)
    if kind:
        q = q.where(FinInstrument.kind == kind)
    rows = [_inst_dict(ctx, i) for i in ctx.db.scalars(q.order_by(FinInstrument.state, FinInstrument.name))]
    debt = sum((Decimal(str(r["balance"])) for r in rows if r["kind"] != "investment" and r["currency_code"] == "NIO"), Decimal(0))
    inv = sum((Decimal(str(r["balance"])) for r in rows if r["kind"] == "investment" and r["currency_code"] == "NIO"), Decimal(0))
    avail = sum((Decimal(str(r["available"] or 0)) for r in rows if r["kind"] == "credit_line" and r["currency_code"] == "NIO"), Decimal(0))
    return {"items": rows, "kinds": svc.KIND_LABELS, "defaults": svc.DEFAULTS,
            "totals_nio": {"debt": debt, "investments": inv, "credit_available": avail}}


@router.post("/instruments")
def create_instrument(data: InstrumentIn, ctx: Ctx = Depends(require("finance.write"))):
    i = svc.save_instrument(ctx.db, ctx.company_id, data.model_dump())
    ctx.db.commit()
    return _inst_dict(ctx, i, True)


@router.get("/instruments/{iid}")
def get_instrument(iid: int, ctx: Ctx = Depends(require("finance.read"))):
    return _inst_dict(ctx, _inst(ctx, iid), True)


@router.put("/instruments/{iid}")
def update_instrument(iid: int, data: InstrumentIn, ctx: Ctx = Depends(require("finance.write"))):
    i = _inst(ctx, iid)
    if data.kind != i.kind:
        raise BusinessError("No se puede cambiar el tipo de instrumento")
    svc.save_instrument(ctx.db, ctx.company_id, data.model_dump(), i)
    ctx.db.commit()
    return _inst_dict(ctx, i, True)


@router.post("/instruments/{iid}/close")
def close_instrument(iid: int, ctx: Ctx = Depends(require("finance.write"))):
    i = _inst(ctx, iid)
    if i.state == "active" and svc.instrument_balance(ctx.db, i) != 0:
        raise BusinessError("Solo se puede cerrar un instrumento con capital vigente en cero")
    i.state = "closed" if i.state == "active" else "active"
    ctx.db.commit()
    return _inst_dict(ctx, i, True)


class MovementIn(BaseModel):
    kind: str
    date: date
    amount: Decimal = Field(gt=0)
    bank_account_id: int
    description: str | None = None


@router.post("/instruments/{iid}/movements")
def add_movement(iid: int, data: MovementIn, ctx: Ctx = Depends(require("finance.write"))):
    i = _inst(ctx, iid)
    svc.register_movement(ctx.db, ctx.company, i, data.model_dump(), ctx.user.id)
    ctx.db.commit()
    return _inst_dict(ctx, i, True)
