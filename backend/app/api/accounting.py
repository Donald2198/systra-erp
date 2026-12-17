"""Catálogo, diarios, centros de costo, asientos, períodos, monedas e impuestos."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import (ACCOUNT_TYPES, Account, CostCenter, ExchangeRate, FiscalYear, Journal, JournalEntry, JournalLine,
                      Partner, Period, Tax)
from ..services import catalog, closing, ledger
from .common import parse_date, to_dict, xlsx_response

from ..services.notify import notify, users_with

_MES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

router = APIRouter(tags=["Contabilidad"])


def _get(ctx: Ctx, model, oid, label):
    obj = ctx.db.get(model, oid)
    if not obj or getattr(obj, "company_id", ctx.company_id) != ctx.company_id:
        raise NotFound(label)
    return obj


# ------------------------------------------------------------------ catálogo de cuentas
@router.get("/account-types")
def account_types():
    return [{"code": k, "name": v[0], "class": v[1], "nature": v[2]} for k, v in ACCOUNT_TYPES.items()]


@router.get("/accounts")
def list_accounts(q: str | None = None, postable: bool | None = None, account_type: str | None = None,
                  account_class: str | None = None, active: bool | None = None, ctx: Ctx = Depends(require("accounts.read"))):
    s = select(Account).where(Account.company_id == ctx.company_id)
    if q:
        s = s.where(or_(Account.code.like(f"{q}%"), Account.name.ilike(f"%{q}%")))
    if postable is not None:
        s = s.where(Account.is_group.is_(not postable))
    if account_type:
        s = s.where(Account.account_type.in_(account_type.split(",")))
    if account_class:
        s = s.where(Account.account_class == account_class)
    if active is not None:
        s = s.where(Account.active.is_(active))
    accs = ctx.db.scalars(s).all()
    used = {aid for (aid,) in ctx.db.execute(select(JournalLine.account_id).where(JournalLine.company_id == ctx.company_id).distinct())}
    accs.sort(key=lambda a: (a.code.ljust(8, "0"), len(a.code)))
    return [to_dict(a, type_label=ACCOUNT_TYPES[a.account_type][0], has_moves=a.id in used) for a in accs]


class AccountIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2, max_length=200)
    account_type: str
    currency_code: str | None = None
    active: bool = True
    notes: str | None = None
    reconcile: bool | None = None


def _apply_account(ctx: Ctx, a: Account, data: AccountIn, creating: bool):
    if data.account_type not in ACCOUNT_TYPES:
        raise BusinessError("Tipo de cuenta inválido")
    code = data.code.strip()
    if not code.isdigit():
        raise BusinessError("El código debe ser numérico")
    if creating or code != a.code:
        if ctx.db.scalar(select(Account).where(Account.company_id == ctx.company_id, Account.code == code)):
            raise BusinessError(f"Ya existe la cuenta {code}")
    parent_code = catalog.parent_code_of(code)
    parent = ctx.db.scalar(select(Account).where(Account.company_id == ctx.company_id, Account.code == parent_code)) if parent_code else None
    if parent_code and not parent:
        raise BusinessError(f"No existe la cuenta padre {parent_code}; créela primero")
    if parent and not parent.is_group:
        raise BusinessError(f"La cuenta padre {parent.code} es de detalle")
    if not creating and code != a.code and a.id in {x for (x,) in ctx.db.execute(select(JournalLine.account_id).where(JournalLine.account_id == a.id).limit(1))}:
        raise BusinessError("No se puede cambiar el código de una cuenta con movimientos")
    cls, nature = ACCOUNT_TYPES[data.account_type][1], ACCOUNT_TYPES[data.account_type][2]
    a.code, a.name, a.account_type, a.account_class, a.nature = code, data.name.strip(), data.account_type, cls, nature
    a.level = catalog.level_of(code)
    a.is_group = len(code) < 8
    a.parent_id = parent.id if parent else None
    a.currency_code = data.currency_code or None
    a.active, a.notes = data.active, data.notes
    a.reconcile = data.reconcile if data.reconcile is not None else data.account_type in ("asset_receivable", "liability_payable", "asset_cash")


@router.post("/accounts")
def create_account(data: AccountIn, ctx: Ctx = Depends(require("accounts.write"))):
    a = Account(company_id=ctx.company_id)
    _apply_account(ctx, a, data, True)
    ctx.db.add(a)
    ctx.db.commit()
    return to_dict(a)


@router.put("/accounts/{aid}")
def update_account(aid: int, data: AccountIn, ctx: Ctx = Depends(require("accounts.write"))):
    a = _get(ctx, Account, aid, "Cuenta")
    _apply_account(ctx, a, data, False)
    ctx.db.commit()
    return to_dict(a)


@router.delete("/accounts/{aid}")
def delete_account(aid: int, ctx: Ctx = Depends(require("accounts.write"))):
    a = _get(ctx, Account, aid, "Cuenta")
    if ctx.db.scalar(select(JournalLine.id).where(JournalLine.account_id == a.id).limit(1)):
        raise BusinessError("La cuenta tiene movimientos: desactívela en lugar de eliminarla")
    if ctx.db.scalar(select(Account.id).where(Account.parent_id == a.id).limit(1)):
        raise BusinessError("La cuenta tiene subcuentas")
    if ctx.db.scalar(select(Tax.id).where(Tax.account_id == a.id).limit(1)):
        raise BusinessError("La cuenta está asociada a un impuesto")
    ctx.db.delete(a)
    ctx.db.commit()
    return {"ok": True}


@router.post("/accounts/import")
def import_accounts(file: UploadFile = File(...), preview: bool = Query(True), ctx: Ctx = Depends(require("data.import"))):
    """Importa el catálogo desde Excel. Con preview=true solo analiza y devuelve inconsistencias."""
    ctx.require("accounts.write")
    parsed = catalog.parse_catalog(file.file.read())
    result = {"analysis": parsed.summary(), "issues": [i.as_dict() for i in parsed.issues],
              "accounts": [{k: a[k] for k in ("code", "name", "level", "account_type", "currency_code")} for a in parsed.accounts]}
    if not preview:
        result["result"] = catalog.load_catalog(ctx.db, ctx.company_id, parsed)
        ctx.db.commit()
    return result


@router.get("/accounts/export")
def export_accounts(ctx: Ctx = Depends(require("data.export"))):
    return xlsx_response(catalog.export_catalog(ctx.db, ctx.company_id), f"catalogo_cuentas_{date.today()}.xlsx")


# ------------------------------------------------------------------ diarios y centros de costo
@router.get("/journals")
def journals(ctx: Ctx = Depends(require("entries.read"))):
    return [to_dict(j) for j in ctx.db.scalars(select(Journal).where(Journal.company_id == ctx.company_id).order_by(Journal.id))]


@router.post("/journals")
def create_journal(data: dict, ctx: Ctx = Depends(require("settings.manage"))):
    if not data.get("code") or not data.get("name"):
        raise BusinessError("Código y nombre son obligatorios")
    j = Journal(company_id=ctx.company_id, code=data["code"].upper()[:10], name=data["name"], journal_type=data.get("journal_type", "general"))
    ctx.db.add(j)
    ctx.db.commit()
    return to_dict(j)


@router.get("/cost-centers")
def cost_centers(ctx: Ctx = Depends(require("accounts.read"))):
    return [to_dict(c) for c in ctx.db.scalars(select(CostCenter).where(CostCenter.company_id == ctx.company_id).order_by(CostCenter.code))]


@router.post("/cost-centers")
def create_cost_center(data: dict, ctx: Ctx = Depends(require("costcenters.write"))):
    if not data.get("code") or not data.get("name"):
        raise BusinessError("Código y nombre son obligatorios")
    if ctx.db.scalar(select(CostCenter).where(CostCenter.company_id == ctx.company_id, CostCenter.code == data["code"])):
        raise BusinessError("Ya existe un centro de costo con ese código")
    c = CostCenter(company_id=ctx.company_id, code=data["code"], name=data["name"], parent_id=data.get("parent_id"))
    ctx.db.add(c)
    ctx.db.commit()
    return to_dict(c)


@router.put("/cost-centers/{cid}")
def update_cost_center(cid: int, data: dict, ctx: Ctx = Depends(require("costcenters.write"))):
    c = _get(ctx, CostCenter, cid, "Centro de costo")
    for k in ("code", "name", "active", "parent_id"):
        if k in data:
            setattr(c, k, data[k])
    ctx.db.commit()
    return to_dict(c)


# ------------------------------------------------------------------ asientos
class LineIn(BaseModel):
    account_id: int
    debit: Decimal = Decimal(0)
    credit: Decimal = Decimal(0)
    partner_id: int | None = None
    cost_center_id: int | None = None
    description: str | None = None


class EntryIn(BaseModel):
    journal_id: int
    date: date
    description: str = Field(min_length=3, max_length=400)
    reference: str | None = None
    branch_id: int | None = None
    currency_code: str = "NIO"
    exchange_rate: Decimal | None = None
    lines: list[LineIn]
    post: bool = False


def entry_dict(ctx: Ctx, e: JournalEntry, with_lines=True):
    d = to_dict(e, journal=e.journal.name if e.journal else None)
    if with_lines:
        accs = {a.id: a for a in ctx.db.scalars(select(Account).where(Account.id.in_([l.account_id for l in e.lines])))}
        pids = [l.partner_id for l in e.lines if l.partner_id]
        partners = {p.id: p.name for p in ctx.db.scalars(select(Partner).where(Partner.id.in_(pids)))} if pids else {}
        d["lines"] = [to_dict(l, account_code=accs[l.account_id].code, account_name=accs[l.account_id].name,
                              partner_name=partners.get(l.partner_id)) for l in e.lines]
    return d


def _entry_lines(data: EntryIn):
    return [l.model_dump() for l in data.lines if l.debit or l.credit]


@router.get("/entries")
def list_entries(q: str | None = None, state: str | None = None, journal_id: int | None = None, origin: str | None = None,
                 date_from: date | None = None, date_to: date | None = None, account_id: int | None = None,
                 partner_id: int | None = None, min_amount: Decimal | None = None, max_amount: Decimal | None = None,
                 limit: int = Query(100, le=1000), offset: int = 0, ctx: Ctx = Depends(require("entries.read"))):
    s = select(JournalEntry).where(JournalEntry.company_id == ctx.company_id)
    if q:
        s = s.where(or_(JournalEntry.number.ilike(f"%{q}%"), JournalEntry.description.ilike(f"%{q}%"), JournalEntry.reference.ilike(f"%{q}%")))
    if state:
        s = s.where(JournalEntry.state == state)
    if journal_id:
        s = s.where(JournalEntry.journal_id == journal_id)
    if origin:
        s = s.where(JournalEntry.origin == origin)
    if date_from:
        s = s.where(JournalEntry.date >= date_from)
    if date_to:
        s = s.where(JournalEntry.date <= date_to)
    if account_id or partner_id:
        sub = select(JournalLine.entry_id)
        if account_id:
            sub = sub.where(JournalLine.account_id == account_id)
        if partner_id:
            sub = sub.where(JournalLine.partner_id == partner_id)
        s = s.where(JournalEntry.id.in_(sub))
    if ctx.branch_id:
        s = s.where(JournalEntry.branch_id == ctx.branch_id)
    if min_amount is not None:
        s = s.where(JournalEntry.total_debit >= min_amount)
    if max_amount is not None:
        s = s.where(JournalEntry.total_debit <= max_amount)
    total = ctx.db.scalar(select(func.count()).select_from(s.subquery()))
    rows = ctx.db.scalars(s.order_by(JournalEntry.date.desc(), JournalEntry.id.desc()).limit(limit).offset(offset))
    return {"total": total, "items": [entry_dict(ctx, e, False) for e in rows]}


@router.get("/entries/{eid}")
def get_entry(eid: int, ctx: Ctx = Depends(require("entries.read"))):
    return entry_dict(ctx, ctx.check_branch(_get(ctx, JournalEntry, eid, "Asiento"), "Asiento"))


@router.post("/entries")
def create_entry(data: EntryIn, ctx: Ctx = Depends(require("entries.write"))):
    if data.post:
        ctx.require("entries.post")
    e = ledger.build_entry(ctx.db, ctx.company_id, date_=data.date, description=data.description, lines=_entry_lines(data),
                           journal_id=data.journal_id, reference=data.reference, currency_code=data.currency_code,
                           exchange_rate=data.exchange_rate, branch_id=ctx.scope(data.branch_id), user_id=ctx.user.id)
    if data.post:
        ledger.post_entry(ctx.db, e, ctx.user.id)
    if e.created_by and e.created_by != ctx.user.id:
        notify(ctx.db, ctx.company_id, [e.created_by], f"{ctx.user.full_name} contabilizó su asiento {e.number}",
               e.description, f"/asientos/{e.id}", "success")
    ctx.db.commit()
    return entry_dict(ctx, e)


@router.put("/entries/{eid}")
def update_entry(eid: int, data: EntryIn, ctx: Ctx = Depends(require("entries.write"))):
    e = _get(ctx, JournalEntry, eid, "Asiento")
    if e.state != "draft" or e.origin != "manual":
        raise BusinessError("Solo se pueden editar asientos manuales en borrador")
    ctx.db.delete(e)
    ctx.db.flush()
    new = ledger.build_entry(ctx.db, ctx.company_id, date_=data.date, description=data.description, lines=_entry_lines(data),
                             journal_id=data.journal_id, reference=data.reference, currency_code=data.currency_code,
                             exchange_rate=data.exchange_rate, branch_id=ctx.scope(data.branch_id), user_id=ctx.user.id)
    if data.post:
        ctx.require("entries.post")
        ledger.post_entry(ctx.db, new, ctx.user.id)
    ctx.db.commit()
    return entry_dict(ctx, new)


@router.post("/entries/{eid}/post")
def post_entry(eid: int, ctx: Ctx = Depends(require("entries.post"))):
    e = _get(ctx, JournalEntry, eid, "Asiento")
    ledger.post_entry(ctx.db, e, ctx.user.id)
    if e.created_by and e.created_by != ctx.user.id:
        notify(ctx.db, ctx.company_id, [e.created_by], f"{ctx.user.full_name} contabilizó su asiento {e.number}",
               e.description, f"/asientos/{e.id}", "success")
    ctx.db.commit()
    return entry_dict(ctx, e)


@router.post("/entries/{eid}/reverse")
def reverse_entry(eid: int, data: dict | None = None, ctx: Ctx = Depends(require("entries.reverse"))):
    e = _get(ctx, JournalEntry, eid, "Asiento")
    if e.origin in ("invoice", "payment") :
        raise BusinessError("Este asiento proviene de una factura o pago: anule el documento de origen")
    data = data or {}
    rev = ledger.reverse_entry(ctx.db, e, parse_date(data.get("date")), data.get("reason", ""), ctx.user.id)
    ctx.db.commit()
    return entry_dict(ctx, rev)


@router.post("/entries/{eid}/cancel")
def cancel_entry(eid: int, ctx: Ctx = Depends(require("entries.write"))):
    e = _get(ctx, JournalEntry, eid, "Asiento")
    ledger.cancel_draft(ctx.db, e)
    ctx.db.commit()
    return entry_dict(ctx, e)


@router.delete("/entries/{eid}")
def delete_entry(eid: int, ctx: Ctx = Depends(require("entries.write"))):
    e = _get(ctx, JournalEntry, eid, "Asiento")
    if e.state == "posted":
        raise BusinessError("Un asiento contabilizado no se puede eliminar; utilice Revertir")
    ctx.db.delete(e)
    ctx.db.commit()
    return {"ok": True}


@router.post("/entries/import")
def import_entries(file: UploadFile = File(...), post: bool = False, ctx: Ctx = Depends(require("data.import"))):
    """Excel con columnas: Asiento | Fecha | Diario | Descripción | Cuenta | Debe | Haber | Tercero (RUC o código) | Centro de costo.
    Las filas con el mismo valor en 'Asiento' forman un asiento. Todo o nada: si un asiento falla, no se importa ninguno."""
    import io
    from datetime import datetime

    from openpyxl import load_workbook

    ctx.require("entries.write")
    if post:
        ctx.require("entries.post")
    ws = load_workbook(io.BytesIO(file.file.read()), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h or "").strip().lower() for h in rows[0]]
    need = ["asiento", "fecha", "diario", "descripción", "cuenta", "debe", "haber"]
    idx = {}
    for n in need + ["tercero", "centro de costo"]:
        alt = n.replace("ó", "o")
        idx[n] = next((i for i, h in enumerate(hdr) if h.startswith(n) or h.startswith(alt)), None)
    missing = [n for n in need if idx[n] is None]
    if missing:
        raise BusinessError(f"Faltan columnas: {', '.join(missing)}")
    accs = {a.code: a.id for a in ctx.db.scalars(select(Account).where(Account.company_id == ctx.company_id))}
    jrn = {j.code: j.id for j in ctx.db.scalars(select(Journal).where(Journal.company_id == ctx.company_id))}
    partners = {}
    for p in ctx.db.scalars(select(Partner).where(Partner.company_id == ctx.company_id)):
        partners[p.code] = p.id
        if p.ruc:
            partners[p.ruc] = p.id
    ccs = {c.code: c.id for c in ctx.db.scalars(select(CostCenter).where(CostCenter.company_id == ctx.company_id))}
    groups: dict[str, dict] = {}
    errors = []
    for n, r in enumerate(rows[1:], 2):
        if not r or r[idx["asiento"]] is None:
            continue
        key = str(r[idx["asiento"]])
        d = r[idx["fecha"]]
        d = d.date() if isinstance(d, datetime) else (date.fromisoformat(str(d)) if d else None)
        code = str(r[idx["cuenta"]]).split(".")[0].strip() if r[idx["cuenta"]] is not None else ""
        if code not in accs:
            errors.append(f"Fila {n}: cuenta {code} no existe")
            continue
        g = groups.setdefault(key, {"date": d, "journal": str(r[idx["diario"]] or "DIA").strip().upper(), "description": str(r[idx["descripción"]] or f"Asiento importado {key}"), "lines": []})
        pval = str(r[idx["tercero"]]).strip() if idx["tercero"] is not None and r[idx["tercero"]] else None
        cval = str(r[idx["centro de costo"]]).strip() if idx["centro de costo"] is not None and r[idx["centro de costo"]] else None
        if pval and pval not in partners:
            errors.append(f"Fila {n}: tercero {pval} no existe")
        if cval and cval not in ccs:
            errors.append(f"Fila {n}: centro de costo {cval} no existe")
        g["lines"].append({"account_id": accs[code], "debit": Decimal(str(r[idx["debe"]] or 0)), "credit": Decimal(str(r[idx["haber"]] or 0)),
                           "partner_id": partners.get(pval), "cost_center_id": ccs.get(cval), "description": g["description"]})
    created = []
    if not errors:
        for key, g in groups.items():
            if g["journal"] not in jrn:
                errors.append(f"Asiento {key}: diario {g['journal']} no existe")
                continue
            try:
                e = ledger.build_entry(ctx.db, ctx.company_id, date_=g["date"], description=g["description"], lines=g["lines"],
                                       journal_id=jrn[g["journal"]], reference=f"IMP-{key}", origin="import", user_id=ctx.user.id)
                if post:
                    ledger.post_entry(ctx.db, e, ctx.user.id)
                else:
                    ledger.validate_entry(ctx.db, e)
                created.append(e.id)
            except BusinessError as ex:
                errors.append(f"Asiento {key}: {ex.message}")
    if errors:
        ctx.db.rollback()
        return {"ok": False, "errors": errors, "created": 0}
    ctx.db.commit()
    return {"ok": True, "errors": [], "created": len(created)}


# ------------------------------------------------------------------ ejercicios y períodos
@router.get("/fiscal-years")
def fiscal_years(ctx: Ctx = Depends(require("entries.read"))):
    out = []
    for fy in ctx.db.scalars(select(FiscalYear).where(FiscalYear.company_id == ctx.company_id).order_by(FiscalYear.year.desc())):
        out.append(to_dict(fy, periods=[to_dict(p) for p in fy.periods]))
    return out


@router.post("/fiscal-years")
def create_fiscal_year(data: dict, ctx: Ctx = Depends(require("periods.manage"))):
    y = int(data.get("year", 0))
    if not 2000 <= y <= 2100:
        raise BusinessError("Año inválido")
    fy = ledger.ensure_fiscal_year(ctx.db, ctx.company_id, y)
    ctx.db.commit()
    return to_dict(fy)


@router.post("/periods/{pid}/close")
def close_period(pid: int, ctx: Ctx = Depends(require("periods.manage"))):
    p = _get(ctx, Period, pid, "Período")
    closing.close_period(ctx.db, p)
    notify(ctx.db, ctx.company_id, users_with(ctx.db, ctx.company_id, "entries.write", ctx.user.id),
           f"Período {_MES[p.month]} {p.date_start.year} cerrado", f"Cerrado por {ctx.user.full_name}. Ya no admite registros.", "/periodos")
    ctx.db.commit()
    return to_dict(p)


@router.post("/periods/{pid}/reopen")
def reopen_period(pid: int, ctx: Ctx = Depends(require("periods.reopen"))):
    p = _get(ctx, Period, pid, "Período")
    closing.reopen_period(ctx.db, p)
    notify(ctx.db, ctx.company_id, users_with(ctx.db, ctx.company_id, "entries.write", ctx.user.id),
           f"Período {_MES[p.month]} {p.date_start.year} reabierto", f"Reabierto por {ctx.user.full_name}.", "/periodos", "warning")
    ctx.db.commit()
    return to_dict(p)


@router.post("/fiscal-years/{fid}/close")
def close_year(fid: int, ctx: Ctx = Depends(require("periods.manage"))):
    fy = _get(ctx, FiscalYear, fid, "Ejercicio")
    r = closing.close_fiscal_year(ctx.db, ctx.company, fy, ctx.user.id)
    notify(ctx.db, ctx.company_id, users_with(ctx.db, ctx.company_id, "reports.read", ctx.user.id),
           f"Ejercicio {fy.year} cerrado", f"Cerrado por {ctx.user.full_name}. El resultado se trasladó a resultados acumulados.", "/periodos", "success")
    ctx.db.commit()
    return r


@router.post("/fiscal-years/{fid}/reopen")
def reopen_year(fid: int, ctx: Ctx = Depends(require("periods.reopen"))):
    fy = _get(ctx, FiscalYear, fid, "Ejercicio")
    closing.reopen_fiscal_year(ctx.db, ctx.company, fy, ctx.user.id)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ monedas
@router.get("/exchange-rates")
def exchange_rates(currency: str = "USD", limit: int = 100, ctx: Ctx = Depends(require("entries.read"))):
    rows = ctx.db.scalars(select(ExchangeRate).where(ExchangeRate.company_id == ctx.company_id, ExchangeRate.currency_code == currency)
                          .order_by(ExchangeRate.date.desc()).limit(limit))
    return [to_dict(r) for r in rows]


class RateIn(BaseModel):
    currency_code: str = "USD"
    date: date
    rate: Decimal = Field(gt=0)
    source: str = "BCN"


@router.post("/exchange-rates")
def set_rate(data: RateIn, ctx: Ctx = Depends(require("currency.write"))):
    r = ctx.db.scalar(select(ExchangeRate).where(ExchangeRate.company_id == ctx.company_id, ExchangeRate.currency_code == data.currency_code,
                                                 ExchangeRate.date == data.date))
    if r is None:
        r = ExchangeRate(company_id=ctx.company_id, currency_code=data.currency_code, date=data.date)
        ctx.db.add(r)
    r.rate, r.source = data.rate, data.source
    ctx.db.commit()
    return to_dict(r)


@router.get("/exchange-rates/current")
def current_rate(currency: str = "USD", on: date | None = None, ctx: Ctx = Depends(require("dashboard.read"))):
    on = on or date.today()
    return {"currency_code": currency, "date": on, "rate": ledger.get_rate(ctx.db, ctx.company_id, currency, on)}


@router.post("/fx-revaluation")
def fx_revaluation(data: dict, ctx: Ctx = Depends(require("currency.write"))):
    as_of = parse_date(data.get("date"), date.today())
    preview = bool(data.get("preview", True))
    if not preview:
        ctx.require("entries.post")
    r = closing.fx_revaluation(ctx.db, ctx.company, as_of, ctx.user.id, preview=preview)
    ctx.db.commit()
    return r


# ------------------------------------------------------------------ impuestos
@router.get("/taxes")
def taxes(ctx: Ctx = Depends(require("taxes.read"))):
    out = []
    for t in ctx.db.scalars(select(Tax).where(Tax.company_id == ctx.company_id).order_by(Tax.id)):
        out.append(to_dict(t, account_code=t.account.code if t.account else None, account_name=t.account.name if t.account else None))
    return out


class TaxIn(BaseModel):
    code: str
    name: str
    tax_kind: str
    scope: str
    rate: Decimal = Field(ge=0, le=100)
    is_withholding: bool = False
    account_id: int | None = None
    legal_basis: str | None = None
    verified: bool = False
    active: bool = True


@router.post("/taxes")
def create_tax(data: TaxIn, ctx: Ctx = Depends(require("taxes.write"))):
    if ctx.db.scalar(select(Tax).where(Tax.company_id == ctx.company_id, Tax.code == data.code)):
        raise BusinessError("Ya existe un impuesto con ese código")
    t = Tax(company_id=ctx.company_id, **data.model_dump())
    ctx.db.add(t)
    ctx.db.commit()
    return to_dict(t)


@router.put("/taxes/{tid}")
def update_tax(tid: int, data: TaxIn, ctx: Ctx = Depends(require("taxes.write"))):
    t = _get(ctx, Tax, tid, "Impuesto")
    if data.account_id:
        _get(ctx, Account, data.account_id, "Cuenta")
    for k, v in data.model_dump().items():
        setattr(t, k, v)
    ctx.db.commit()
    return to_dict(t)


# ------------------------------------------------------------------ IR de actividades económicas
from ..services import income_tax  # noqa: E402


@router.get("/income-tax/advances")
def ir_advances(year: int, ctx: Ctx = Depends(require("reports.read"))):
    """Anticipos mensuales de IR del año (cálculo y estado de registro de cada mes)."""
    last = date.today()
    months = [m for m in range(1, 13) if date(year, m, 1) <= last]
    return [income_tax.advance_preview(ctx.db, ctx.company, year, m) for m in months]


@router.post("/income-tax/advances")
def ir_post_advance(data: dict, ctx: Ctx = Depends(require("entries.post"))):
    e = income_tax.post_advance(ctx.db, ctx.company, int(data["year"]), int(data["month"]), ctx.user.id)
    ctx.db.commit()
    return {"entry_id": e.id, "number": e.number}


@router.get("/income-tax/annual")
def ir_annual(year: int, ctx: Ctx = Depends(require("reports.read"))):
    return income_tax.annual_preview(ctx.db, ctx.company, year)


@router.post("/income-tax/annual")
def ir_post_annual(data: dict, ctx: Ctx = Depends(require("entries.post"))):
    e = income_tax.post_annual(ctx.db, ctx.company, int(data["year"]), ctx.user.id)
    ctx.db.commit()
    return {"entry_id": e.id, "number": e.number}
