"""Cajas, bancos, estados de cuenta y conciliación bancaria."""
import io
from datetime import date, datetime, timedelta

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..core.money import ZERO, D, money
from ..models import Account, BankAccount, BankStatement, BankStatementLine, JournalEntry, JournalLine
from . import ledger


def book_balance(db: Session, bank: BankAccount, as_of: date, currency=True):
    col = JournalLine.amount_currency if currency and bank.currency_code != "NIO" else (JournalLine.debit - JournalLine.credit)
    v = db.scalar(select(func.coalesce(func.sum(col), 0)).where(JournalLine.account_id == bank.account_id,
                                                               JournalLine.posted.is_(True), JournalLine.date <= as_of))
    return money(v)


def _line_amount(bank: BankAccount, l: JournalLine):
    return money(l.amount_currency) if bank.currency_code != "NIO" else money(D(l.debit) - D(l.credit))


def parse_statement_xlsx(content: bytes) -> list[dict]:
    ws = load_workbook(io.BytesIO(content), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h or "").strip().lower() for h in rows[0]]

    def idx(*names):
        for n in names:
            for i, h in enumerate(hdr):
                if h.startswith(n):
                    return i
        return None

    ci_date, ci_desc, ci_ref = idx("fecha"), idx("descrip", "concepto"), idx("refer", "documento")
    ci_amt, ci_dep, ci_wd = idx("monto", "importe"), idx("depósito", "deposito", "crédito", "credito"), idx("retiro", "débito", "debito")
    if ci_date is None or (ci_amt is None and ci_dep is None):
        raise BusinessError("Encabezados requeridos: Fecha, Descripción, Referencia y Monto (o Depósito/Retiro)")
    out = []
    for n, r in enumerate(rows[1:], 2):
        if not r or r[ci_date] is None:
            continue
        d = r[ci_date]
        if isinstance(d, datetime):
            d = d.date()
        elif isinstance(d, str):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                try:
                    d = datetime.strptime(d.strip(), fmt).date()
                    break
                except ValueError:
                    continue
        if not isinstance(d, date):
            raise BusinessError(f"Fila {n}: fecha inválida")
        amt = D(r[ci_amt]) if ci_amt is not None else D(r[ci_dep] or 0) - D(r[ci_wd] or 0)
        out.append({"date": d, "description": str(r[ci_desc] or "") if ci_desc is not None else "", "reference":
                    str(r[ci_ref]) if ci_ref is not None and r[ci_ref] is not None else None, "amount": money(amt)})
    return out


def create_statement(db: Session, cid: int, bank: BankAccount, name: str, lines: list[dict], balance_start=None, is_demo=False):
    if not lines:
        raise BusinessError("El estado de cuenta no tiene movimientos")
    dates = [l["date"] for l in lines]
    st = BankStatement(company_id=cid, bank_account_id=bank.id, name=name, date_from=min(dates), date_to=max(dates), is_demo=is_demo)
    st.balance_start = money(balance_start) if balance_start is not None else ZERO
    st.balance_end = money(D(st.balance_start) + sum((D(l["amount"]) for l in lines), ZERO))
    for l in lines:
        st.lines.append(BankStatementLine(date=l["date"], description=l["description"] or "", reference=l.get("reference"), amount=money(l["amount"])))
    db.add(st)
    db.flush()
    return st


def candidates(db: Session, bank: BankAccount, sline: BankStatementLine, window_days=10):
    q = select(JournalLine).where(JournalLine.account_id == bank.account_id, JournalLine.posted.is_(True),
                                  JournalLine.bank_reconciled.is_(False),
                                  JournalLine.date >= sline.date - timedelta(days=window_days),
                                  JournalLine.date <= sline.date + timedelta(days=window_days))
    return [l for l in db.scalars(q) if _line_amount(bank, l) == money(sline.amount)]


def auto_match(db: Session, st: BankStatement) -> int:
    bank = db.get(BankAccount, st.bank_account_id)
    n = 0
    for sl in st.lines:
        if sl.reconciled:
            continue
        c = candidates(db, bank, sl)
        if c:
            c.sort(key=lambda l: abs((l.date - sl.date).days))
            match_line(db, sl, c[0])
            n += 1
    _refresh_state(st)
    return n


