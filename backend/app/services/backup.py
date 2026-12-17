"""Respaldo lógico (JSON) de una empresa y restauración como EMPRESA NUEVA.

La restauración nunca sobrescribe datos existentes: crea una empresa nueva y vuelve a insertar cada registro con
identificadores nuevos, reasignando todas las referencias entre tablas. Así se puede verificar lo restaurado y,
si todo está bien, seguir trabajando en ella (o compararla contra la original).
"""
import base64
import json
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, LargeBinary, Numeric, select, update
from sqlalchemy.orm import Session

from ..core.db import Base
from ..core.errors import BusinessError
from ..models import Company, Role, User, UserCompany

FORMAT = "systra-backup/2"
# Tablas hijas sin company_id: (tabla, columna FK al padre, tabla padre)
CHILD_TABLES = [("invoice_lines", "invoice_id", "invoices"), ("payment_allocations", "payment_id", "payments"),
                ("budget_lines", "budget_id", "budgets"), ("bank_statement_lines", "statement_id", "bank_statements"),
                ("depreciation_lines", "asset_id", "fixed_assets")]
SKIP = {"user_companies"}  # los accesos de usuarios no viajan en el respaldo
GLOBAL_TABLES = {"users", "currencies", "roles", "companies"}


def _default(o):
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, (bytes, bytearray, memoryview)):
        return {"__b64__": base64.b64encode(bytes(o)).decode()}
    return str(o)


def _company_tables():
    return [t for t in Base.metadata.sorted_tables if "company_id" in t.c and t.name not in SKIP]


def export_company(db: Session, company: Company) -> str:
    from ..api.common import to_dict

    data = {"format": FORMAT, "generated_at": datetime.now().isoformat(), "company": to_dict(company), "tables": {}}
    for t in _company_tables():
        data["tables"][t.name] = [dict(r._mapping) for r in db.execute(t.select().where(t.c.company_id == company.id))]
    for child, fk, parent in CHILD_TABLES:
        ct, pt = Base.metadata.tables[child], Base.metadata.tables[parent]
        ids = select(pt.c.id).where(pt.c.company_id == company.id)
        data["tables"][child] = [dict(r._mapping) for r in db.execute(ct.select().where(ct.c[fk].in_(ids)))]
    return json.dumps(data, default=_default, ensure_ascii=False, indent=1)


def _convert(col, v):
    if v is None:
        return None
    if isinstance(v, dict) and "__b64__" in v and isinstance(col.type, LargeBinary):
        return base64.b64decode(v["__b64__"])
    if isinstance(col.type, LargeBinary) and isinstance(v, str):
        return None  # respaldos v1 guardaban binarios como texto: no recuperables
    if isinstance(col.type, DateTime) and isinstance(v, str):
        return datetime.fromisoformat(v)
    if isinstance(col.type, Date) and isinstance(v, str):
        return date.fromisoformat(v[:10])
    if isinstance(col.type, Numeric) and isinstance(v, (str, int, float)):
        return Decimal(str(v))
    return v


def restore_as_new_company(db: Session, raw: bytes, user: User, name: str | None = None) -> dict:
    try:
        data = json.loads(raw.decode("utf-8"))
        src_company, tables = data["company"], data["tables"]
    except Exception:
        raise BusinessError("El archivo no es un respaldo válido de SyStra (JSON)")
    known = {t.name for t in Base.metadata.sorted_tables}
    unknown = [n for n in tables if n not in known]
    comp_cols = Base.metadata.tables["companies"].c
    company = Company(**{k: _convert(comp_cols[k], v) for k, v in src_company.items() if k in comp_cols and k not in ("id", "created_at", "updated_at")})
    company.name = (name or f"{src_company.get('name', 'Empresa')} (restaurada {date.today():%d/%m/%Y})")[:160]
    db.add(company)
    db.flush()
    idmap: dict[str, dict] = {"companies": {src_company.get("id"): company.id}}
    existing_users = set(db.scalars(select(User.id)))
    deferred = []  # (tabla, nuevo_id, columna, id_viejo, tabla_referida)
    counts = {}
    order = [t for t in Base.metadata.sorted_tables if t.name in tables]
    for t in order:
        rows = tables[t.name]
        idmap.setdefault(t.name, {})
        fks = {}
        for col in t.c:
            for fk in col.foreign_keys:
                fks[col.name] = fk.column.table.name
        for r in rows:
            vals = {}
            later = []
            for k, v in r.items():
                if k not in t.c or k == "id":
                    continue
                col = t.c[k]
                v = _convert(col, v)
                if k == "company_id":
                    v = company.id
                elif k in fks and v is not None:
                    ref = fks[k]
                    if ref == "users":
                        v = v if v in existing_users else None
                    elif ref in ("currencies", "roles"):
                        pass
                    elif ref in idmap and v in idmap[ref] and ref != t.name:
                        v = idmap[ref][v]
                    else:
                        later.append((k, v, ref))
                        v = None
                vals[k] = v
            if t.name == "audit_logs":
                vals["company_id"] = company.id
            res = db.execute(t.insert().values(**vals))
            new_id = res.inserted_primary_key[0] if res.inserted_primary_key else None
            if "id" in r:
                idmap[t.name][r["id"]] = new_id
            for k, v, ref in later:
                deferred.append((t, new_id, k, v, ref))
        counts[t.name] = len(rows)
    missing = 0
    for t, new_id, col, old, ref in deferred:
        nv = idmap.get(ref, {}).get(old)
        if nv is None:
            missing += 1
            if not t.c[col].nullable:
                raise BusinessError(f"Respaldo inconsistente: {t.name}.{col} apunta a un registro inexistente")
            continue
        db.execute(update(t).where(t.c.id == new_id).values({col: nv}))
    role_id = db.scalar(select(Role.id).where(Role.code == "superadmin"))
    db.add(UserCompany(user_id=user.id, company_id=company.id, role_id=role_id))
    db.flush()
    return {"company_id": company.id, "company_name": company.name, "rows": counts, "total_rows": sum(counts.values()),
            "unresolved_references": missing, "ignored_tables": unknown, "format": data.get("format", "systra-backup/1")}
