"""Alta de empresas con su configuración contable inicial (catálogo, diarios, impuestos, ejercicios)."""
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.permissions import DEFAULT_ROLES, HR_PERMISSIONS
from ..models import Account, Branch, Company, Currency, ExchangeRate, Journal, Role, Tax
from . import catalog
from .ledger import ensure_fiscal_year

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_CATALOG = DATA_DIR / "catalogo_grupo_casa.xlsx"

# Cuentas por defecto (códigos del catálogo base). Editables por empresa en Configuración.
DEFAULT_ACCOUNTS = {
    "receivable": "11201000", "payable": "21101000", "payable_foreign": "21102000",
    "vat_sale": "21501000", "vat_purchase": "11401000",
    "sales_goods": "41101000", "sales_services": "41102000", "sales_discount": "41103000",
    "cost_of_sales": "51101000", "inventory": "11303000",
    "customer_advance": "21402000", "supplier_advance": "11206000",
    "fx_gain": "71105000", "fx_loss": "64107000", "bank_fees": "64103000",
    "retained_earnings": "31103000", "current_year_result": "31104000",
    "cash_transit": "11107001",
}

DEFAULT_SETTINGS = {
    "accounts": DEFAULT_ACCOUNTS,
    "withholding_min_base": 1000,  # C$: base mínima para retenciones IR en compras (verificar vigencia)
    "fiscal": {
        "ir_rate": 30, "minimum_payment_rate": 1, "inss_employee": 7, "inss_employer": 21.5,
        "inss_employer_50plus": 22.5, "inatec": 2,
        "note": "Tasas de referencia (Ley 822 y reformas; INSS Decreto 06-2019). Deben ser verificadas por el contador antes de su uso definitivo.",
    },
}

DEFAULT_JOURNALS = [
    ("DIA", "Diario general", "general", None), ("VEN", "Ventas", "sale", None), ("COM", "Compras y gastos", "purchase", None),
    ("CAJ", "Caja", "cash", None), ("BAN", "Bancos", "bank", None), ("APE", "Apertura", "opening", None),
    ("CIE", "Cierre del ejercicio", "closing", None), ("DEP", "Depreciaciones", "depreciation", None),
    ("DIF", "Diferencial cambiario", "fx", None), ("NOM", "Nómina y cargas sociales", "payroll", None),
]

# (código, nombre, tipo, ámbito, tasa, retención, cuenta, base legal)
DEFAULT_TAXES = [
    ("IVA-15", "IVA 15% ventas", "vat_sale", "sale", 15, False, "21501000", "Ley 822 LCT, art. 109 (tasa general 15%)"),
    ("IVA-15-C", "IVA 15% acreditable compras", "vat_purchase", "purchase", 15, False, "11401000", "Ley 822 LCT, art. 109 y 115"),
    ("IVA-0", "IVA 0% (exportaciones)", "vat_sale", "sale", 0, False, "21501000", "Ley 822 LCT, art. 109 (exportaciones)"),
    ("EXENTO", "Exento de IVA", "vat_sale", "both", 0, False, None, "Ley 822 LCT, art. 127 (exenciones)"),
    ("RET-IR-2", "Retención IR 2% compras de bienes y servicios", "withholding_ir", "purchase", 2, True, "21503000", "Ley 822 LCT art. 44; Reglamento art. 25"),
    ("RET-IR-10", "Retención IR 10% servicios profesionales (pers. naturales)", "withholding_ir", "purchase", 10, True, "21505000", "Ley 822 LCT art. 44; Reglamento art. 25"),
    ("RET-IR-2-V", "Retención IR 2% sufrida en ventas (a favor)", "withholding_ir", "sale", 2, True, "11402000", "Retenciones a cuenta del anticipo/IR anual"),
    ("RET-IMI-1", "Retención municipal 1% (IMI)", "withholding_municipal", "purchase", 1, True, "21506000", "Plan de Arbitrios Municipal (verificar por municipio)"),
    ("IMI-1", "Impuesto municipal sobre ingresos 1%", "municipal", "sale", 1, False, "21506000", "Plan de Arbitrios Municipal (verificar por municipio)"),
    ("INSS-LAB", "INSS laboral 7%", "payroll", "payroll", 7, True, "21601000", "Ley 539 y Decreto 06-2019 (verificar: algunas fuentes citan 7.5%)"),
    ("INSS-PAT", "INSS patronal 21.5% (<50 trabajadores)", "payroll", "payroll", Decimal("21.5"), False, "21601000", "Decreto 06-2019; 22.5% con 50 o más trabajadores"),
    ("INATEC", "Aporte INATEC 2%", "payroll", "payroll", 2, False, "21602000", "Decreto 40-94, aporte del 2% sobre planilla"),
]