def match_line(db: Session, sl: BankStatementLine, jl: JournalLine):
    bank = db.get(BankAccount, sl.statement.bank_account_id)
    if sl.reconciled:
        raise BusinessError("La línea del estado de cuenta ya está conciliada")
    if jl.account_id != bank.account_id or not jl.posted or jl.bank_reconciled:
        raise BusinessError("El movimiento contable no corresponde a esta cuenta o ya está conciliado")
    if _line_amount(bank, jl) != money(sl.amount):
        raise BusinessError("Los montos no coinciden")
    sl.reconciled = True
    sl.journal_line_id = jl.id
    jl.bank_reconciled = True
    db.flush()
    _refresh_state(sl.statement)


def unmatch_line(db: Session, sl: BankStatementLine):
    if sl.journal_line_id:
        jl = db.get(JournalLine, sl.journal_line_id)
        if jl:
            jl.bank_reconciled = False
    sl.reconciled = False
    sl.journal_line_id = None
    sl.statement.state = "open"
    db.flush()


def create_counterpart(db: Session, company, sl: BankStatementLine, account_id: int, description: str | None, user_id=None):
    """Registra en libros un movimiento que solo aparece en el banco (comisiones, intereses, ND/NC) y lo concilia."""
    bank = db.get(BankAccount, sl.statement.bank_account_id)
    acc = db.get(Account, account_id)
    if not acc or acc.company_id != company.id or acc.is_group:
        raise BusinessError("Cuenta de contrapartida inválida")
    amt = D(sl.amount)
    rate = ledger.get_rate(db, company.id, bank.currency_code, sl.date)
    nio = money(abs(amt) * rate)
    lines = [
        {"account_id": bank.account_id, "debit": nio if amt > 0 else 0, "credit": nio if amt < 0 else 0,
         "currency_code": bank.currency_code, "amount_currency": money(amt), "description": description or sl.description},
        {"account_id": acc.id, "debit": nio if amt < 0 else 0, "credit": nio if amt > 0 else 0, "description": description or sl.description},
    ]
    e = ledger.create_and_post(db, company.id, date_=sl.date, description=description or sl.description, lines=lines,
                               journal_id=bank.journal_id, journal_type="bank", reference=sl.reference, origin="bank",
                               origin_model="BankStatementLine", origin_id=sl.id, is_demo=sl.statement.is_demo, user_id=user_id)
    jl = next(l for l in e.lines if l.account_id == bank.account_id)
    match_line(db, sl, jl)
    return e


def _refresh_state(st: BankStatement):
    st.state = "reconciled" if st.lines and all(l.reconciled for l in st.lines) else "open"


def reconciliation_report(db: Session, bank: BankAccount, as_of: date):
    book = book_balance(db, bank, as_of)
    st = db.scalar(select(BankStatement).where(BankStatement.bank_account_id == bank.id, BankStatement.date_to <= as_of)
                   .order_by(BankStatement.date_to.desc()).limit(1))
    bank_bal = money(st.balance_end) if st else None
    q = select(JournalLine, JournalEntry).join(JournalEntry).where(
        JournalLine.account_id == bank.account_id, JournalLine.posted.is_(True), JournalLine.bank_reconciled.is_(False),
        JournalLine.date <= as_of).order_by(JournalLine.date)
    outstanding = [{"journal_line_id": l.id, "date": l.date, "number": e.number, "description": l.description or e.description,
                    "amount": _line_amount(bank, l)} for l, e in db.execute(q)]
    unrec_bank = []
    if st:
        for s in db.scalars(select(BankStatement).where(BankStatement.bank_account_id == bank.id, BankStatement.date_to <= as_of)):
            unrec_bank += [{"statement_line_id": x.id, "date": x.date, "description": x.description, "amount": x.amount}
                           for x in s.lines if not x.reconciled]
    deposits_in_transit = money(sum((o["amount"] for o in outstanding if o["amount"] > 0), ZERO))
    outstanding_checks = money(-sum((o["amount"] for o in outstanding if o["amount"] < 0), ZERO))
    unrec_bank_total = money(sum((D(u["amount"]) for u in unrec_bank), ZERO))
    adjusted_bank = money(bank_bal + deposits_in_transit - outstanding_checks) if bank_bal is not None else None
    adjusted_book = money(book + unrec_bank_total)
    return {"bank_account": bank.name, "currency_code": bank.currency_code, "as_of": as_of, "book_balance": book,
            "statement": st.name if st else None, "statement_balance": bank_bal, "deposits_in_transit": deposits_in_transit,
            "outstanding_payments": outstanding_checks, "bank_items_not_in_books": unrec_bank_total,
            "adjusted_bank_balance": adjusted_bank, "adjusted_book_balance": adjusted_book,
            "difference": money(adjusted_bank - adjusted_book) if adjusted_bank is not None else None,
            "outstanding": outstanding, "unreconciled_statement_lines": unrec_bank}
