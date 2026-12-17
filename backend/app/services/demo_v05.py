"""Datos de demostración de Finanzas, Caja de resguardo y Documentos (todo is_demo=True, se elimina con la demo)."""
import hashlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import (CashPlanItem, DocFolder, Document, DocumentSignature, DocumentVersion, FinInstrument, FinMovement, User, Vault,
                      VaultCount, VaultMovement)
from . import finance, vault


def _pdf(title: str, lines: list[str]) -> bytes:
    """PDF mínimo válido de una página (texto plano) para los documentos de ejemplo."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode("latin-1")
    text = ["BT /F1 16 Tf 60 780 Td (" + esc(title) + ") Tj ET"]
    y = 750
    for l in lines + ["", "DOCUMENTO FICTICIO DE DEMOSTRACION - SyStra ERP"]:
        text.append(f"BT /F1 11 Tf 60 {y} Td ({esc(l)}) Tj ET")
        y -= 18
    stream = "\n".join(text).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def build(b, min_date: date | None = None) -> None:
    """b: DemoBuilder (services/demo.py) ya ejecutado hasta los usuarios demo."""
    db, c, cid, today = b.db, b.c, b.cid, b.today
    users = {u.email.split("@")[0]: u for u in db.scalars(select(User).where(User.email.like("%@demo.systra.local")))}
    year_start = max(date(today.year, 1, 1), min_date or date(today.year, 1, 1))
    d = lambda days: max(year_start, today - timedelta(days=days))  # noqa: E731
    bac, avanz, caja = b.banks["11104004"], b.banks["11104002"], b.banks["11102001"]

    # ---------------- Finanzas
    line = finance.save_instrument(db, cid, {"kind": "credit_line", "name": "Línea revolvente capital de trabajo (DEMO)", "institution": "BAC Credomatic",
                                             "reference": "LC-2026-0457", "currency_code": "NIO", "limit_amount": 1500000, "rate": 14,
                                             "start_date": d(300), "maturity_date": date(today.year + 1, 6, 30)}, is_demo=True)
    for days, kind, amt in ((280, "draw", 600000), (220, "interest", 6900), (190, "repay", 200000), (160, "interest", 4600),
                            (120, "draw", 350000), (90, "interest", 8700), (45, "repay", 150000), (20, "interest", 7000)):
        finance.register_movement(db, c, line, {"kind": kind, "date": d(days), "amount": amt, "bank_account_id": bac.id}, is_demo=True)
    loan = finance.save_instrument(db, cid, {"kind": "loan", "name": "Préstamo vehículo de reparto (DEMO)", "institution": "Banco Avanz",
                                             "reference": "PR-88123", "currency_code": "USD", "rate": 11, "limit_amount": 18000,
                                             "start_date": d(250), "maturity_date": date(today.year + 3, 3, 1)}, is_demo=True)
    finance.register_movement(db, c, loan, {"kind": "draw", "date": d(250), "amount": 18000, "bank_account_id": avanz.id}, is_demo=True)
    for days in (210, 150, 90, 30):
        finance.register_movement(db, c, loan, {"kind": "repay", "date": d(days), "amount": 450, "bank_account_id": avanz.id}, is_demo=True)
        finance.register_movement(db, c, loan, {"kind": "interest", "date": d(days), "amount": 160, "bank_account_id": avanz.id}, is_demo=True)
    inv = finance.save_instrument(db, cid, {"kind": "investment", "name": "Certificado de depósito 180 días (DEMO)", "institution": "Banpro",
                                            "reference": "CDP-55120", "currency_code": "NIO", "rate": 6.5, "limit_amount": 400000,
                                            "start_date": d(150), "maturity_date": d(150) + timedelta(days=180)}, is_demo=True)
    finance.register_movement(db, c, inv, {"kind": "invest", "date": d(150), "amount": 400000, "bank_account_id": bac.id}, is_demo=True)
    finance.register_movement(db, c, inv, {"kind": "interest", "date": d(60), "amount": 6400, "bank_account_id": bac.id}, is_demo=True)
    for desc, cat, direc, amt, rec, day in (("Planilla quincenal y cargas sociales", "planilla", "out", 260000, "monthly", 15),
                                            ("Alquiler de bodega", "operación", "out", 45000, "monthly", 5),
                                            ("Declaración DMI (IVA, retenciones, anticipo)", "impuestos", "out", 120000, "monthly", 15),
                                            ("Cuota préstamo vehículo (C$ equivalente)", "financiamiento", "out", 22300, "monthly", 1),
                                            ("Venta de activo en desuso", "otros", "in", 85000, "none", 20)):
        start = date(today.year, today.month, min(day, 28))
        db.add(CashPlanItem(company_id=cid, date=start if rec == "monthly" else today + timedelta(days=day), description=f"{desc} (DEMO)",
                            category=cat, direction=direc, amount=Decimal(amt), recurrence=rec, is_demo=True))

    # ---------------- Caja de resguardo
    v = vault.create_vault(db, cid, {"name": "Bóveda Casa Matriz", "currency_code": "NIO", "max_amount": 500000,
                                     "location": "Oficina de gerencia, Managua", "custodian_id": users.get("finanzas").id if users.get("finanzas") else None},
                           is_demo=True)
    vu = vault.create_vault(db, cid, {"name": "Bóveda dólares", "currency_code": "USD", "max_amount": 20000, "location": "Caja fuerte gerencia"}, is_demo=True)
    cajero, gerente = users.get("cajero"), users.get("gerente")
    for days, direc, amt, desc in ((60, "in", 180000, "Resguardo de efectivo de ventas"), (40, "out", 60000, "Fondo para depósito bancario"),
                                   (25, "in", 95000, "Resguardo cierre de quincena"), (6, "out", 30000, "Reposición de caja general")):
        vault.register_movement(db, c, v, {"direction": direc, "amount": amt, "date": d(days), "counterpart": "bank", "bank_account_id": caja.id,
                                           "description": f"{desc} (DEMO)", "reference": f"BOLSA-{1000 + days}"}, user_id=cajero.id if cajero else None, is_demo=True)
    vault.register_movement(db, c, vu, {"direction": "in", "amount": 3500, "date": d(35), "counterpart": "bank", "bank_account_id": b.banks["11102002"].id,
                                        "description": "Resguardo de dólares (DEMO)"}, is_demo=True)
    supplier = b.customers[0]
    vault.register_movement(db, c, v, {"direction": "in", "amount": 25000, "date": d(10), "counterpart": "custody", "custody_partner_id": supplier.id,
                                       "description": f"Garantía en efectivo recibida en custodia de {supplier.name}"}, is_demo=True)
    bal = vault.book_balance(db, v, d(5))
    dens = {"bill:1000": int(bal // 1000) - 1, "bill:500": 1, "bill:200": 2, "bill:100": 0}  # faltante de C$ 100 + resto
    rest = bal - sum(Decimal(k.split(":")[1]) * q for k, q in dens.items())
    dens["bill:100"] = max(int(rest // 100) - 1, 0)
    cnt = vault.save_count(db, v, {"date": d(5), "denominations": dens, "witness": "Contralor (DEMO)", "notes": "Arqueo sorpresa mensual"},
                           user_id=cajero.id if cajero else None, is_demo=True)
    vault.approve_count(db, c, cnt, gerente.id if gerente else None)
    vault.save_count(db, v, {"date": today, "denominations": {"bill:1000": 100}, "notes": "Arqueo en curso (borrador)"},
                     user_id=cajero.id if cajero else None, is_demo=True)

    # ---------------- Documentos
    folders = {}
    for name, desc in (("Contratos", "Contratos con clientes, proveedores y bancos"), ("Actas y políticas", "Actas de junta y políticas internas"),
                       ("Soportes fiscales", "Declaraciones, constancias y solvencias DGI/alcaldía"), ("Recursos humanos", "Contratos laborales y expedientes")):
        f = DocFolder(company_id=cid, name=name, description=desc, is_demo=True)
        db.add(f)
        folders[name] = f
    db.flush()
    docs = [("Contratos", "Contrato línea de crédito BAC LC-2026-0457", ["Monto autorizado: C$ 1,500,000", "Tasa: 14% anual", "Plazo: 18 meses"], ["banco", "crédito"], "signed"),
            ("Contratos", "Contrato de arrendamiento bodega Los Robles", ["Canon mensual: C$ 45,000 + IVA", "Vigencia: 2 años"], ["alquiler"], "to_sign"),
            ("Actas y políticas", "Política de manejo de efectivo y bóveda", ["Tope de bóveda: C$ 500,000", "Arqueo sorpresa mensual", "Control dual"], ["tesorería", "política"], "signed"),
            ("Actas y políticas", "Acta de junta directiva — aprobación de presupuesto", ["Se aprueba el presupuesto operativo anual."], ["junta"], "draft"),
            ("Soportes fiscales", "Solvencia fiscal DGI", ["Constancia de cumplimiento de obligaciones tributarias."], ["dgi"], "draft")]
    for folder, name, lines, tags, state in docs:
        doc = Document(company_id=cid, folder_id=folders[folder].id, name=f"{name} (DEMO)", tags=tags, owner_id=users["contador"].id if "contador" in users else None,
                       state="draft", is_demo=True)
        db.add(doc)
        db.flush()
        content = _pdf(name, lines)
        doc.current_version = 1
        doc.versions.append(DocumentVersion(company_id=cid, version=1, filename=f"{name[:60].replace(' ', '_')}.pdf", mime_type="application/pdf",
                                            size=len(content), sha256=hashlib.sha256(content).hexdigest(), content=content, note="Versión inicial",
                                            uploaded_by=doc.owner_id))
        signers = [u for k, u in users.items() if k in ("gerente", "finanzas")]
        if state in ("signed", "to_sign") and signers:
            for i, u in enumerate(signers):
                signed = state == "signed" or i == 0
                doc.signatures.append(DocumentSignature(company_id=cid, user_id=u.id, version=1, requested_by=doc.owner_id,
                                                        state="signed" if signed else "pending",
                                                        sha256=hashlib.sha256(content).hexdigest() if signed else None,
                                                        signed_at=datetime.now(timezone.utc) - timedelta(days=3) if signed else None))
            doc.state = state
    db.flush()


def purge(db: Session, cid: int) -> None:
    demo_docs = select(Document.id).where(Document.company_id == cid, Document.is_demo.is_(True))
    db.execute(delete(DocumentSignature).where(DocumentSignature.document_id.in_(demo_docs)))
    db.execute(delete(DocumentVersion).where(DocumentVersion.document_id.in_(demo_docs)))
    db.execute(delete(Document).where(Document.company_id == cid, Document.is_demo.is_(True)))
    db.execute(delete(DocFolder).where(DocFolder.company_id == cid, DocFolder.is_demo.is_(True),
                                       ~DocFolder.id.in_(select(Document.folder_id).where(Document.folder_id.isnot(None)))))
    db.execute(delete(VaultCount).where(VaultCount.company_id == cid, VaultCount.is_demo.is_(True)))
    db.execute(delete(VaultMovement).where(VaultMovement.company_id == cid, VaultMovement.is_demo.is_(True)))
    db.execute(delete(Vault).where(Vault.company_id == cid, Vault.is_demo.is_(True)))
    db.execute(delete(FinMovement).where(FinMovement.company_id == cid, FinMovement.is_demo.is_(True)))
    db.execute(delete(FinInstrument).where(FinInstrument.company_id == cid, FinInstrument.is_demo.is_(True)))
    db.execute(delete(CashPlanItem).where(CashPlanItem.company_id == cid, CashPlanItem.is_demo.is_(True)))


def backfill(db: Session, company) -> bool:
    """Agrega estos datos demo a una empresa demo creada con una versión anterior (se ejecuta al iniciar).
    Solo usa fechas de períodos abiertos; si algo no cuadra, no hace nada."""
    from types import SimpleNamespace

    from ..models import BankAccount, JournalEntry, Partner, Period
    if db.scalar(select(FinInstrument.id).where(FinInstrument.company_id == company.id).limit(1)) or \
            db.scalar(select(Vault.id).where(Vault.company_id == company.id).limit(1)):
        return False
    if not db.scalar(select(JournalEntry.id).where(JournalEntry.company_id == company.id, JournalEntry.is_demo.is_(True)).limit(1)):
        return False
    banks = {b.account.code: b for b in db.scalars(select(BankAccount).where(BankAccount.company_id == company.id, BankAccount.is_demo.is_(True)))}
    customers = list(db.scalars(select(Partner).where(Partner.company_id == company.id, Partner.is_demo.is_(True), Partner.is_customer.is_(True)).order_by(Partner.id)))
    if not customers or any(k not in banks for k in ("11104004", "11104002", "11102001", "11102002")):
        return False
    today = date.today()
    first_open = db.scalar(select(Period.date_start).where(Period.company_id == company.id, Period.state == "open",
                                                           Period.date_start >= date(today.year, 1, 1)).order_by(Period.date_start).limit(1))
    if not first_open:
        return False
    b = SimpleNamespace(db=db, c=company, cid=company.id, today=today, banks=banks, customers=customers)
    build(b, min_date=first_open)
    return True