# Tipo de cambio oficial BCN: deslizamiento 0% desde 2024; C$36.6243 por US$ (verificar diariamente en bcn.gob.ni)
OFFICIAL_RATE_USD = Decimal("36.6243")


def ensure_currencies(db: Session):
    for code, name, sym in (("NIO", "Córdoba nicaragüense", "C$"), ("USD", "Dólar estadounidense", "US$")):
        if not db.scalar(select(Currency).where(Currency.code == code)):
            db.add(Currency(code=code, name=name, symbol=sym))
    db.flush()


def ensure_roles(db: Session):
    for code, r in DEFAULT_ROLES.items():
        role = db.scalar(select(Role).where(Role.code == code))
        if not role:
            db.add(Role(code=code, name=r["name"], description=r["description"], permissions=r["permissions"], is_system=True))
        elif code == "superadmin":
            role.permissions = r["permissions"]
        else:
            from ..core.permissions import NEW_IN_V05, NEW_IN_V07
            have = set(role.permissions or [])
            if role.is_system and not have & set(HR_PERMISSIONS):
                # actualización v0.5: agrega los permisos de RR. HH. que el rol predefinido trae por defecto
                role.permissions = list(role.permissions or []) + [p for p in r["permissions"] if p in HR_PERMISSIONS]
            if not have & set(NEW_IN_V05):  # rol creado antes de v0.5: recibe una vez los permisos de Finanzas/Bóveda/Documentos
                role.permissions = list(role.permissions or []) + [p for p in r["permissions"] if p in NEW_IN_V05]
            have = set(role.permissions or [])
            if role.is_system and not have & set(NEW_IN_V07):  # v0.7: crédito/descuentos del POS y devoluciones
                role.permissions = list(role.permissions or []) + [p for p in r["permissions"] if p in NEW_IN_V07]
    db.flush()


def account_by_code(db: Session, cid: int, code: str) -> Account | None:
    return db.scalar(select(Account).where(Account.company_id == cid, Account.code == code))


def create_company(db: Session, *, name: str, legal_name=None, ruc=None, address=None, phone=None, email=None,
                   is_demo=False, catalog_bytes: bytes | None = None, years=(date.today().year,)) -> tuple[Company, dict]:
    ensure_currencies(db)
    ensure_roles(db)
    company = Company(name=name, legal_name=legal_name or name, ruc=ruc, address=address, phone=phone, email=email,
                      is_demo=is_demo, settings=DEFAULT_SETTINGS)
    company.branches.append(Branch(code="MAT", name="Casa Matriz"))
    db.add(company)
    db.flush()
    parsed = catalog.parse_catalog(catalog_bytes or DEFAULT_CATALOG.read_bytes())
    stats = catalog.load_catalog(db, company.id, parsed)
    for code, jname, jtype, acc in DEFAULT_JOURNALS:
        db.add(Journal(company_id=company.id, code=code, name=jname, journal_type=jtype))
    for code, tname, kind, scope, rate, wh, acc_code, basis in DEFAULT_TAXES:
        acc = account_by_code(db, company.id, acc_code) if acc_code else None
        db.add(Tax(company_id=company.id, code=code, name=tname, tax_kind=kind, scope=scope, rate=Decimal(str(rate)),
                   is_withholding=wh, account_id=acc.id if acc else None, legal_basis=basis))
    for y in years:
        ensure_fiscal_year(db, company.id, y)
    db.add(ExchangeRate(company_id=company.id, currency_code="USD", date=date(min(years), 1, 1), rate=OFFICIAL_RATE_USD,
                        source="BCN (deslizamiento 0%)"))
    db.flush()
    from .apps import ensure_company_apps
    ensure_company_apps(db, company)
    return company, {"catalog": stats, "analysis": parsed.summary(), "issues": [i.as_dict() for i in parsed.issues]}


def setting_account(db: Session, company: Company, key: str) -> Account:
    from ..core.errors import BusinessError

    code = (company.settings or {}).get("accounts", {}).get(key) or DEFAULT_ACCOUNTS.get(key)
    acc = account_by_code(db, company.id, code) if code else None
    if not acc:
        raise BusinessError(f"Configure la cuenta por defecto '{key}' en la configuración de la empresa")
    return acc
