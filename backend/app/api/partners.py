import io
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Invoice, JournalLine, Partner
from ..services.excel import to_xlsx
from .common import to_dict, xlsx_response

router = APIRouter(prefix="/partners", tags=["Terceros"])

FIELDS = ["code", "name", "ruc", "is_customer", "is_supplier", "is_employee", "person_type", "email", "phone", "address", "city",
          "country", "payment_terms_days", "credit_limit", "is_withholding_agent", "vat_exempt", "job_title", "monthly_salary", "notes", "active"]
XLSX_COLS = [("code", "Código"), ("name", "Nombre"), ("ruc", "RUC/Cédula"), ("is_customer", "Cliente"), ("is_supplier", "Proveedor"),
             ("is_employee", "Empleado"), ("person_type", "Tipo persona"), ("email", "Correo"), ("phone", "Teléfono"), ("address", "Dirección"),
             ("city", "Ciudad"), ("country", "País"), ("payment_terms_days", "Días crédito"), ("credit_limit", "Límite crédito"),
             ("is_withholding_agent", "Agente retenedor"), ("job_title", "Cargo"), ("monthly_salary", "Salario mensual")]


class PartnerIn(BaseModel):
    code: str | None = None
    name: str = Field(min_length=2)
    trade_name: str | None = None
    image: str | None = None  # data URL de la fotografía o logotipo (máx. 300 KB)
    ruc: str | None = None
    is_customer: bool = False
    is_supplier: bool = False
    is_employee: bool = False
    person_type: str = "juridica"
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    country: str = "NI"
    payment_terms_days: int = Field(0, ge=0, le=365)
    credit_limit: Decimal = Decimal(0)
    is_withholding_agent: bool = False
    vat_exempt: bool = False
    job_title: str | None = None
    monthly_salary: Decimal = Decimal(0)
    notes: str | None = None
    active: bool = True


def _next_code(ctx: Ctx):
    n = ctx.db.scalar(select(func.count()).select_from(Partner).where(Partner.company_id == ctx.company_id)) + 1
    while ctx.db.scalar(select(Partner.id).where(Partner.company_id == ctx.company_id, Partner.code == f"T{n:05d}")):
        n += 1
    return f"T{n:05d}"


def _validate(ctx: Ctx, data: PartnerIn, pid=None):
    if data.image:
        if not data.image.startswith("data:image/"):
            raise BusinessError("La imagen debe ser PNG, JPG, WEBP o SVG")
        if len(data.image) > 420_000:
            raise BusinessError("La imagen es demasiado grande (máximo 300 KB)")
    if not (data.is_customer or data.is_supplier or data.is_employee):
        raise BusinessError("Marque al menos un rol: cliente, proveedor o empleado")
    if data.ruc:
        dup = ctx.db.scalar(select(Partner).where(Partner.company_id == ctx.company_id, Partner.ruc == data.ruc.strip(), Partner.id != (pid or 0)))
        if dup:
            raise BusinessError(f"El RUC/cédula {data.ruc} ya está registrado para {dup.name}")


@router.get("")
def list_partners(q: str | None = None, role: str | None = None, active: bool | None = None, ctx: Ctx = Depends(require("partners.read"))):
    s = select(Partner).where(Partner.company_id == ctx.company_id)
    if q:
        s = s.where(or_(Partner.name.ilike(f"%{q}%"), Partner.ruc.ilike(f"%{q}%"), Partner.code.ilike(f"%{q}%"), Partner.email.ilike(f"%{q}%")))
    if role == "customer":
        s = s.where(Partner.is_customer.is_(True))
    elif role == "supplier":
        s = s.where(Partner.is_supplier.is_(True))
    elif role == "employee":
        s = s.where(Partner.is_employee.is_(True))
    if active is not None:
        s = s.where(Partner.active.is_(active))
    partners = ctx.db.scalars(s.order_by(Partner.name)).all()
    bal = dict(ctx.db.execute(select(Invoice.partner_id, func.sum(Invoice.amount_residual * Invoice.exchange_rate))
                              .where(Invoice.company_id == ctx.company_id, Invoice.state == "posted", Invoice.move_type.in_(("out_invoice", "out_debit")))
                              .group_by(Invoice.partner_id)).all())
    pay = dict(ctx.db.execute(select(Invoice.partner_id, func.sum(Invoice.amount_residual * Invoice.exchange_rate))
                              .where(Invoice.company_id == ctx.company_id, Invoice.state == "posted", Invoice.move_type.in_(("in_invoice", "in_debit")))
                              .group_by(Invoice.partner_id)).all())
    return [to_dict(p, receivable=round(float(bal.get(p.id) or 0), 2), payable=round(float(pay.get(p.id) or 0), 2)) for p in partners]


