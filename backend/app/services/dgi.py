"""Declaración mensual de impuestos (DMI) y archivos para la Ventanilla Electrónica Tributaria (VET) de la DGI.

Se calcula desde las facturas, pagos y asientos registrados:
  * IVA: débito fiscal (ventas) − crédito fiscal (compras) del mes, por código de impuesto.
  * Retenciones IR efectuadas a proveedores (2%, 10%…) en los pagos del mes, con detalle por proveedor, y retenciones
    IR de rentas del trabajo de las planillas contabilizadas del mes (código IR-SALARIOS).
  * Anticipo IR (pago mínimo) del mes, menos retenciones IR que nos efectuaron los clientes.
  * Impuesto municipal (IMI) y retención municipal: se informan aparte (se declaran en la alcaldía, no en la VET).

Archivo de retenciones para la VET (según las preguntas frecuentes de la DGI): un Excel sin fórmulas ni fila de
totales, columna A RUC de 14 caracteres, B nombre sin guiones/puntos/comas, H alícuota e I código de renglón.
Las columnas C–G (ingreso bruto, INSS, fondo de pensiones, base imponible, valor retenido) y los códigos de renglón
deben validarse con la plantilla vigente que publica la DGI: los renglones se configuran por empresa.
"""
import io
import re
import unicodedata
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.money import ZERO, D, money
from ..models import Company, Invoice, Payment, Tax
from . import income_tax

HEADER_FILL = PatternFill("solid", fgColor="1E3A8A")
HEADER_FONT = Font(color="FFFFFF", bold=True)
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def dgi_settings(company: Company) -> dict:
    s = (company.settings or {}).get("dgi", {})
    return {"renglones": s.get("renglones", {}), "auth_number": s.get("auth_number"), "series": s.get("series"),
            "range_from": s.get("range_from"), "range_to": s.get("range_to"), "auth_date": s.get("auth_date"),
            "printer": s.get("printer"), "printer_ruc": s.get("printer_ruc"), "regime": s.get("regime", "Régimen general"),
            "economic_activity": s.get("economic_activity"), "next_number": s.get("next_number")}


def clean_name(s: str | None) -> str:
    """Nombre apto para la VET: sin tildes raras, guiones, barras, puntos, comas ni apóstrofes; sin espacios al inicio."""
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"[-/.,'´`\"]", " ", s)
    return re.sub(r"\s+", " ", s).strip().upper()


