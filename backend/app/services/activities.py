"""Actividades pendientes: tareas calculadas en tiempo real según el estado de la empresa y los permisos del usuario."""
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BankStatement, BankStatementLine, FixedAsset, Invoice, JournalEntry, Message, Period, Tax
from . import apps as app_svc
from . import assets as asset_svc


def pending(db: Session, cid: int, user_id: int, perms: set[str], today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    on = lambda code: app_svc.is_active(db, cid, code)  # noqa: E731

    def add(app, level, count, title, detail, link):
        if count:
            out.append({"app": app, "level": level, "count": count, "title": title, "detail": detail, "link": link})

    if on("conversaciones"):
        n = db.scalar(select(func.count()).select_from(Message).where(Message.company_id == cid, Message.recipient_id == user_id,
                                                                      Message.read_at.is_(None)))
        add("conversaciones", "info", n, f"{n} mensajes sin leer", "Responda a sus compañeros", "/conversaciones")
    if on("facturacion") and "invoices.read" in perms:
        n = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.company_id == cid, Invoice.state == "posted",
                      Invoice.move_type.in_(("out_invoice", "out_debit")), Invoice.amount_residual > 0, Invoice.due_date < today))
        add("facturacion", "warning", n, f"{n} facturas de venta vencidas", "Gestione el cobro de los saldos vencidos", "/cxc")
    if on("facturacion") and "payments.write" in perms:
        n = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.company_id == cid, Invoice.state == "posted",
                      Invoice.move_type.in_(("in_invoice", "in_debit")), Invoice.amount_residual > 0, Invoice.due_date <= today + timedelta(days=7)))
        add("tesoreria" if on("tesoreria") else "facturacion", "info", n, f"{n} facturas de proveedores vencen en 7 días o menos",
            "Programe los pagos", "/cxp")
    if "entries.post" in perms or "entries.write" in perms:
        n = db.scalar(select(func.count()).select_from(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.state == "draft"))
        add("contabilidad", "info", n, f"{n} asientos en borrador", "Revíselos y contabilícelos o anúlelos", "/asientos?state=draft")
    if on("facturacion") and ("invoices.post" in perms or "invoices.write" in perms):
        n = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.company_id == cid, Invoice.state == "draft"))
        add("facturacion", "info", n, f"{n} facturas en borrador", "Pendientes de validar", "/ventas")
    if on("tesoreria") and "bank.reconcile" in perms:
        n = db.scalar(select(func.count()).select_from(BankStatementLine).join(BankStatement)
                      .where(BankStatement.company_id == cid, BankStatementLine.reconciled.is_(False)))
        add("tesoreria", "warning", n, f"{n} movimientos bancarios sin conciliar", "Complete la conciliación bancaria", "/conciliacion")
    first = date(today.year, today.month, 1)
    if "periods.manage" in perms:
        n = db.scalar(select(func.count()).select_from(Period).where(Period.company_id == cid, Period.state == "open",
                                                                     Period.date_end < first - timedelta(days=31)))
        add("contabilidad", "info", n, f"{n} períodos anteriores siguen abiertos", "Cierre los meses ya revisados para protegerlos", "/periodos")
    if on("activos") and "assets.depreciate" in perms:
        pend = 0
        for a in db.scalars(select(FixedAsset).where(FixedAsset.company_id == cid, FixedAsset.state == "running")):
            done = asset_svc.posted_dates(a)
            pend += sum(1 for r in asset_svc.schedule(a) if r["date"] < first and r["date"] not in done)
        add("activos", "warning", pend, f"{pend} depreciaciones mensuales pendientes", "Ejecute la depreciación de activos fijos", "/activos")
    if "taxes.write" in perms:
        n = db.scalar(select(func.count()).select_from(Tax).where(Tax.company_id == cid, Tax.active.is_(True), Tax.verified.is_(False)))
        add("contabilidad", "info", n, f"{n} impuestos sin verificar por el contador", "Confirme tasas y bases legales vigentes", "/impuestos")
    return out
