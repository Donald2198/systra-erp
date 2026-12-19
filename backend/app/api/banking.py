from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Account, BankAccount, BankStatement, BankStatementLine, Journal, JournalLine
from ..services import banking
from .common import to_dict

router = APIRouter(prefix="/bank", tags=["Cajas y bancos"])


def _bank(ctx, bid) -> BankAccount:
    b = ctx.db.get(BankAccount, bid)
    if not b or b.company_id != ctx.company_id:
        raise NotFound("Caja/banco")
    return b


class BankIn(BaseModel):
    name: str
    kind: str = "bank"
    cash_type: str | None = None  # cajas: general / petty (caja chica) / pos
    bank_name: str | None = None
    account_number: str | None = None
    currency_code: str = "NIO"
    account_id: int
    branch_id: int | None = None
    active: bool = True


def _check_acc(ctx, data: BankIn):
    if data.kind == "cash" and data.cash_type not in ("general", "petty", "pos"):
        data.cash_type = "general"
    if data.kind != "cash":
        data.cash_type = None
    acc = ctx.db.get(Account, data.account_id)
    if not acc or acc.company_id != ctx.company_id or acc.is_group or acc.account_type != "asset_cash":
        raise BusinessError("La cuenta contable debe ser una cuenta de detalle del grupo Efectivo y Equivalentes")
    if acc.currency_code and acc.currency_code != data.currency_code:
        raise BusinessError(f"La cuenta {acc.code} está restringida a {acc.currency_code}")


@router.get("/accounts")
def list_banks(ctx: Ctx = Depends(require("bank.read"))):
    today = date.today()
    out = []
    for b in ctx.db.scalars(select(BankAccount).where(BankAccount.company_id == ctx.company_id).order_by(BankAccount.id)):
        out.append(to_dict(b, account_code=b.account.code, account_name=b.account.name,
                           balance=banking.book_balance(ctx.db, b, today), balance_nio=banking.book_balance(ctx.db, b, today, currency=False)))
    return out


@router.post("/accounts")
def create_bank(data: BankIn, ctx: Ctx = Depends(require("bank.write"))):
    _check_acc(ctx, data)
    jtype = "cash" if data.kind == "cash" else "bank"
    journal = ctx.db.scalar(select(Journal).where(Journal.company_id == ctx.company_id, Journal.journal_type == jtype))
    b = BankAccount(company_id=ctx.company_id, journal_id=journal.id if journal else None, **data.model_dump())
    ctx.db.add(b)
    ctx.db.commit()
    return to_dict(b)


@router.put("/accounts/{bid}")
def update_bank(bid: int, data: BankIn, ctx: Ctx = Depends(require("bank.write"))):
    b = _bank(ctx, bid)
    _check_acc(ctx, data)
    if b.account_id != data.account_id and ctx.db.scalar(select(JournalLine.id).where(JournalLine.account_id == b.account_id).limit(1)):
        raise BusinessError("La cuenta contable no puede cambiarse porque ya tiene movimientos")
    for k, v in data.model_dump().items():
        setattr(b, k, v)
    ctx.db.commit()
    return to_dict(b)


@router.get("/accounts/{bid}/movements")
def movements(bid: int, date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("bank.read"))):
    from ..services.reports import general_ledger

    b = _bank(ctx, bid)
    date_to = date_to or date.today()
    date_from = date_from or date(date_to.year, 1, 1)
    gl = general_ledger(ctx.db, ctx.company_id, date_from, date_to, [b.account_id])
    return gl["accounts"][0] if gl["accounts"] else {"opening": 0, "lines": [], "closing": 0}


@router.get("/statements")
def statements(bank_account_id: int | None = None, ctx: Ctx = Depends(require("bank.read"))):
    s = select(BankStatement).where(BankStatement.company_id == ctx.company_id)
    if bank_account_id:
        s = s.where(BankStatement.bank_account_id == bank_account_id)
    return [to_dict(x, lines_count=len(x.lines), reconciled_count=sum(1 for l in x.lines if l.reconciled))
            for x in ctx.db.scalars(s.order_by(BankStatement.date_to.desc()))]


