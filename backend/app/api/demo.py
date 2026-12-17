from fastapi import APIRouter, Depends

from ..core.deps import Ctx, require
from ..services import demo

router = APIRouter(prefix="/demo", tags=["Datos de demostración"])


@router.get("/status")
def status(ctx: Ctx = Depends(require("dashboard.read"))):
    return {"company_is_demo": ctx.company.is_demo, **demo.demo_status(ctx.db, ctx.company_id)}


@router.post("/load")
def load(ctx: Ctx = Depends(require("demo.manage"))):
    r = demo.load_demo(ctx.db, ctx.company)
    demo.demo_inbox(ctx.db, ctx.company, ctx.user)
    ctx.db.commit()
    return r


@router.post("/purge")
def purge(ctx: Ctx = Depends(require("demo.manage"))):
    r = demo.purge_demo(ctx.db, ctx.company)
    ctx.db.commit()
    return r
