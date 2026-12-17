"""Cierre de períodos y ejercicios, traslado de resultados y diferencial cambiario."""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.errors import BusinessError
from ..core.money import ZERO, D, money
from ..models import Account, FiscalYear, JournalEntry, JournalLine, Period
from . import ledger, reports
from .setup import setting_account


def close_period(db: Session, period: Period, check_drafts=True):
    if period.state == "closed":
        raise BusinessError("El período ya está cerrado")
    if check_drafts:
        n = db.scalar(select(JournalEntry.id).where(JournalEntry.company_id == period.company_id, JournalEntry.state == "draft",
                                                    JournalEntry.date >= period.date_start, JournalEntry.date <= period.date_end).limit(1))
        if n:
            raise BusinessError("Existen asientos en borrador en el período; contabilícelos o anúlelos antes de cerrar")
    period.state = "closed"
    db.flush()
    audit.log(db, "close", "Period", period.id, f"Cierre del período {period.month:02d}/{period.fiscal_year.year}", company_id=period.company_id)


def reopen_period(db: Session, period: Period):
    if period.fiscal_year.state == "closed":
        raise BusinessError("El ejercicio está cerrado; reabra primero el ejercicio")
    period.state = "open"
    db.flush()
    audit.log(db, "reopen", "Period", period.id, f"Reapertura del período {period.month:02d}/{period.fiscal_year.year}", company_id=period.company_id)


def close_fiscal_year(db: Session, company, fy: FiscalYear, user_id=None):
    """1) Asiento de cierre (31/12): salda ingresos, costos y gastos contra 'Resultado del Período'.
    2) Asiento de apertura (01/01 siguiente): traslada el resultado a 'Resultados Acumulados'.
    3) Cierra todos los períodos y el ejercicio."""
    if fy.state == "closed":
        raise BusinessError("El ejercicio ya está cerrado")
    prev_open = db.scalar(select(FiscalYear).where(FiscalYear.company_id == company.id, FiscalYear.year < fy.year,
                                                   FiscalYear.state == "open"))
    if prev_open:
        raise BusinessError(f"Debe cerrar primero el ejercicio {prev_open.year}")
    drafts = db.scalar(select(JournalEntry.id).where(JournalEntry.company_id == company.id, JournalEntry.state == "draft",
                                                     JournalEntry.date >= fy.date_start, JournalEntry.date <= fy.date_end).limit(1))
    if drafts:
        raise BusinessError("Existen asientos en borrador en el ejercicio")
    for p in fy.periods:  # permitir el asiento de cierre aunque los meses estén cerrados
        p.state = "open"
    db.flush()
    accs = {a.id: a for a in db.scalars(select(Account).where(Account.company_id == company.id))}
    b = reports.balances(db, company.id, date_from=fy.date_start, date_to=fy.date_end)
    result_acc = setting_account(db, company, "current_year_result")
    retained = setting_account(db, company, "retained_earnings")
    lines, net = [], ZERO
    for aid, (dr, cr) in sorted(b.items(), key=lambda x: accs[x[0]].code):
        a = accs[aid]
        if a.account_class not in ("income", "expense"):
            continue
        bal = dr - cr
        if bal == 0:
            continue
        lines.append({"account_id": aid, "debit": -bal if bal < 0 else 0, "credit": bal if bal > 0 else 0,
                      "description": f"Cierre {a.code}"})
        net += bal
    entry = None
    if lines:
        # net > 0 => pérdida (débitos mayores): se carga a resultado del período
        lines.append({"account_id": result_acc.id, "debit": net if net > 0 else 0, "credit": -net if net < 0 else 0,
                      "description": "Resultado del ejercicio"})
        entry = ledger.create_and_post(db, company.id, date_=fy.date_end, description=f"Cierre del ejercicio {fy.year}",
                                       lines=lines, journal_type="closing", origin="closing", is_closing=True, user_id=user_id,
                                       is_demo=company.is_demo)
        fy.closing_entry_id = entry.id
    # traslado a resultados acumulados
    res_bal = reports.balances(db, company.id, date_to=fy.date_end).get(result_acc.id, (ZERO, ZERO))
    res = res_bal[0] - res_bal[1]
    nxt = ledger.ensure_fiscal_year(db, company.id, fy.year + 1)
    opening = None
    if res != 0:
        opening = ledger.create_and_post(
            db, company.id, date_=nxt.date_start, description=f"Traslado del resultado {fy.year} a Resultados Acumulados",
            lines=[{"account_id": result_acc.id, "debit": -res if res < 0 else 0, "credit": res if res > 0 else 0},
                   {"account_id": retained.id, "debit": res if res > 0 else 0, "credit": -res if res < 0 else 0}],
            journal_type="opening", origin="opening", user_id=user_id, is_demo=company.is_demo)
        fy.opening_entry_id = opening.id
    for p in fy.periods:
        p.state = "closed"
    fy.state = "closed"
    db.flush()
    audit.log(db, "close", "FiscalYear", fy.id, f"Cierre del ejercicio {fy.year}; resultado {-net:,.2f}", company_id=company.id)
    return {"closing_entry": entry.number if entry else None, "transfer_entry": opening.number if opening else None,
            "net_result": money(-net)}