@router.get("/statements/{sid}")
def get_statement(sid: int, ctx: Ctx = Depends(require("bank.read"))):
    st = ctx.db.get(BankStatement, sid)
    if not st or st.company_id != ctx.company_id:
        raise NotFound("Estado de cuenta")
    bank = _bank(ctx, st.bank_account_id)
    lines = []
    for l in st.lines:
        d = to_dict(l)
        if not l.reconciled:
            d["candidates"] = [{"id": c.id, "date": c.date, "description": c.description, "entry_id": c.entry_id}
                               for c in banking.candidates(ctx.db, bank, l)]
        lines.append(d)
    return to_dict(st, bank_account=bank.name, currency_code=bank.currency_code, lines=lines)


@router.post("/statements/import")
def import_statement(bank_account_id: int = Form(...), name: str = Form(...), balance_start: Decimal | None = Form(None),
                     file: UploadFile = File(...), ctx: Ctx = Depends(require("bank.write"))):
    """Importa un estado de cuenta en Excel (Fecha | Descripción | Referencia | Monto  o  Depósito/Retiro) y concilia automáticamente."""
    bank = _bank(ctx, bank_account_id)
    lines = banking.parse_statement_xlsx(file.file.read())
    st = banking.create_statement(ctx.db, ctx.company_id, bank, name, lines, balance_start)
    matched = banking.auto_match(ctx.db, st)
    ctx.db.commit()
    return {"statement_id": st.id, "lines": len(lines), "auto_matched": matched}


@router.post("/statements")
def create_statement(data: dict, ctx: Ctx = Depends(require("bank.write"))):
    bank = _bank(ctx, data["bank_account_id"])
    lines = [{"date": date.fromisoformat(l["date"]), "description": l.get("description", ""), "reference": l.get("reference"),
              "amount": Decimal(str(l["amount"]))} for l in data.get("lines", [])]
    st = banking.create_statement(ctx.db, ctx.company_id, bank, data.get("name") or "Estado de cuenta", lines, data.get("balance_start"))
    banking.auto_match(ctx.db, st)
    ctx.db.commit()
    return {"statement_id": st.id}


def _sline(ctx, lid) -> BankStatementLine:
    l = ctx.db.get(BankStatementLine, lid)
    if not l or l.statement.company_id != ctx.company_id:
        raise NotFound("Línea de estado de cuenta")
    return l


@router.post("/statements/{sid}/auto-match")
def auto(sid: int, ctx: Ctx = Depends(require("bank.reconcile"))):
    st = ctx.db.get(BankStatement, sid)
    if not st or st.company_id != ctx.company_id:
        raise NotFound("Estado de cuenta")
    n = banking.auto_match(ctx.db, st)
    ctx.db.commit()
    return {"matched": n}


@router.post("/statement-lines/{lid}/match")
def match(lid: int, data: dict, ctx: Ctx = Depends(require("bank.reconcile"))):
    l = _sline(ctx, lid)
    jl = ctx.db.get(JournalLine, data.get("journal_line_id"))
    if not jl or jl.company_id != ctx.company_id:
        raise NotFound("Movimiento contable")
    banking.match_line(ctx.db, l, jl)
    ctx.db.commit()
    return {"ok": True}


@router.post("/statement-lines/{lid}/unmatch")
def unmatch(lid: int, ctx: Ctx = Depends(require("bank.reconcile"))):
    banking.unmatch_line(ctx.db, _sline(ctx, lid))
    ctx.db.commit()
    return {"ok": True}


@router.post("/statement-lines/{lid}/counterpart")
def counterpart(lid: int, data: dict, ctx: Ctx = Depends(require("bank.reconcile"))):
    ctx.require("entries.post")
    e = banking.create_counterpart(ctx.db, ctx.company, _sline(ctx, lid), int(data["account_id"]), data.get("description"), ctx.user.id)
    ctx.db.commit()
    return {"entry_id": e.id, "number": e.number}


@router.get("/accounts/{bid}/reconciliation")
def reconciliation(bid: int, as_of: date | None = None, ctx: Ctx = Depends(require("bank.read"))):
    return banking.reconciliation_report(ctx.db, _bank(ctx, bid), as_of or date.today())
