"""Caja de resguardo: bóvedas, movimientos, fondos en custodia y arqueos."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import NotFound
from ..models import User, Vault, VaultCount, VaultMovement
from ..services import vault as svc
from .common import to_dict

router = APIRouter(prefix="/vaults", tags=["Caja de resguardo"])


def _vault(ctx: Ctx, vid) -> Vault:
    v = ctx.db.get(Vault, vid)
    if not v or v.company_id != ctx.company_id:
        raise NotFound("Bóveda")
    ctx.check_branch(v, "Bóveda") if v.branch_id else None
    return v


def _names(ctx):
    return {u.id: u.full_name for u in ctx.db.scalars(select(User))}


@router.get("")
def list_vaults(ctx: Ctx = Depends(require("vault.read"))):
    q = select(Vault).where(Vault.company_id == ctx.company_id)
    if ctx.branch_id:
        q = q.where(Vault.branch_id == ctx.branch_id)
    names = _names(ctx)
    return {"items": [to_dict(v, custodian_name=names.get(v.custodian_id), **svc.vault_summary(ctx.db, v))
                      for v in ctx.db.scalars(q.order_by(Vault.name))],
            "denominations": svc.DENOMINATIONS}


class VaultIn(BaseModel):
    name: str = Field(min_length=1)
    currency_code: str = "NIO"
    account_id: int | None = None
    branch_id: int | None = None
    custodian_id: int | None = None
    max_amount: Decimal = Decimal(0)
    location: str | None = None


@router.post("")
def create_vault(data: VaultIn, ctx: Ctx = Depends(require("vault.approve"))):
    v = svc.create_vault(ctx.db, ctx.company_id, data.model_dump())
    ctx.db.commit()
    return to_dict(v, **svc.vault_summary(ctx.db, v))


@router.put("/{vid}")
def update_vault(vid: int, data: VaultIn, ctx: Ctx = Depends(require("vault.approve"))):
    v = _vault(ctx, vid)
    v.name, v.branch_id, v.custodian_id, v.location = data.name, data.branch_id, data.custodian_id, data.location
    v.max_amount = data.max_amount
    ctx.db.commit()
    return to_dict(v, **svc.vault_summary(ctx.db, v))


@router.get("/{vid}")
def get_vault(vid: int, ctx: Ctx = Depends(require("vault.read"))):
    v = _vault(ctx, vid)
    names = _names(ctx)
    moves = ctx.db.scalars(select(VaultMovement).where(VaultMovement.vault_id == v.id).order_by(VaultMovement.date.desc(), VaultMovement.id.desc()).limit(300))
    counts = ctx.db.scalars(select(VaultCount).where(VaultCount.vault_id == v.id).order_by(VaultCount.date.desc(), VaultCount.id.desc()).limit(100))
    return to_dict(v, custodian_name=names.get(v.custodian_id), **svc.vault_summary(ctx.db, v),
                   denominations=svc.DENOMINATIONS[v.currency_code],
                   movements=[to_dict(m, user_name=names.get(m.user_id)) for m in moves],
                   counts=[to_dict(c, counted_by_name=names.get(c.counted_by), approved_by_name=names.get(c.approved_by)) for c in counts])


class MoveIn(BaseModel):
    direction: str = Field(pattern="^(in|out)$")
    date: date
    amount: Decimal = Field(gt=0)
    counterpart: str = Field("bank", pattern="^(bank|custody)$")
    bank_account_id: int | None = None
    custody_partner_id: int | None = None
    description: str | None = None
    reference: str | None = None


@router.post("/{vid}/movements")
def add_movement(vid: int, data: MoveIn, ctx: Ctx = Depends(require("vault.write"))):
    v = _vault(ctx, vid)
    m = svc.register_movement(ctx.db, ctx.company, v, data.model_dump(), ctx.user.id)
    ctx.db.commit()
    return to_dict(m, warning=getattr(m, "warning", None), **svc.vault_summary(ctx.db, v))


class CountIn(BaseModel):
    date: date
    denominations: dict[str, int] = {}
    witness: str | None = None
    notes: str | None = None


def _count(ctx, cid) -> VaultCount:
    c = ctx.db.get(VaultCount, cid)
    if not c or c.company_id != ctx.company_id:
        raise NotFound("Arqueo")
    _vault(ctx, c.vault_id)
    return c


@router.post("/{vid}/counts")
def create_count(vid: int, data: CountIn, ctx: Ctx = Depends(require("vault.count"))):
    v = _vault(ctx, vid)
    c = svc.save_count(ctx.db, v, data.model_dump(), user_id=ctx.user.id)
    ctx.db.commit()
    return to_dict(c)


@router.put("/counts/{cid}")
def update_count(cid: int, data: CountIn, ctx: Ctx = Depends(require("vault.count"))):
    c = _count(ctx, cid)
    svc.save_count(ctx.db, ctx.db.get(Vault, c.vault_id), data.model_dump(), c)
    ctx.db.commit()
    return to_dict(c)


@router.post("/counts/{cid}/approve")
def approve_count(cid: int, ctx: Ctx = Depends(require("vault.approve"))):
    c = _count(ctx, cid)
    svc.approve_count(ctx.db, ctx.company, c, ctx.user.id)
    ctx.db.commit()
    return to_dict(c)


@router.delete("/counts/{cid}")
def delete_count(cid: int, ctx: Ctx = Depends(require("vault.count"))):
    c = _count(ctx, cid)
    if c.state != "draft":
        from ..core.errors import BusinessError
        raise BusinessError("Un arqueo aprobado no se elimina")
    ctx.db.delete(c)
    ctx.db.commit()
    return {"ok": True}