def reopen_fiscal_year(db: Session, company, fy: FiscalYear, user_id=None):
    if fy.state != "closed":
        raise BusinessError("El ejercicio no está cerrado")
    later = db.scalar(select(FiscalYear).where(FiscalYear.company_id == company.id, FiscalYear.year > fy.year, FiscalYear.state == "closed"))
    if later:
        raise BusinessError(f"Reabra primero el ejercicio {later.year}")
    fy.state = "open"
    for p in fy.periods:
        p.state = "open"
    db.flush()
    for eid in (fy.opening_entry_id, fy.closing_entry_id):
        if eid:
            e = db.get(JournalEntry, eid)
            if e and e.state == "posted" and not e.reversed_entry_id:
                rev = ledger.reverse_entry(db, e, e.date, "Reapertura del ejercicio", user_id)
                rev.is_closing = e.is_closing
    fy.closing_entry_id = fy.opening_entry_id = None
    db.flush()
    audit.log(db, "reopen", "FiscalYear", fy.id, f"Reapertura del ejercicio {fy.year}", company_id=company.id)


def fx_revaluation(db: Session, company, as_of: date, user_id=None, preview=False):
    """Diferencial cambiario no realizado: actualiza al tipo de cambio de cierre los saldos en moneda extranjera
    de cuentas monetarias (efectivo, CxC, CxP) y genera el asiento contra ganancia/pérdida cambiaria."""
    from sqlalchemy import func

    q = select(JournalLine.account_id, JournalLine.currency_code, JournalLine.partner_id,
               func.sum(JournalLine.amount_currency), func.sum(JournalLine.debit - JournalLine.credit)) \
        .where(JournalLine.company_id == company.id, JournalLine.posted.is_(True), JournalLine.date <= as_of,
               JournalLine.currency_code != "NIO") \
        .group_by(JournalLine.account_id, JournalLine.currency_code, JournalLine.partner_id)
    accs = {a.id: a for a in db.scalars(select(Account).where(Account.company_id == company.id))}
    monetary = {"asset_cash", "asset_receivable", "liability_payable", "asset_current", "liability_current"}
    gain_acc = setting_account(db, company, "fx_gain")
    loss_acc = setting_account(db, company, "fx_loss")
    lines, detail, net = [], [], ZERO
    for aid, cur, pid, amt_cur, bal_nio in db.execute(q):
        if accs[aid].account_type not in monetary:
            continue
        rate = ledger.get_rate(db, company.id, cur, as_of)
        target = money(D(amt_cur) * rate)
        diff = money(target - D(bal_nio))
        if diff == 0:
            continue
        detail.append({"account": f"{accs[aid].code} {accs[aid].name}", "currency_code": cur, "balance_currency": money(amt_cur),
                       "balance_nio": money(bal_nio), "rate": rate, "revalued": target, "difference": diff})
        lines.append({"account_id": aid, "partner_id": pid, "currency_code": cur, "amount_currency": 0,
                      "debit": diff if diff > 0 else 0, "credit": -diff if diff < 0 else 0, "description": f"Revaluación {cur} al {as_of}"})
        net += diff
    result = {"as_of": as_of, "detail": detail, "net": money(net), "entry": None}
    if preview or not lines:
        return result
    if net > 0:
        lines.append({"account_id": gain_acc.id, "credit": net, "description": "Ganancia cambiaria no realizada"})
    else:
        lines.append({"account_id": loss_acc.id, "debit": -net, "description": "Pérdida cambiaria no realizada"})
    e = ledger.create_and_post(db, company.id, date_=as_of, description=f"Diferencial cambiario al {as_of}", lines=lines,
                               journal_type="fx", origin="fx_revaluation", user_id=user_id, is_demo=company.is_demo)
    result["entry"] = e.number
    return result