@router.get("/export")
def export_partners(ctx: Ctx = Depends(require("data.export"))):
    rows = [to_dict(p) for p in ctx.db.scalars(select(Partner).where(Partner.company_id == ctx.company_id).order_by(Partner.code))]
    for r in rows:
        for k in ("is_customer", "is_supplier", "is_employee", "is_withholding_agent"):
            r[k] = "Sí" if r[k] else "No"
    return xlsx_response(to_xlsx("Clientes, proveedores y empleados", XLSX_COLS, rows, ctx.company.name, f"Generado {date.today()}", "Terceros"),
                         f"terceros_{date.today()}.xlsx")


@router.post("/import")
def import_partners(file: UploadFile = File(...), ctx: Ctx = Depends(require("data.import"))):
    """Importa/actualiza terceros (por código o RUC) desde Excel con las columnas de la exportación (fila 5 = encabezados o fila 1)."""
    ctx.require("partners.write")
    ws = load_workbook(io.BytesIO(file.file.read()), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    labels = {v.lower(): k for k, v in XLSX_COLS}
    hrow = next((i for i, r in enumerate(rows[:10]) if r and any(str(c or "").strip().lower() == "nombre" for c in r)), None)
    if hrow is None:
        raise BusinessError("No se encontró la fila de encabezados (debe incluir 'Nombre')")
    cols = [labels.get(str(c or "").strip().lower()) for c in rows[hrow]]
    created = updated = 0
    errors = []
    for n, r in enumerate(rows[hrow + 1:], hrow + 2):
        rec = {k: v for k, v in zip(cols, r) if k}
        if not rec.get("name"):
            continue
        for k in ("is_customer", "is_supplier", "is_employee", "is_withholding_agent"):
            rec[k] = str(rec.get(k) or "").strip().lower() in ("sí", "si", "x", "1", "true", "yes")
        if not (rec["is_customer"] or rec["is_supplier"] or rec["is_employee"]):
            rec["is_customer"] = True
        rec = {k: (str(v).strip() if isinstance(v, (str, int)) and k in ("code", "ruc", "phone") else v) for k, v in rec.items()}
        p = None
        if rec.get("code"):
            p = ctx.db.scalar(select(Partner).where(Partner.company_id == ctx.company_id, Partner.code == rec["code"]))
        if not p and rec.get("ruc"):
            p = ctx.db.scalar(select(Partner).where(Partner.company_id == ctx.company_id, Partner.ruc == rec["ruc"]))
        try:
            if p is None:
                p = Partner(company_id=ctx.company_id, code=rec.get("code") or _next_code(ctx))
                ctx.db.add(p)
                created += 1
            else:
                updated += 1
            for k, v in rec.items():
                if k in FIELDS and v is not None and k != "code":
                    setattr(p, k, v)
            ctx.db.flush()
        except Exception as ex:  # noqa
            errors.append(f"Fila {n}: {ex}")
    if errors:
        ctx.db.rollback()
        return {"ok": False, "errors": errors}
    ctx.db.commit()
    return {"ok": True, "created": created, "updated": updated}


@router.get("/{pid}")
def get_partner(pid: int, ctx: Ctx = Depends(require("partners.read"))):
    p = ctx.db.get(Partner, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Tercero")
    invs = ctx.db.scalars(select(Invoice).where(Invoice.partner_id == pid).order_by(Invoice.date.desc()).limit(50))
    return to_dict(p, invoices=[to_dict(i) for i in invs])


@router.get("/{pid}/dossier")
def dossier(pid: int, date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(require("partners.read"))):
    """Expediente del contacto: información general, estado de cuenta, historial de ventas y compras, facturas, cobros y
    pagos, notas de crédito/débito, devoluciones y documentos adjuntos (cada sección según los permisos del usuario)."""
    from ..models import Attachment, Payment, PurchaseOrder, ReturnOrder, SaleOrder
    from ..services import invoicing
    from ..services.reports import partner_statement

    p = ctx.db.get(Partner, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Tercero")
    today = date.today()
    date_to = date_to or today
    date_from = date_from or date(date_to.year - 1, date_to.month, 1)
    out = {"partner": to_dict(p), "sections": []}

    def inv_row(i):
        return {"id": i.id, "number": i.number, "move_type": i.move_type, "type_label": invoicing.TYPE_LABELS[i.move_type], "date": i.date,
                "due_date": i.due_date, "currency_code": i.currency_code, "amount_total": i.amount_total, "amount_residual": i.amount_residual,
                "state": i.state, "payment_state": i.payment_state, "reason_label": invoicing.REASONS.get(i.reason or "")}
    if ctx.can("invoices.read"):
        invs = ctx.db.scalars(select(Invoice).where(Invoice.company_id == ctx.company_id, Invoice.partner_id == pid)
                              .order_by(Invoice.date.desc(), Invoice.id.desc()).limit(300)).all()
        out["invoices"] = [inv_row(i) for i in invs if i.move_type in ("out_invoice", "in_invoice")]
        out["notes"] = [inv_row(i) for i in invs if i.move_type in invoicing.NOTE_TYPES]
        posted = [i for i in invs if i.state == "posted"]
        sign = lambda i: -1 if i.move_type in invoicing.CREDIT_TYPES else 1  # noqa: E731
        out["summary"] = {
            "receivable_nio": round(float(sum(sign(i) * i.amount_residual * i.exchange_rate for i in posted if i.move_type.startswith("out_"))), 2),
            "payable_nio": round(float(sum(sign(i) * i.amount_residual * i.exchange_rate for i in posted if i.move_type.startswith("in_"))), 2),
            "sales_nio": round(float(sum(sign(i) * i.amount_untaxed * i.exchange_rate for i in posted if i.move_type.startswith("out_"))), 2),
            "purchases_nio": round(float(sum(sign(i) * i.amount_untaxed * i.exchange_rate for i in posted if i.move_type.startswith("in_"))), 2),
            "overdue_nio": round(float(sum(i.amount_residual * i.exchange_rate for i in posted
                                           if i.move_type in invoicing.CHARGE_TYPES and i.amount_residual > 0 and i.due_date < today)), 2),
        }
        out["sections"] += ["invoices", "notes"]
    if ctx.can("payments.read"):
        out["payments"] = [{"id": x.id, "number": x.number, "date": x.date, "payment_type": x.payment_type, "amount": x.amount,
                            "currency_code": x.currency_code, "method": x.method, "state": x.state}
                           for x in ctx.db.scalars(select(Payment).where(Payment.company_id == ctx.company_id, Payment.partner_id == pid)
                                                   .order_by(Payment.date.desc()).limit(200))]
        out["sections"].append("payments")
    if ctx.can("reports.read"):
        st = partner_statement(ctx.db, ctx.company_id, pid, date_from, date_to)
        lines = []
        for acc in st.get("accounts", []):
            for l in acc.get("lines", []):
                lines.append({**l, "account": f"{acc.get('code')} {acc.get('name')}"})
        lines.sort(key=lambda l: (str(l.get("date")), l.get("number") or ""))
        bal = 0.0
        opening = round(float(sum(float(a.get("opening") or 0) for a in st.get("accounts", []))), 2)
        bal = opening
        for l in lines:
            bal += float(l.get("debit") or 0) - float(l.get("credit") or 0)
            l["running"] = round(bal, 2)
        out["statement"] = {"date_from": date_from, "date_to": date_to, "opening": opening, "lines": lines, "closing": round(bal, 2)}
        out["sections"].append("statement")
    if p.is_customer and ctx.can("sales.read"):
        out["sale_orders"] = [{"id": o.id, "number": o.number, "date": o.date, "state": o.state, "amount_total": o.amount_total,
                               "currency_code": o.currency_code} for o in ctx.db.scalars(
            select(SaleOrder).where(SaleOrder.company_id == ctx.company_id, SaleOrder.partner_id == pid).order_by(SaleOrder.date.desc()).limit(100))]
        out["sections"].append("sales")
    if p.is_supplier and ctx.can("purchases.read"):
        out["purchase_orders"] = [{"id": o.id, "number": o.number, "date": o.date, "state": o.state, "amount_total": o.amount_total,
                                   "currency_code": o.currency_code} for o in ctx.db.scalars(
            select(PurchaseOrder).where(PurchaseOrder.company_id == ctx.company_id, PurchaseOrder.partner_id == pid)
            .order_by(PurchaseOrder.date.desc()).limit(100))]
        out["sections"].append("purchases")
    if ctx.can("invoices.read"):
        out["returns"] = [{"id": r.id, "number": r.number, "kind": r.kind, "date": r.date, "state": r.state}
                          for r in ctx.db.scalars(select(ReturnOrder).where(ReturnOrder.company_id == ctx.company_id, ReturnOrder.partner_id == pid)
                                                  .order_by(ReturnOrder.date.desc()).limit(100))]
    out["attachments"] = [{"id": a.id, "filename": a.filename, "size": a.size, "description": a.description, "created_at": a.created_at}
                          for a in ctx.db.scalars(select(Attachment).where(Attachment.company_id == ctx.company_id,
                                                                           Attachment.res_model == "Partner", Attachment.res_id == pid))]
    out["sections"].append("attachments")
    return out


@router.post("")
def create_partner(data: PartnerIn, ctx: Ctx = Depends(require("partners.write"))):
    _validate(ctx, data)
    p = Partner(company_id=ctx.company_id, **data.model_dump(exclude={"code"}))
    p.code = data.code or _next_code(ctx)
    if ctx.db.scalar(select(Partner.id).where(Partner.company_id == ctx.company_id, Partner.code == p.code)):
        raise BusinessError("Ya existe un tercero con ese código")
    ctx.db.add(p)
    ctx.db.commit()
    return to_dict(p)


@router.put("/{pid}")
def update_partner(pid: int, data: PartnerIn, ctx: Ctx = Depends(require("partners.write"))):
    p = ctx.db.get(Partner, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Tercero")
    _validate(ctx, data, pid)
    for k, v in data.model_dump(exclude={"code"}).items():
        setattr(p, k, v)
    ctx.db.commit()
    return to_dict(p)


@router.delete("/{pid}")
def delete_partner(pid: int, ctx: Ctx = Depends(require("partners.write"))):
    p = ctx.db.get(Partner, pid)
    if not p or p.company_id != ctx.company_id:
        raise NotFound("Tercero")
    if ctx.db.scalar(select(Invoice.id).where(Invoice.partner_id == pid).limit(1)) or \
            ctx.db.scalar(select(JournalLine.id).where(JournalLine.partner_id == pid).limit(1)):
        raise BusinessError("El tercero tiene documentos o movimientos: desactívelo en lugar de eliminarlo")
    ctx.db.delete(p)
    ctx.db.commit()
    return {"ok": True}