def clean_ruc(s: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", s or "").upper()


def monthly(db: Session, company: Company, year: int, month: int) -> dict:
    cid = company.id
    d1, d2 = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    taxes = {t.code: t for t in db.scalars(select(Tax).where(Tax.company_id == cid))}
    warnings = []

    # ---------------- IVA por código de impuesto, desde las líneas de factura (convertido a córdobas)
    vat = defaultdict(lambda: {"base": ZERO, "tax": ZERO, "docs": 0})
    sales_rows, purchase_rows = [], []
    invs = db.scalars(select(Invoice).where(Invoice.company_id == cid, Invoice.state == "posted", Invoice.date >= d1, Invoice.date <= d2)
                      .order_by(Invoice.date, Invoice.id))
    for inv in invs:
        sign = -1 if inv.move_type.endswith("refund") else 1
        rate = D(inv.exchange_rate)
        side = "sale" if inv.move_type.startswith("out") else "purchase"
        base_by = defaultdict(lambda: ZERO)
        tax_by = defaultdict(lambda: ZERO)
        for l in inv.lines:
            codes = [c for c in (l.tax_codes or []) if c in taxes and taxes[c].tax_kind in ("vat_sale", "vat_purchase")] or \
                    (["EXENTO"] if "EXENTO" in (l.tax_codes or []) else ["SIN-IVA"])
            for c in codes:
                base_by[c] += money(D(l.subtotal) * rate * sign)
                tax_by[c] += money(D(l.tax_amount) * rate * sign) if c in taxes and taxes[c].tax_kind.startswith("vat") else ZERO
        for c in base_by:
            k = (side, c)
            vat[k]["base"] += base_by[c]
            vat[k]["tax"] += tax_by[c]
            vat[k]["docs"] += 1
        row = {"date": inv.date, "number": inv.number, "supplier_reference": inv.supplier_reference, "ruc": clean_ruc(inv.partner.ruc),
               "name": inv.partner.name, "type": inv.move_type, "currency": inv.currency_code, "rate": rate,
               "base": money(sum(base_by.values(), ZERO)), "vat": money(sum(tax_by.values(), ZERO)),
               "total": money(D(inv.amount_total) * rate * sign)}
        (sales_rows if side == "sale" else purchase_rows).append(row)
        if side == "purchase" and row["vat"] and len(row["ruc"]) != 14:
            warnings.append(f"Compra {inv.supplier_reference or inv.number}: el RUC del proveedor «{inv.partner.name}» no tiene 14 caracteres")

    def vat_rows(side):
        out = []
        for (s, c), v in sorted(vat.items()):
            if s == side:
                out.append({"code": c, "name": taxes[c].name if c in taxes else ("Ventas/compras sin IVA" if c == "SIN-IVA" else c),
                            "base": money(v["base"]), "tax": money(v["tax"]), "docs": v["docs"]})
        return out

    debit = money(sum((r["tax"] for r in vat_rows("sale")), ZERO))
    credit = money(sum((r["tax"] for r in vat_rows("purchase")), ZERO))

    # ---------------- retenciones (pagos del mes)
    renglones = dgi_settings(company)["renglones"]
    wh_made, wh_suffered, municipal = [], defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    pays = db.scalars(select(Payment).where(Payment.company_id == cid, Payment.state == "posted", Payment.date >= d1, Payment.date <= d2)
                      .order_by(Payment.date, Payment.id))
    for p in pays:
        for a in p.allocations:
            inv = a.invoice
            if not a.withholding_detail or not D(inv.amount_total):
                continue
            ratio = D(a.amount) / D(inv.amount_total)
            base = money(D(inv.amount_untaxed) * ratio * D(inv.exchange_rate))
            for code, amt in a.withholding_detail.items():
                t = taxes.get(code)
                amt_nio = money(D(amt) * D(p.exchange_rate))
                if not t:
                    continue
                if t.tax_kind == "withholding_municipal" or code.startswith("RET-IMI"):
                    municipal[code] += amt_nio
                elif p.payment_type == "outbound":
                    wh_made.append({"date": p.date, "payment": p.number, "invoice": inv.supplier_reference or inv.number,
                                    "ruc": clean_ruc(p.partner.ruc), "name": clean_name(p.partner.name), "partner": p.partner.name,
                                    "code": code, "tax_name": t.name, "rate": D(t.rate), "gross": base, "inss": ZERO, "pension": ZERO,
                                    "base": base, "withheld": amt_nio, "renglon": renglones.get(code, "")})
                else:
                    wh_suffered[code] += amt_nio
    # Retenciones IR de rentas del trabajo (planillas contabilizadas del mes)
    from .payroll_reports import ir_withholdings
    wh_made += ir_withholdings(db, company, year, month)
    for r in wh_made:
        if len(r["ruc"]) != 14:
            warnings.append(f"Retención a «{r['partner']}»: el RUC/cédula debe tener 14 caracteres para la VET (tiene {len(r['ruc'])})")
        if not r["renglon"]:
            warnings.append(f"Configure el código de renglón VET para {r['code']} ({r['tax_name']})")
    warnings = list(dict.fromkeys(warnings))
    wh_by_code = defaultdict(lambda: {"base": ZERO, "withheld": ZERO, "count": 0})
    for r in wh_made:
        wh_by_code[r["code"]]["base"] += r["base"]
        wh_by_code[r["code"]]["withheld"] += r["withheld"]
        wh_by_code[r["code"]]["count"] += 1

    # ---------------- anticipo IR
    adv = income_tax.advance_preview(db, company, year, month)
    suffered_ir = money(sum((v for k, v in wh_suffered.items() if not k.startswith("RET-IMI")), ZERO))
    adv_payable = money(max(D(adv["amount"]) - suffered_ir, ZERO))

    vat_balance = money(debit - credit)
    total_wh = money(sum((r["withheld"] for r in wh_made), ZERO))
    summary = [
        {"concept": "IVA — débito fiscal (ventas)", "amount": debit},
        {"concept": "IVA — crédito fiscal (compras)", "amount": credit},
        {"concept": "IVA a pagar" if vat_balance >= 0 else "IVA saldo a favor (trasladar al mes siguiente)", "amount": abs(vat_balance), "_bold": True},
        {"concept": f"Anticipo IR {adv['rate']}% sobre ingresos brutos C$ {D(adv['base']):,.2f}", "amount": D(adv["amount"])},
        {"concept": "(−) Retenciones IR que nos efectuaron clientes", "amount": suffered_ir},
        {"concept": "Anticipo IR a pagar", "amount": adv_payable, "_bold": True},
        {"concept": "Retenciones IR en la fuente efectuadas a proveedores y en planilla (a enterar)", "amount": total_wh, "_bold": True},
    ]
    total_dgi = money(max(vat_balance, ZERO) + adv_payable + total_wh)
    summary.append({"concept": "TOTAL A PAGAR A LA DGI", "amount": total_dgi, "_bold": True})
    return {"year": year, "month": month, "period_label": f"{MONTHS[month - 1]} {year}", "date_from": d1, "date_to": d2,
            "due_date": date(year + (month == 12), month % 12 + 1, 15),
            "vat_sales": vat_rows("sale"), "vat_purchases": vat_rows("purchase"), "vat_debit": debit, "vat_credit": credit,
            "vat_balance": vat_balance, "withholdings": wh_made,
            "withholdings_by_code": [{"code": k, "name": taxes[k].name if k in taxes else "IR rentas del trabajo (planilla)", "renglon": renglones.get(k, ""), **{kk: (money(vv) if isinstance(vv, Decimal) else vv) for kk, vv in v.items()}}
                                     for k, v in sorted(wh_by_code.items())],
            "withholdings_suffered": [{"code": k, "name": taxes[k].name if k in taxes else k, "amount": money(v)} for k, v in sorted(wh_suffered.items())],
            "advance": adv, "advance_payable": adv_payable, "municipal_withholdings": [{"code": k, "amount": money(v)} for k, v in municipal.items()],
            "summary": summary, "total_dgi": total_dgi, "sales": sales_rows, "purchases": purchase_rows, "warnings": warnings,
            "renglones": renglones}


def _sheet(wb, title, headers, rows, widths=None):
    ws = wb.create_sheet(title[:31])
    if headers:
        ws.append(headers)
        for c in ws[1]:
            c.fill, c.font = HEADER_FILL, HEADER_FONT
    for r in rows:
        ws.append([float(v) if isinstance(v, Decimal) else v for v in r])
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[chr(64 + i)].width = w
    return ws


def to_xlsx(company: Company, d: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen DMI"
    ws.append([company.legal_name or company.name])
    ws.append([f"RUC {company.ruc or '—'} · Declaración mensual de impuestos — {d['period_label']}"])
    ws.append([f"Vence: {d['due_date']:%d/%m/%Y} (verificar calendario DGI) · Generado por SyStra ERP"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Concepto", "Monto C$"])
    for c in ws[5]:
        c.fill, c.font = HEADER_FILL, HEADER_FONT
    for r in d["summary"]:
        ws.append([r["concept"], float(r["amount"])])
        if r.get("_bold"):
            ws.cell(ws.max_row, 1).font = ws.cell(ws.max_row, 2).font = Font(bold=True)
    ws.append([])
    ws.append(["IVA por código", "Base", "Impuesto", "Documentos"])
    for r in d["vat_sales"] + d["vat_purchases"]:
        ws.append([r["name"], float(r["base"]), float(r["tax"]), r["docs"]])
    if d["warnings"]:
        ws.append([])
        ws.append(["Observaciones antes de declarar:"])
        for w in d["warnings"]:
            ws.append([w])
    ws.column_dimensions["A"].width = 70
    ws.column_dimensions["B"].width = 18
    # Archivo de importación VET (sin encabezados, sin fórmulas, sin totales)
    _sheet(wb, "VET Retenciones", None,
           [[r["ruc"], r["name"], r["gross"], r["inss"], r["pension"], r["base"], r["withheld"], r["rate"], r["renglon"]] for r in d["withholdings"]],
           [18, 40, 14, 12, 12, 14, 14, 10, 10])
    _sheet(wb, "Detalle retenciones", ["Fecha", "Pago", "Factura", "RUC", "Proveedor", "Código", "Alícuota %", "Base imponible", "Retenido", "Renglón VET"],
           [[r["date"], r["payment"], r["invoice"], r["ruc"], r["partner"], r["code"], r["rate"], r["base"], r["withheld"], r["renglon"]]
            for r in d["withholdings"]], [11, 14, 14, 18, 36, 12, 10, 14, 14, 11])
    _sheet(wb, "Compras crédito IVA", ["Fecha", "N.º factura proveedor", "RUC", "Proveedor", "Moneda", "TC", "Base C$", "IVA C$", "Total C$"],
           [[r["date"], r["supplier_reference"] or r["number"], r["ruc"], clean_name(r["name"]), r["currency"], r["rate"], r["base"], r["vat"], r["total"]]
            for r in d["purchases"] if r["vat"]], [11, 20, 18, 36, 8, 10, 14, 14, 14])
    _sheet(wb, "Ventas débito IVA", ["Fecha", "N.º factura", "RUC cliente", "Cliente", "Moneda", "TC", "Base C$", "IVA C$", "Total C$"],
           [[r["date"], r["number"], r["ruc"], r["name"], r["currency"], r["rate"], r["base"], r["vat"], r["total"]] for r in d["sales"]],
           [11, 20, 18, 36, 8, 10, 14, 14, 14])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
