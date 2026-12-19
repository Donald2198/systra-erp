"""API de Tesorería (v0.7): tablero, transferencias/depósitos/ingresos/egresos, recibos y comprobantes, reportes."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import NotFound
from ..models import Account, BankAccount, Partner, Payment, TreasuryMove, User
from ..services import treasury as svc
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(prefix="/treasury", tags=["Tesorería"])


def move_dict(ctx: Ctx, m: TreasuryMove):
    def bname(i):
        b = ctx.db.get(BankAccount, i) if i else None
        return b.name if b else None
    acc = ctx.db.get(Account, m.counterpart_account_id) if m.counterpart_account_id else None
    p = ctx.db.get(Partner, m.partner_id) if m.partner_id else None
    u = ctx.db.get(User, m.created_by) if m.created_by else None
    to = ctx.db.get(BankAccount, m.to_account_id) if m.to_account_id else None
    return to_dict(m, kind_label=svc.KINDS[m.kind], from_name=bname(m.from_account_id), to_name=bname(m.to_account_id),
                   to_currency=to.currency_code if to else None, counterpart=f"{acc.code} {acc.name}" if acc else None,
                   partner_name=p.name if p else None, created_by_name=u.full_name if u else None)


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(require("bank.read"))):
    return svc.dashboard(ctx.db, ctx.company, ctx.branch_id)


@router.get("/moves")
def list_moves(kind: str | None = None, date_from: date | None = None, date_to: date | None = None, bank_account_id: int | None = None,
               ctx: Ctx = Depends(require("bank.read"))):
    s = select(TreasuryMove).where(TreasuryMove.company_id == ctx.company_id)
    if kind:
        s = s.where(TreasuryMove.kind.in_(kind.split(",")))
    if date_from:
        s = s.where(TreasuryMove.date >= date_from)
    if date_to:
        s = s.where(TreasuryMove.date <= date_to)
    if bank_account_id:
        s = s.where((TreasuryMove.from_account_id == bank_account_id) | (TreasuryMove.to_account_id == bank_account_id))
    if ctx.branch_id:
        s = s.where(TreasuryMove.branch_id == ctx.branch_id)
    return [move_dict(ctx, m) for m in ctx.db.scalars(s.order_by(TreasuryMove.date.desc(), TreasuryMove.id.desc()).limit(500))]


class MoveIn(BaseModel):
    kind: str = Field(pattern="^(transfer|deposit|income|expense)$")
    date: date
    from_account_id: int | None = None
    to_account_id: int | None = None
    amount: Decimal = Field(gt=0)
    amount_to: Decimal | None = None
    counterpart_account_id: int | None = None
    partner_id: int | None = None
    reference: str | None = None
    description: str | None = None


@router.post("/moves")
def create_move(data: MoveIn, ctx: Ctx = Depends(require("payments.write"))):
    m = svc.register(ctx.db, ctx.company, {**data.model_dump(), "branch_id": ctx.branch_id}, ctx.user.id)
    ctx.db.commit()
    return move_dict(ctx, m)


def _move(ctx, mid) -> TreasuryMove:
    m = ctx.db.get(TreasuryMove, mid)
    if not m or m.company_id != ctx.company_id:
        raise NotFound("Movimiento de tesorería")
    return m


@router.get("/moves/{mid}")
def get_move(mid: int, ctx: Ctx = Depends(require("bank.read"))):
    return move_dict(ctx, _move(ctx, mid))


@router.post("/moves/{mid}/cancel")
def cancel_move(mid: int, data: dict | None = None, ctx: Ctx = Depends(require("payments.write"))):
    ctx.require("entries.reverse") if not ctx.can("invoices.post") else None
    m = _move(ctx, mid)
    svc.cancel(ctx.db, m, ctx.user.id, (data or {}).get("reason", ""))
    ctx.db.commit()
    return move_dict(ctx, m)


@router.get("/receipts")
def receipts(date_from: date | None = None, date_to: date | None = None, q: str | None = None, ctx: Ctx = Depends(require("payments.read"))):
    return svc.receipts(ctx.db, ctx.company_id, date_from, date_to, q, ctx.branch_id)


@router.get("/receipts/{model}/{rid}")
def receipt(model: str, rid: int, ctx: Ctx = Depends(require("payments.read"))):
    """Datos para imprimir un recibo de caja (cobro/ingreso) o un comprobante de egreso (pago/egreso)."""
    c = ctx.company
    head = {"company": c.name, "company_ruc": c.ruc, "company_address": c.address, "company_phone": c.phone}
    if model == "payment":
        p = ctx.db.get(Payment, rid)
        if not p or p.company_id != ctx.company_id:
            raise NotFound("Pago")
        b = ctx.db.get(BankAccount, p.bank_account_id)
        return {**head, "kind": "receipt" if p.payment_type == "inbound" else "voucher", "number": p.number, "date": p.date,
                "partner": p.partner.name, "partner_ruc": p.partner.ruc, "amount": p.amount, "currency_code": p.currency_code,
                "withholding": p.withholding_amount, "method": p.method, "reference": p.reference, "notes": p.notes, "state": p.state,
                "bank": b.name if b else None,
                "lines": [{"document": a.invoice.number, "amount": a.amount, "withholding": a.withholding_amount} for a in p.allocations]}
    if model == "treasury":
        m = _move(ctx, rid)
        d = move_dict(ctx, m)
        return {**head, "kind": "receipt" if m.kind == "income" else "voucher" if m.kind == "expense" else "transfer", "number": m.number,
                "date": m.date, "partner": d["partner_name"] or "", "partner_ruc": None, "amount": m.amount, "currency_code": m.currency_code,
                "withholding": 0, "method": d["kind_label"], "reference": m.reference, "notes": m.description, "state": m.state,
                "bank": d["from_name"] or d["to_name"], "to_bank": d["to_name"], "counterpart": d["counterpart"], "lines": []}
    raise NotFound("Documento")


@router.get("/report")
def report(date_from: date, date_to: date, bank_account_id: int | None = None, format: str | None = None,
           ctx: Ctx = Depends(require("bank.read"))):
    r = svc.cash_report(ctx.db, ctx.company, date_from, date_to, bank_account_id)
    if format == "xlsx":
        cols = [("name", "Caja / banco"), ("currency_code", "Moneda"), ("opening_nio", "Saldo inicial C$"), ("inflow_nio", "Ingresos C$"),
                ("outflow_nio", "Egresos C$"), ("closing_nio", "Saldo final C$"), ("closing", "Saldo final (moneda)")]
        return xlsx_response(to_xlsx(f"Movimiento de cajas y bancos {date_from} a {date_to}", cols, r["accounts"], ctx.company.name),
                             f"tesoreria_{date_from}_{date_to}.xlsx")
    return r
