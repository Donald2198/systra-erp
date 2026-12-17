from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO
from ..models import Account, FixedAsset
from ..services import assets as svc
from .common import parse_date, to_dict

router = APIRouter(prefix="/assets", tags=["Activos fijos"])


class AssetIn(BaseModel):
    code: str
    name: str
    category: str
    acquisition_date: date
    depreciation_start: date | None = None
    cost: Decimal = Field(gt=0)
    salvage_value: Decimal = Field(Decimal(0), ge=0)
    useful_life_months: int = Field(gt=0, le=1200)
    asset_account_id: int
    depreciation_account_id: int
    expense_account_id: int
    cost_center_id: int | None = None
    branch_id: int | None = None
    supplier_id: int | None = None
    notes: str | None = None


def _asset(ctx, aid) -> FixedAsset:
    a = ctx.db.get(FixedAsset, aid)
    if not a or a.company_id != ctx.company_id:
        raise NotFound("Activo")
    return a


def asset_dict(a: FixedAsset, full=False):
    acc = sum((l.amount for l in a.depreciation_lines), ZERO)
    d = to_dict(a, accumulated=acc, book_value=a.cost - acc)
    if full:
        posted = {l.date: l for l in a.depreciation_lines}
        d["schedule"] = [{**r, "posted": r["date"] in posted, "entry_id": posted[r["date"]].entry_id if r["date"] in posted else None}
                         for r in svc.schedule(a)]
    return d


def _check_accounts(ctx, data: AssetIn):
    for fid, types in ((data.asset_account_id, ("asset_fixed",)), (data.depreciation_account_id, ("asset_contra",)),
                       (data.expense_account_id, ("expense", "expense_depreciation", "cost_of_revenue"))):
        a = ctx.db.get(Account, fid)
        if not a or a.company_id != ctx.company_id or a.is_group or a.account_type not in types:
            raise BusinessError(f"Cuenta inválida para el activo (se esperaba tipo {', '.join(types)})")


@router.get("")
def list_assets(state: str | None = None, ctx: Ctx = Depends(require("assets.read"))):
    s = select(FixedAsset).where(FixedAsset.company_id == ctx.company_id)
    if state:
        s = s.where(FixedAsset.state == state)
    return [asset_dict(a) for a in ctx.db.scalars(s.order_by(FixedAsset.code))]


@router.get("/{aid}")
def get_asset(aid: int, ctx: Ctx = Depends(require("assets.read"))):
    return asset_dict(_asset(ctx, aid), True)


@router.post("")
def create_asset(data: AssetIn, ctx: Ctx = Depends(require("assets.write"))):
    _check_accounts(ctx, data)
    vals = data.model_dump()
    vals["depreciation_start"] = vals["depreciation_start"] or data.acquisition_date
    a = FixedAsset(company_id=ctx.company_id, **vals)
    svc.validate_asset(a)
    ctx.db.add(a)
    ctx.db.commit()
    return asset_dict(a, True)


@router.put("/{aid}")
def update_asset(aid: int, data: AssetIn, ctx: Ctx = Depends(require("assets.write"))):
    a = _asset(ctx, aid)
    if a.depreciation_lines:
        raise BusinessError("El activo ya tiene depreciaciones contabilizadas; solo puede darse de baja")
    _check_accounts(ctx, data)
    for k, v in data.model_dump().items():
        setattr(a, k, v)
    a.depreciation_start = data.depreciation_start or data.acquisition_date
    svc.validate_asset(a)
    ctx.db.commit()
    return asset_dict(a, True)


@router.post("/depreciate")
def depreciate(data: dict, ctx: Ctx = Depends(require("assets.depreciate"))):
    up_to = parse_date(data.get("date"), date.today())
    entries = svc.run_depreciation(ctx.db, ctx.company_id, up_to, ctx.user.id, data.get("asset_ids"))
    ctx.db.commit()
    return {"entries": [e.number for e in entries], "total": sum((e.total_debit for e in entries), ZERO)}


@router.post("/{aid}/dispose")
def dispose(aid: int, data: dict, ctx: Ctx = Depends(require("assets.write"))):
    ctx.require("entries.post")
    a = _asset(ctx, aid)
    e = svc.dispose(ctx.db, ctx.company, a, parse_date(data.get("date"), date.today()), Decimal(str(data.get("proceeds") or 0)),
                    data.get("proceeds_account_id"), ctx.user.id)
    ctx.db.commit()
    return {"entry": e.number}
