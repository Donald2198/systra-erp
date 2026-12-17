"""Motor contable: períodos, tipos de cambio, creación, contabilización y reversión de asientos.

Reglas de integridad aplicadas a todo asiento contabilizado:
  * partida doble: suma(debe) == suma(haber) en moneda de la empresa;
  * al menos dos líneas, ninguna con debe y haber a la vez ni con montos negativos;
  * solo cuentas de detalle (no de grupo), activas y de la misma empresa;
  * cuentas restringidas a una moneda solo aceptan movimientos en esa moneda;
  * la fecha debe caer en un período abierto de un ejercicio abierto;
  * un asiento contabilizado es inmutable: se corrige con un asiento de reversión.
"""
import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError, NotFound
from ..core.money import ZERO, D, money
from ..models import Account, ExchangeRate, FiscalYear, Journal, JournalEntry, JournalLine, Period


# ---------------------------------------------------------------- períodos
def ensure_fiscal_year(db: Session, company_id: int, year: int) -> FiscalYear:
    fy = db.scalar(select(FiscalYear).where(FiscalYear.company_id == company_id, FiscalYear.year == year))
    if fy:
        return fy
    fy = FiscalYear(company_id=company_id, year=year, date_start=date(year, 1, 1), date_end=date(year, 12, 31))
    for m in range(1, 13):
        last = calendar.monthrange(year, m)[1]
        fy.periods.append(Period(company_id=company_id, month=m, date_start=date(year, m, 1), date_end=date(year, m, last)))
    db.add(fy)
    db.flush()
    return fy


def get_period(db: Session, company_id: int, d: date, create: bool = True) -> Period:
    p = db.scalar(select(Period).where(Period.company_id == company_id, Period.date_start <= d, Period.date_end >= d))
    if not p and create:
        ensure_fiscal_year(db, company_id, d.year)
        p = db.scalar(select(Period).where(Period.company_id == company_id, Period.date_start <= d, Period.date_end >= d))
    if not p:
        raise BusinessError(f"No existe período contable para la fecha {d}")
    return p


def check_period_open(db: Session, company_id: int, d: date, allow_closing: bool = False):
    p = get_period(db, company_id, d)
    if p.fiscal_year.state == "closed" and not allow_closing:
        raise BusinessError(f"El ejercicio {p.fiscal_year.year} está cerrado; no se permiten movimientos con fecha {d}")
    if p.state == "closed":
        raise BusinessError(f"El período {p.month:02d}/{p.fiscal_year.year} está cerrado; no se permiten movimientos con fecha {d}")
    return p


# ---------------------------------------------------------------- monedas
def get_rate(db: Session, company_id: int, currency: str, d: date, company_currency: str = "NIO") -> Decimal:
    if not currency or currency == company_currency:
        return Decimal(1)
    r = db.scalar(
        select(ExchangeRate).where(ExchangeRate.company_id == company_id, ExchangeRate.currency_code == currency,
                                   ExchangeRate.date <= d).order_by(ExchangeRate.date.desc()).limit(1))
    if not r:
        raise BusinessError(f"No hay tipo de cambio registrado para {currency} en o antes del {d}")
    return D(r.rate)


# ---------------------------------------------------------------- asientos
def _journal(db, company_id, journal_id=None, journal_type=None) -> Journal:
    if journal_id:
        j = db.get(Journal, journal_id)
    else:
        j = db.scalar(select(Journal).where(Journal.company_id == company_id, Journal.journal_type == journal_type,
                                            Journal.active.is_(True)).order_by(Journal.id))
    if not j or j.company_id != company_id:
        raise NotFound("Diario")
    return j


def build_entry(db: Session, company_id: int, *, date_: date, description: str, lines: list[dict], journal_id: int | None = None,
                journal_type: str = "general", reference: str | None = None, currency_code: str = "NIO",
                exchange_rate=None, branch_id=None, origin="manual", origin_model=None, origin_id=None,
                is_demo=False, is_closing=False, user_id=None, company_currency="NIO") -> JournalEntry:
    """Crea un asiento en borrador. Si la moneda del asiento es extranjera, los montos de las líneas se
    expresan en esa moneda y se convierten a moneda local con el tipo de cambio (redondeo ajustado)."""
    journal = _journal(db, company_id, journal_id, journal_type)
    rate = D(exchange_rate) if exchange_rate else get_rate(db, company_id, currency_code, date_, company_currency)
    foreign = currency_code != company_currency
    entry = JournalEntry(company_id=company_id, journal_id=journal.id, date=date_, description=description, reference=reference,
                         currency_code=currency_code, exchange_rate=rate, branch_id=branch_id, origin=origin,
                         origin_model=origin_model, origin_id=origin_id, is_demo=is_demo, is_closing=is_closing,
                         created_by=user_id)
    for i, l in enumerate(lines):
        dr, cr = money(l.get("debit")), money(l.get("credit"))
        line_cur = l.get("currency_code") or currency_code
        if foreign and line_cur == currency_code and l.get("amount_currency") is None:
            amount_cur = dr - cr
            dr, cr = money(dr * rate), money(cr * rate)
        else:
            amount_cur = money(l["amount_currency"]) if l.get("amount_currency") is not None else (dr - cr)
        entry.lines.append(JournalLine(
            company_id=company_id, sequence=i, account_id=l["account_id"], partner_id=l.get("partner_id"),
            cost_center_id=l.get("cost_center_id"), description=l.get("description"), debit=dr, credit=cr,
            currency_code=line_cur, amount_currency=amount_cur, date=date_, is_demo=is_demo))
    if foreign:  # ajuste de redondeo por conversión
        diff = sum((ln.debit for ln in entry.lines), ZERO) - sum((ln.credit for ln in entry.lines), ZERO)
        if diff != 0 and abs(diff) <= Decimal("0.05") * len(entry.lines):
            big = max(entry.lines, key=lambda x: x.debit + x.credit)
            if big.credit > 0:
                big.credit = money(big.credit + diff)
            else:
                big.debit = money(big.debit - diff)
    _totals(entry)
    db.add(entry)
    db.flush()
    return entry


