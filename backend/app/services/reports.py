"""Reportes financieros calculados en tiempo real a partir de los asientos contabilizados."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..core.money import ZERO, D, money
from ..models import ACCOUNT_TYPES, Account, BankAccount, Invoice, Journal, JournalEntry, JournalLine, Partner


def _accounts(db: Session, cid: int) -> dict[int, Account]:
    return {a.id: a for a in db.scalars(select(Account).where(Account.company_id == cid))}


def _line_filter(cid, date_from=None, date_to=None, branch_id=None, cost_center_id=None, exclude_closing=False, partner_id=None):
    conds = [JournalLine.company_id == cid, JournalLine.posted.is_(True)]
    if date_from:
        conds.append(JournalLine.date >= date_from)
    if date_to:
        conds.append(JournalLine.date <= date_to)
    if cost_center_id:
        conds.append(JournalLine.cost_center_id == cost_center_id)
    if partner_id:
        conds.append(JournalLine.partner_id == partner_id)
    if branch_id or exclude_closing:
        sub = select(JournalEntry.id).where(JournalEntry.company_id == cid)
        if branch_id:
            sub = sub.where(JournalEntry.branch_id == branch_id)
        if exclude_closing:
            sub = sub.where(JournalEntry.is_closing.is_(False))
        conds.append(JournalLine.entry_id.in_(sub))
    return and_(*conds)


def balances(db: Session, cid: int, **flt) -> dict[int, tuple[Decimal, Decimal]]:
    q = select(JournalLine.account_id, func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0)) \
        .where(_line_filter(cid, **flt)).group_by(JournalLine.account_id)
    return {aid: (money(dr), money(cr)) for aid, dr, cr in db.execute(q)}


def _rollup(accounts: dict[int, Account], values: dict[int, dict[str, Decimal]], keys: list[str]):
    """Suma los valores de cuentas de detalle hacia sus cuentas padre."""
    total = {aid: {k: ZERO for k in keys} for aid in accounts}
    for aid, vals in values.items():
        cur = accounts.get(aid)
        while cur is not None:
            for k in keys:
                total[cur.id][k] += vals.get(k, ZERO)
            cur = accounts.get(cur.parent_id) if cur.parent_id else None
    return total


def _sort_key(a: Account):
    return (a.code.ljust(8, "0"), len(a.code))


# ------------------------------------------------------------------ balanza de comprobación
def trial_balance(db: Session, cid: int, date_from: date, date_to: date, level: int = 4, branch_id=None,
                  cost_center_id=None, hide_zero=True):
    accs = _accounts(db, cid)
    opening = balances(db, cid, date_to=date_from - timedelta(days=1), branch_id=branch_id, cost_center_id=cost_center_id)
    period = balances(db, cid, date_from=date_from, date_to=date_to, branch_id=branch_id, cost_center_id=cost_center_id)
    vals = {}
    for aid in set(opening) | set(period):
        o = opening.get(aid, (ZERO, ZERO))
        p = period.get(aid, (ZERO, ZERO))
        vals[aid] = {"opening": o[0] - o[1], "debit": p[0], "credit": p[1]}
    rolled = _rollup(accs, vals, ["opening", "debit", "credit"])
    rows = []
    for a in sorted(accs.values(), key=_sort_key):
        if a.level > level and not (level >= 4):
            continue
        v = rolled[a.id]
        closing = v["opening"] + v["debit"] - v["credit"]
        if hide_zero and v["opening"] == 0 and v["debit"] == 0 and v["credit"] == 0:
            continue
        rows.append({"account_id": a.id, "code": a.code, "name": a.name, "level": a.level, "is_group": a.is_group,
                     "nature": a.nature, "opening_debit": max(v["opening"], ZERO), "opening_credit": max(-v["opening"], ZERO),
                     "debit": v["debit"], "credit": v["credit"],
                     "closing_debit": max(closing, ZERO), "closing_credit": max(-closing, ZERO)})
    detail = [r for r in rows if not r["is_group"]]
    totals = {k: money(sum((r[k] for r in detail), ZERO)) for k in
              ("opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit")}
    totals["balanced"] = totals["debit"] == totals["credit"] and totals["closing_debit"] == totals["closing_credit"]
    return {"date_from": date_from, "date_to": date_to, "rows": rows, "totals": totals}


# ------------------------------------------------------------------ libro mayor
def general_ledger(db: Session, cid: int, date_from: date, date_to: date, account_ids: list[int] | None = None,
                   partner_id=None, branch_id=None, cost_center_id=None):
    accs = _accounts(db, cid)
    targets = [accs[i] for i in account_ids if i in accs] if account_ids else None
    if targets:  # una cuenta de grupo incluye todas sus subcuentas
        ids = set()
        for t in targets:
            for a in accs.values():
                if not a.is_group and a.code.startswith(t.code):
                    ids.add(a.id)
    else:
        ids = None
    opening = balances(db, cid, date_to=date_from - timedelta(days=1), partner_id=partner_id, branch_id=branch_id, cost_center_id=cost_center_id)
    q = select(JournalLine, JournalEntry).join(JournalEntry, JournalEntry.id == JournalLine.entry_id) \
        .where(_line_filter(cid, date_from=date_from, date_to=date_to, partner_id=partner_id, branch_id=branch_id, cost_center_id=cost_center_id)) \
        .order_by(JournalLine.date, JournalEntry.number, JournalLine.sequence)
    if ids is not None:
        q = q.where(JournalLine.account_id.in_(ids))
    partners = {p.id: p.name for p in db.scalars(select(Partner).where(Partner.company_id == cid))}
    by_acc = defaultdict(list)
    for line, entry in db.execute(q):
        by_acc[line.account_id].append((line, entry))
    result = []
    acc_ids = ids if ids is not None else set(by_acc) | {k for k, v in opening.items() if v[0] != v[1]}
    for aid in sorted(acc_ids, key=lambda i: _sort_key(accs[i])):
        a = accs[aid]
        o = opening.get(aid, (ZERO, ZERO))
        bal = o[0] - o[1]
        lines, tdr, tcr = [], ZERO, ZERO
        for line, entry in by_acc.get(aid, []):
            bal += D(line.debit) - D(line.credit)
            tdr += D(line.debit)
            tcr += D(line.credit)
            lines.append({"date": line.date, "entry_id": entry.id, "number": entry.number, "description": line.description or entry.description,
                          "reference": entry.reference, "partner": partners.get(line.partner_id), "debit": line.debit, "credit": line.credit,
                          "currency_code": line.currency_code, "amount_currency": line.amount_currency, "balance": money(bal)})
        if not lines and o[0] == o[1]:
            continue
        result.append({"account_id": aid, "code": a.code, "name": a.name, "opening": money(o[0] - o[1]), "debit": money(tdr),
                       "credit": money(tcr), "closing": money(bal), "lines": lines})
    return {"date_from": date_from, "date_to": date_to, "accounts": result}


# ------------------------------------------------------------------ libro diario
def journal_book(db: Session, cid: int, date_from: date, date_to: date, journal_id=None, branch_id=None):
    q = select(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.state == "posted",
                                   JournalEntry.date >= date_from, JournalEntry.date <= date_to)
    if journal_id:
        q = q.where(JournalEntry.journal_id == journal_id)
    if branch_id:
        q = q.where(JournalEntry.branch_id == branch_id)
    accs = _accounts(db, cid)
    journals = {j.id: j.name for j in db.scalars(select(Journal).where(Journal.company_id == cid))}
    entries, tdr, tcr = [], ZERO, ZERO
    for e in db.scalars(q.order_by(JournalEntry.date, JournalEntry.number)):
        tdr += D(e.total_debit)
        tcr += D(e.total_credit)
        entries.append({"id": e.id, "number": e.number, "date": e.date, "journal": journals.get(e.journal_id), "description": e.description,
                        "reference": e.reference, "total": e.total_debit,
                        "lines": [{"code": accs[l.account_id].code, "account": accs[l.account_id].name, "description": l.description,
                                   "debit": l.debit, "credit": l.credit} for l in e.lines]})
    return {"date_from": date_from, "date_to": date_to, "entries": entries, "total_debit": money(tdr), "total_credit": money(tcr)}


# ------------------------------------------------------------------ estados financieros
def _section_rows(accs, rolled, root_filter, sign, key="balance", max_level=4):
    rows = []
    for a in sorted(accs.values(), key=_sort_key):
        if not root_filter(a) or a.level > max_level:
            continue
        amt = money(rolled[a.id][key] * sign)
        if amt == 0:
            continue
        rows.append({"account_id": a.id, "code": a.code, "name": a.name, "level": a.level, "is_group": a.is_group, "amount": amt})
    return rows


def balance_sheet(db: Session, cid: int, as_of: date, branch_id=None, max_level=4):
    accs = _accounts(db, cid)
    b = balances(db, cid, date_to=as_of, branch_id=branch_id)
    vals = {aid: {"balance": dr - cr} for aid, (dr, cr) in b.items()}
    rolled = _rollup(accs, vals, ["balance"])
    # Resultado del ejercicio no cerrado = saldo acumulado de cuentas de resultados
    pnl = sum((v["balance"] for aid, v in vals.items() if accs[aid].account_class in ("income", "expense")), ZERO)
    current_result = money(-pnl)
    assets = _section_rows(accs, rolled, lambda a: a.account_class == "asset", 1, max_level=max_level)
    liabilities = _section_rows(accs, rolled, lambda a: a.account_class == "liability", -1, max_level=max_level)
    equity = _section_rows(accs, rolled, lambda a: a.account_class == "equity", -1, max_level=max_level)
    total_assets = money(sum((v["balance"] for aid, v in vals.items() if accs[aid].account_class == "asset"), ZERO))
    total_liab = money(-sum((v["balance"] for aid, v in vals.items() if accs[aid].account_class == "liability"), ZERO))
    total_equity = money(-sum((v["balance"] for aid, v in vals.items() if accs[aid].account_class == "equity"), ZERO) + current_result)
    if current_result != 0:
        equity.append({"account_id": None, "code": "", "name": "Resultado del ejercicio (no cerrado)", "level": 4, "is_group": False,
                       "amount": current_result})
    return {"as_of": as_of, "assets": assets, "liabilities": liabilities, "equity": equity,
            "total_assets": total_assets, "total_liabilities": total_liab, "total_equity": total_equity,
            "total_liabilities_equity": money(total_liab + total_equity), "current_result": current_result,
            "balanced": total_assets == money(total_liab + total_equity)}


def income_statement(db: Session, cid: int, date_from: date, date_to: date, branch_id=None, cost_center_id=None, max_level=4):
    accs = _accounts(db, cid)
    b = balances(db, cid, date_from=date_from, date_to=date_to, branch_id=branch_id, cost_center_id=cost_center_id, exclude_closing=True)
    vals = {aid: {"balance": dr - cr} for aid, (dr, cr) in b.items() if accs[aid].account_class in ("income", "expense")}

    def tot(types):
        return money(sum((v["balance"] for aid, v in vals.items() if accs[aid].account_type in types), ZERO))

    sales = -tot({"income"})
    discounts = tot({"income_contra"})
    net_sales = sales - discounts
    cost = tot({"cost_of_revenue"})
    gross = net_sales - cost
    opex = tot({"expense", "expense_depreciation"})
    operating = gross - opex
    other_income = -tot({"income_other"})
    other_exp = tot({"expense_other"})
    before_tax = operating + other_income - other_exp
    income_tax = tot({"expense_income_tax"})
    result = before_tax - income_tax

    def sec(types, sign):
        sv = {aid: v for aid, v in vals.items() if accs[aid].account_type in types}
        return _section_rows(accs, _rollup(accs, sv, ["balance"]), lambda a: True, sign, max_level=max_level)

    return {"date_from": date_from, "date_to": date_to,
            "sections": [
                {"key": "income", "title": "Ingresos por ventas", "rows": sec({"income", "income_contra"}, -1), "total": money(net_sales)},
                {"key": "cost", "title": "Costo de ventas", "rows": sec({"cost_of_revenue"}, 1), "total": cost},
                {"key": "opex", "title": "Gastos de operación", "rows": sec({"expense", "expense_depreciation"}, 1), "total": opex},
                {"key": "other_income", "title": "Otros ingresos", "rows": sec({"income_other"}, -1), "total": money(other_income)},
                {"key": "other_expense", "title": "Otros gastos", "rows": sec({"expense_other"}, 1), "total": other_exp},
                {"key": "income_tax", "title": "Impuesto sobre la renta", "rows": sec({"expense_income_tax"}, 1), "total": income_tax},
            ],
            "result_before_tax": money(before_tax), "income_tax": income_tax,
            "sales": money(sales), "discounts": discounts, "net_sales": money(net_sales), "gross_profit": money(gross),
            "operating_income": money(operating), "net_income": money(result),
            "gross_margin": float(gross / net_sales * 100) if net_sales else 0.0,
            "net_margin": float(result / net_sales * 100) if net_sales else 0.0}


CF_OPERATING = {"asset_receivable", "asset_current", "asset_inventory", "liability_payable", "liability_credit_card",
                "liability_current", "income", "income_contra", "income_other", "cost_of_revenue", "expense",
                "expense_depreciation", "expense_other", "expense_income_tax", "equity_current_year"}
CF_INVESTING = {"asset_fixed", "asset_noncurrent", "asset_contra"}
CF_FINANCING = {"equity", "liability_noncurrent"}


def cash_flow(db: Session, cid: int, date_from: date, date_to: date, branch_id=None):
    """Método directo: cada movimiento de efectivo se clasifica según las contrapartidas del asiento.
    Préstamos (213) y capital se consideran financiamiento; activos fijos y no corrientes, inversión."""
    accs = _accounts(db, cid)
    cash_ids = {a.id for a in accs.values() if a.account_type == "asset_cash" and not a.is_group}
    flt = dict(date_from=date_from, date_to=date_to, branch_id=branch_id)
    q = select(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.state == "posted",
                                   JournalEntry.date >= date_from, JournalEntry.date <= date_to,
                                   JournalEntry.is_closing.is_(False))
    if branch_id:
        q = q.where(JournalEntry.branch_id == branch_id)
    buckets = {"operating": defaultdict(lambda: ZERO), "investing": defaultdict(lambda: ZERO), "financing": defaultdict(lambda: ZERO)}
    # Pagos de facturas de activos fijos se clasifican como inversión
    from ..models import InvoiceLine, Payment, PaymentAllocation
    fixed_ids = [a.id for a in accs.values() if a.account_type in ("asset_fixed", "asset_noncurrent")]
    asset_pay_entries = set(db.scalars(select(Payment.entry_id).join(PaymentAllocation).join(InvoiceLine, InvoiceLine.invoice_id == PaymentAllocation.invoice_id)
                                       .where(Payment.company_id == cid, InvoiceLine.account_id.in_(fixed_ids))))
    for e in db.scalars(q):
        cash_net = sum((D(l.debit) - D(l.credit) for l in e.lines if l.account_id in cash_ids), ZERO)
        others = [l for l in e.lines if l.account_id not in cash_ids]
        if cash_net == 0 or not others:
            continue  # sin efecto en efectivo o transferencia entre cuentas de efectivo
        weight_total = sum((D(l.credit) - D(l.debit) for l in others), ZERO)
        if weight_total == 0:
            continue
        for l in others:
            a = accs[l.account_id]
            share = money(cash_net * (D(l.credit) - D(l.debit)) / weight_total)
            if a.account_type in CF_INVESTING or (e.id in asset_pay_entries and a.account_type == "liability_payable"):
                cat = "investing"
                if a.account_type == "liability_payable":
                    buckets[cat]["Adquisición de propiedad, planta y equipo"] += share
                    continue
            elif a.account_type in CF_FINANCING or a.code.startswith("213") or a.code.startswith("214050"):
                cat = "financing"
            else:
                cat = "operating"
            parent = accs.get(a.parent_id)
            label = f"{parent.code} {parent.name}" if parent else a.name
            buckets[cat][label] += share
    o = balances(db, cid, date_to=date_from - timedelta(days=1), branch_id=branch_id)
    c = balances(db, cid, date_to=date_to, branch_id=branch_id)
    opening = money(sum((o[i][0] - o[i][1] for i in cash_ids if i in o), ZERO))
    closing = money(sum((c[i][0] - c[i][1] for i in cash_ids if i in c), ZERO))
    sections = []
    net = ZERO
    for key, title in (("operating", "Actividades de operación"), ("investing", "Actividades de inversión"), ("financing", "Actividades de financiamiento")):
        rows = [{"name": k, "amount": money(v)} for k, v in sorted(buckets[key].items()) if money(v) != 0]
        t = money(sum((r["amount"] for r in rows), ZERO))
        net += t
        sections.append({"key": key, "title": title, "rows": rows, "total": t})
    diff = money(closing - opening - net)
    return {"date_from": date_from, "date_to": date_to, "sections": sections, "net_change": money(net),
            "opening_cash": opening, "closing_cash": closing, "unexplained_difference": diff}


# ------------------------------------------------------------------ CxC / CxP
def aging(db: Session, cid: int, kind: str, as_of: date):
    types = ("out_invoice", "out_refund", "out_debit") if kind == "receivable" else ("in_invoice", "in_refund", "in_debit")
    q = select(Invoice).where(Invoice.company_id == cid, Invoice.state == "posted", Invoice.move_type.in_(types),
                              Invoice.amount_residual != 0, Invoice.date <= as_of)
    buckets = ["current", "d1_30", "d31_60", "d61_90", "d90_plus"]
    partners: dict[int, dict] = {}
    docs = []
    for inv in db.scalars(q):
        sign = -1 if inv.move_type.endswith("refund") else 1
        amt = money(D(inv.amount_residual) * D(inv.exchange_rate) * sign)
        days = (as_of - inv.due_date).days
        b = "current" if days <= 0 else "d1_30" if days <= 30 else "d31_60" if days <= 60 else "d61_90" if days <= 90 else "d90_plus"
        p = partners.setdefault(inv.partner_id, {"partner_id": inv.partner_id, "partner": inv.partner.name, **{k: ZERO for k in buckets}, "total": ZERO})
        p[b] += amt
        p["total"] += amt
        docs.append({"invoice_id": inv.id, "number": inv.number, "partner": inv.partner.name, "date": inv.date, "due_date": inv.due_date,
                     "days_overdue": max(days, 0), "currency_code": inv.currency_code, "residual": inv.amount_residual, "residual_nio": amt, "bucket": b})
    rows = sorted(partners.values(), key=lambda r: -r["total"])
    totals = {k: money(sum((r[k] for r in rows), ZERO)) for k in buckets + ["total"]}
    return {"as_of": as_of, "kind": kind, "rows": rows, "totals": totals, "documents": sorted(docs, key=lambda d: d["due_date"])}


def partner_statement(db: Session, cid: int, partner_id: int, date_from: date, date_to: date):
    accs = [a.id for a in db.scalars(select(Account).where(Account.company_id == cid, Account.account_type.in_(("asset_receivable", "liability_payable"))))]
    return general_ledger(db, cid, date_from, date_to, account_ids=accs, partner_id=partner_id)


# ------------------------------------------------------------------ panel
def monthly_pnl(db: Session, cid: int, date_from: date, date_to: date):
    accs = _accounts(db, cid)
    month = func.strftime("%Y-%m", JournalLine.date) if db.bind.dialect.name == "sqlite" else func.to_char(JournalLine.date, "YYYY-MM")
    q = select(month, JournalLine.account_id, func.sum(JournalLine.debit - JournalLine.credit)) \
        .where(_line_filter(cid, date_from=date_from, date_to=date_to, exclude_closing=True)).group_by(month, JournalLine.account_id)
    series = defaultdict(lambda: {"income": ZERO, "expense": ZERO})
    for m, aid, bal in db.execute(q):
        a = accs[aid]
        if a.account_class == "income":
            series[m]["income"] += -D(bal)
        elif a.account_class == "expense":
            series[m]["expense"] += D(bal)
    out = []
    d = date(date_from.year, date_from.month, 1)
    while d <= date_to:
        k = d.strftime("%Y-%m")
        inc, exp = money(series[k]["income"]), money(series[k]["expense"])
        out.append({"month": k, "income": inc, "expense": exp, "result": money(inc - exp)})
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def dashboard(db: Session, cid: int, as_of: date):
    accs = _accounts(db, cid)
    b = balances(db, cid, date_to=as_of)

    def tot(pred):
        return money(sum((dr - cr for aid, (dr, cr) in b.items() if pred(accs[aid])), ZERO))

    year_start = date(as_of.year, 1, 1)
    pnl = income_statement(db, cid, year_start, as_of)
    cash = tot(lambda a: a.account_type == "asset_cash")
    receivable = tot(lambda a: a.account_type == "asset_receivable")
    payable = -tot(lambda a: a.account_type == "liability_payable")
    current_assets = tot(lambda a: a.account_class == "asset" and a.code.startswith("11"))
    current_liab = -tot(lambda a: a.account_class == "liability" and a.code.startswith("21"))
    m12, y12 = as_of.month - 11, as_of.year
    if m12 <= 0:
        m12, y12 = m12 + 12, y12 - 1
    start12 = date(y12, m12, 1)
    banks = []
    for ba in db.scalars(select(BankAccount).where(BankAccount.company_id == cid, BankAccount.active.is_(True))):
        dr, cr = b.get(ba.account_id, (ZERO, ZERO))
        cur_q = select(func.coalesce(func.sum(JournalLine.amount_currency), 0)).where(
            _line_filter(cid, date_to=as_of), JournalLine.account_id == ba.account_id)
        banks.append({"id": ba.id, "name": ba.name, "currency_code": ba.currency_code, "balance_nio": money(dr - cr),
                      "balance_currency": money(db.scalar(cur_q)) if ba.currency_code != "NIO" else money(dr - cr)})
    ar = aging(db, cid, "receivable", as_of)
    ap = aging(db, cid, "payable", as_of)
    top = sorted(ar["rows"], key=lambda r: -r["total"])[:5]
    expense_mix = defaultdict(lambda: ZERO)
    for aid, (dr, cr) in balances(db, cid, date_from=year_start, date_to=as_of, exclude_closing=True).items():
        a = accs[aid]
        if a.account_class == "expense":
            grp = accs.get(accs[a.parent_id].parent_id) if a.parent_id and accs[a.parent_id].parent_id else accs.get(a.parent_id)
            expense_mix[grp.name if grp else a.name] += dr - cr
    drafts = db.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.state == "draft"))
    return {
        "as_of": as_of,
        "kpis": {"cash": cash, "receivable": receivable, "payable": payable, "revenue_ytd": pnl["net_sales"],
                 "gross_profit_ytd": pnl["gross_profit"], "net_income_ytd": pnl["net_income"], "gross_margin": pnl["gross_margin"],
                 "net_margin": pnl["net_margin"], "current_ratio": float(current_assets / current_liab) if current_liab else None,
                 "working_capital": money(current_assets - current_liab), "overdue_receivable": money(ar["totals"]["total"] - ar["totals"]["current"]),
                 "overdue_payable": money(ap["totals"]["total"] - ap["totals"]["current"]), "draft_entries": drafts},
        "monthly": monthly_pnl(db, cid, start12, as_of),
        "banks": banks,
        "aging_receivable": ar["totals"], "aging_payable": ap["totals"],
        "top_customers": [{"partner": r["partner"], "total": r["total"]} for r in top],
        "expense_mix": [{"name": k, "amount": money(v)} for k, v in sorted(expense_mix.items(), key=lambda x: -x[1]) if money(v) != 0],
    }


def account_type_label(t: str) -> str:
    return ACCOUNT_TYPES.get(t, (t,))[0]
