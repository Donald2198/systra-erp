"""Activos fijos: tabla de depreciación (línea recta), contabilización mensual y baja de activos."""
import calendar
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..core.money import ZERO, D, money
from ..models import DepreciationLine, FixedAsset, JournalEntry
from . import ledger


def _month_end(y, m):
    return date(y, m, calendar.monthrange(y, m)[1])


def schedule(asset: FixedAsset) -> list[dict]:
    """Línea recta mensual; el último mes absorbe el redondeo. Inicia el mes de 'depreciation_start'."""
    base = D(asset.cost) - D(asset.salvage_value)
    n = int(asset.useful_life_months)
    if n <= 0 or base <= 0:
        return []
    monthly = money(base / n)
    rows, acc = [], ZERO
    y, m = asset.depreciation_start.year, asset.depreciation_start.month
    for i in range(n):
        amt = monthly if i < n - 1 else money(base - acc)
        acc += amt
        rows.append({"date": _month_end(y, m), "amount": amt, "accumulated": money(acc), "book_value": money(D(asset.cost) - acc)})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return rows


def validate_asset(asset: FixedAsset):
    if D(asset.cost) <= 0:
        raise BusinessError("El costo del activo debe ser mayor que cero")
    if D(asset.salvage_value) < 0 or D(asset.salvage_value) >= D(asset.cost):
        raise BusinessError("El valor residual debe ser menor que el costo")
    if asset.useful_life_months <= 0:
        raise BusinessError("La vida útil debe ser mayor que cero")
    if asset.depreciation_start < asset.acquisition_date.replace(day=1):
        raise BusinessError("La depreciación no puede iniciar antes de la adquisición")


def posted_dates(asset: FixedAsset) -> set[date]:
    return {l.date for l in asset.depreciation_lines}


def run_depreciation(db: Session, cid: int, up_to: date, user_id=None, asset_ids: list[int] | None = None, is_demo=None) -> list[JournalEntry]:
    """Genera un asiento por mes con todas las depreciaciones pendientes hasta la fecha indicada."""
    q = select(FixedAsset).where(FixedAsset.company_id == cid, FixedAsset.state == "running")
    if asset_ids:
        q = q.where(FixedAsset.id.in_(asset_ids))
    if is_demo is not None:
        q = q.where(FixedAsset.is_demo.is_(is_demo))
    by_month = defaultdict(list)
    for a in db.scalars(q):
        done = posted_dates(a)
        for row in schedule(a):
            if row["date"] <= up_to and row["date"] not in done:
                by_month[row["date"]].append((a, row))
    entries = []
    for d in sorted(by_month):
        items = by_month[d]
        lines = []
        for a, row in items:
            lines.append({"account_id": a.expense_account_id, "debit": row["amount"], "cost_center_id": a.cost_center_id,
                          "description": f"Depreciación {a.code} {a.name}"})
            lines.append({"account_id": a.depreciation_account_id, "credit": row["amount"], "description": f"Dep. acumulada {a.code}"})
        e = ledger.create_and_post(db, cid, date_=d, description=f"Depreciación de activos fijos {d:%m/%Y}", lines=lines,
                                   journal_type="depreciation", origin="depreciation", is_demo=any(a.is_demo for a, _ in items),
                                   user_id=user_id)
        for a, row in items:
            a.depreciation_lines.append(DepreciationLine(date=d, amount=row["amount"], accumulated=row["accumulated"],
                                                         book_value=row["book_value"], entry_id=e.id))
            if row["book_value"] <= D(a.salvage_value):
                a.state = "fully_depreciated"
        entries.append(e)
    db.flush()
    return entries


def dispose(db: Session, company, asset: FixedAsset, d: date, proceeds, proceeds_account_id: int | None, user_id=None):
    from .setup import account_by_code

    if asset.state == "disposed":
        raise BusinessError("El activo ya fue dado de baja")
    run_depreciation(db, company.id, d, user_id, [asset.id])
    db.refresh(asset)
    accumulated = sum((D(l.amount) for l in asset.depreciation_lines), ZERO)
    cost = D(asset.cost)
    proceeds = money(proceeds or 0)
    book = cost - accumulated
    gain = proceeds - book
    lines = [{"account_id": asset.depreciation_account_id, "debit": accumulated, "description": "Baja: depreciación acumulada"},
             {"account_id": asset.asset_account_id, "credit": cost, "description": "Baja: costo del activo"}]
    if proceeds > 0:
        if not proceeds_account_id:
            raise BusinessError("Indique la cuenta donde se recibe el producto de la venta")
        lines.append({"account_id": proceeds_account_id, "debit": proceeds, "description": "Producto de la venta"})
    if gain > 0:
        lines.append({"account_id": account_by_code(db, company.id, "71103000").id, "credit": money(gain), "description": "Ganancia en venta de activo"})
    elif gain < 0:
        lines.append({"account_id": account_by_code(db, company.id, "64104000").id, "debit": money(-gain), "description": "Pérdida en baja de activo"})
    lines = [l for l in lines if D(l.get("debit")) > 0 or D(l.get("credit")) > 0]
    e = ledger.create_and_post(db, company.id, date_=d, description=f"Baja de activo {asset.code} {asset.name}", lines=lines,
                               journal_type="depreciation", origin="asset_disposal", is_demo=asset.is_demo, user_id=user_id)
    asset.state = "disposed"
    asset.disposal_date = d
    asset.disposal_entry_id = e.id
    db.flush()
    return e