def _totals(entry: JournalEntry):
    entry.total_debit = money(sum((D(l.debit) for l in entry.lines), ZERO))
    entry.total_credit = money(sum((D(l.credit) for l in entry.lines), ZERO))


def validate_entry(db: Session, entry: JournalEntry, allow_closing=False):
    errors = []
    if len(entry.lines) < 2:
        errors.append("El asiento debe tener al menos dos líneas")
    for idx, l in enumerate(entry.lines, 1):
        acc = db.get(Account, l.account_id)
        dr, cr = D(l.debit), D(l.credit)
        if acc is None or acc.company_id != entry.company_id:
            errors.append(f"Línea {idx}: cuenta inválida")
            continue
        if acc.is_group:
            errors.append(f"Línea {idx}: la cuenta {acc.code} {acc.name} es de grupo y no admite movimientos")
        if not acc.active:
            errors.append(f"Línea {idx}: la cuenta {acc.code} está inactiva")
        if dr < 0 or cr < 0:
            errors.append(f"Línea {idx}: no se permiten montos negativos")
        if dr > 0 and cr > 0:
            errors.append(f"Línea {idx}: una línea no puede tener debe y haber simultáneamente")
        if dr == 0 and cr == 0:
            errors.append(f"Línea {idx}: monto en cero")
        if acc.currency_code and acc.currency_code != "NIO" and l.currency_code != acc.currency_code:
            errors.append(f"Línea {idx}: la cuenta {acc.code} solo admite movimientos en {acc.currency_code}")
    _totals(entry)
    if entry.total_debit != entry.total_credit:
        errors.append(f"Asiento descuadrado: Debe {entry.total_debit:,.2f} ≠ Haber {entry.total_credit:,.2f}")
    if entry.total_debit == 0:
        errors.append("El asiento no tiene montos")
    if errors:
        raise BusinessError("; ".join(errors), "invalid_entry")
    check_period_open(db, entry.company_id, entry.date, allow_closing=allow_closing)


def post_entry(db: Session, entry: JournalEntry, user_id=None, allow_closing=False) -> JournalEntry:
    if entry.state != "draft":
        raise BusinessError("Solo se pueden contabilizar asientos en borrador")
    validate_entry(db, entry, allow_closing=allow_closing)
    journal = db.scalar(select(Journal).where(Journal.id == entry.journal_id).with_for_update())
    entry.number = f"{journal.code}/{entry.date.year}/{journal.next_number:05d}"
    journal.next_number += 1
    entry.state = "posted"
    entry.posted_by = user_id
    entry.posted_at = date.today()
    for l in entry.lines:
        l.posted = True
        l.date = entry.date
    db.flush()
    audit.log(db, "post", "JournalEntry", entry.id, f"Asiento {entry.number} contabilizado por {entry.total_debit:,.2f}",
              company_id=entry.company_id)
    return entry


def create_and_post(db: Session, company_id: int, **kw) -> JournalEntry:
    allow_closing = kw.pop("allow_closing", False)
    e = build_entry(db, company_id, **kw)
    return post_entry(db, e, kw.get("user_id"), allow_closing=allow_closing)


def reverse_entry(db: Session, entry: JournalEntry, d: date | None = None, reason: str = "", user_id=None) -> JournalEntry:
    if entry.state != "posted":
        raise BusinessError("Solo se pueden revertir asientos contabilizados")
    if entry.reversed_entry_id:
        raise BusinessError("El asiento ya fue revertido")
    d = d or entry.date
    lines = [dict(account_id=l.account_id, partner_id=l.partner_id, cost_center_id=l.cost_center_id,
                  description=f"Reversión: {l.description or ''}", debit=l.credit, credit=l.debit,
                  currency_code=l.currency_code, amount_currency=-D(l.amount_currency)) for l in entry.lines]
    rev = build_entry(db, entry.company_id, date_=d, description=f"Reversión de {entry.number}. {reason}".strip(),
                      lines=lines, journal_id=entry.journal_id, reference=entry.number, currency_code="NIO",
                      exchange_rate=1, branch_id=entry.branch_id, origin="reversal", origin_model="JournalEntry",
                      origin_id=entry.id, is_demo=entry.is_demo, user_id=user_id)
    rev.reversal_of_id = entry.id
    post_entry(db, rev, user_id)
    entry.reversed_entry_id = rev.id
    db.flush()
    return rev


def cancel_draft(db: Session, entry: JournalEntry):
    if entry.state != "draft":
        raise BusinessError("Solo se pueden anular asientos en borrador; para asientos contabilizados use Revertir")
    entry.state = "cancelled"
    db.flush()
