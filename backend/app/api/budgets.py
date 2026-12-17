from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, Budget, BudgetLine
from ..services import reports
from .common import to_dict

router = APIRouter(prefix="/budgets", tags=["Presupuestos"])


class BLineIn(BaseModel):
    account_id: int
    month: int = Field(ge=1, le=12)
    amount: Decimal


class BudgetIn(BaseModel):
    name: str
    year: int
    cost_center_id: int | None = None
    notes: str | None = None
    lines: list[BLineIn] = []


def _budget(ctx, bid) -> Budget:
    b = ctx.db.get(Budget, bid)
    if not b or b.company_id != ctx.company_id:
        raise NotFound("Presupuesto")
    return b


def _set_lines(ctx, b: Budget, lines: list[BLineIn]):
    b.lines.clear()
    ctx.db.flush()
    seen = set()
    for l in lines:
        a = ctx.db.get(Account, l.account_id)
        if not a or a.company_id != ctx.company_id or a.is_group:
            raise BusinessError("Cuenta inválida en el presupuesto")
        if a.account_class not in ("income", "expense"):
            raise BusinessError(f"La cuenta {a.code} no es de resultados")
        if (l.account_id, l.month) in seen:
            raise BusinessError(f"Cuenta {a.code} repetida en el mes {l.month}")
        seen.add((l.account_id, l.month))
        b.lines.append(BudgetLine(account_id=l.account_id, month=l.month, amount=money(l.amount)))


@router.get("")
def list_budgets(ctx: Ctx = Depends(require("budgets.read"))):
    return [to_dict(b, total=money(sum((D(l.amount) for l in b.lines), ZERO)))
            for b in ctx.db.scalars(select(Budget).where(Budget.company_id == ctx.company_id).order_by(Budget.year.desc()))]


@router.post("")
def create_budget(data: BudgetIn, ctx: Ctx = Depends(require("budgets.write"))):
    b = Budget(company_id=ctx.company_id, name=data.name, year=data.year, cost_center_id=data.cost_center_id, notes=data.notes)
    ctx.db.add(b)
    _set_lines(ctx, b, data.lines)
    ctx.db.commit()
    return to_dict(b)


@router.put("/{bid}")
def update_budget(bid: int, data: BudgetIn, ctx: Ctx = Depends(require("budgets.write"))):
    b = _budget(ctx, bid)
    if b.state == "approved":
        raise BusinessError("El presupuesto aprobado no se puede modificar")
    b.name, b.year, b.cost_center_id, b.notes = data.name, data.year, data.cost_center_id, data.notes
    _set_lines(ctx, b, data.lines)
    ctx.db.commit()
    return to_dict(b)


@router.post("/{bid}/approve")
def approve(bid: int, ctx: Ctx = Depends(require("budgets.write"))):
    b = _budget(ctx, bid)
    b.state = "approved"
    ctx.db.commit()
    return to_dict(b)


@router.get("/{bid}")
def budget_vs_actual(bid: int, ctx: Ctx = Depends(require("budgets.read"))):
    b = _budget(ctx, bid)
    accs = {a.id: a for a in ctx.db.scalars(select(Account).where(Account.company_id == ctx.company_id))}
    plan: dict[int, dict[int, Decimal]] = {}
    for l in b.lines:
        plan.setdefault(l.account_id, {})[l.month] = D(l.amount)
    rows = []
    totals = {"budget": ZERO, "actual": ZERO}
    actual_by_month = {}
    for m in range(1, 13):
        d1 = date(b.year, m, 1)
        d2 = date(b.year + (m == 12), m % 12 + 1, 1)
        from datetime import timedelta
        actual_by_month[m] = reports.balances(ctx.db, ctx.company_id, date_from=d1, date_to=d2 - timedelta(days=1),
                                              cost_center_id=b.cost_center_id, exclude_closing=True)
    for aid, months in sorted(plan.items(), key=lambda x: accs[x[0]].code):
        a = accs[aid]
        sign = -1 if a.account_class == "income" else 1
        monthly = []
        for m in range(1, 13):
            dr, cr = actual_by_month[m].get(aid, (ZERO, ZERO))
            monthly.append({"month": m, "budget": months.get(m, ZERO), "actual": money((dr - cr) * sign)})
        bt = sum((x["budget"] for x in monthly), ZERO)
        at = sum((x["actual"] for x in monthly), ZERO)
        totals["budget"] += bt
        totals["actual"] += at
        rows.append({"account_id": aid, "code": a.code, "name": a.name, "class": a.account_class, "budget": bt, "actual": at,
                     "variance": money(bt - at), "execution_pct": float(at / bt * 100) if bt else None, "monthly": monthly})
    return to_dict(b, rows=rows, totals=totals, lines=[to_dict(l) for l in b.lines])
