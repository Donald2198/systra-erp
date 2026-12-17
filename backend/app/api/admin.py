"""Administración: empresas, sucursales, usuarios, roles, bitácora y respaldos."""
import json
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import Base, get_db
from ..core.deps import Ctx, current_user, require, require_app
from ..core.errors import BusinessError, Forbidden, NotFound
from ..core.permissions import PERMISSIONS
from ..core.security import hash_password, validate_password_strength
from ..models import AuditLog, Branch, Company, Role, User, UserCompany
from ..services import setup
from .common import to_dict

router = APIRouter(tags=["Administración"])


# ------------------------------------------------------------------ empresas
class CompanyIn(BaseModel):
    name: str
    legal_name: str | None = None
    ruc: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None


@router.post("/companies")
def create_company(name: str = Form(...), legal_name: str | None = Form(None), ruc: str | None = Form(None),
                   address: str | None = Form(None), phone: str | None = Form(None), email: str | None = Form(None),
                   catalog_file: UploadFile | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Crea una empresa con su configuración contable. Si no se envía catálogo se usa el catálogo base."""
    if not user.is_superadmin:
        raise Forbidden("Solo el superadministrador puede crear empresas")
    content = catalog_file.file.read() if catalog_file and catalog_file.filename else None
    company, info = setup.create_company(db, name=name, legal_name=legal_name, ruc=ruc, address=address, phone=phone,
                                         email=email, catalog_bytes=content, years=(date.today().year,))
    db.add(UserCompany(user_id=user.id, company_id=company.id, role_id=db.scalar(select(Role.id).where(Role.code == "superadmin"))))
    db.commit()
    return {"company": to_dict(company), **info}


@router.get("/company")
def get_company(ctx: Ctx = Depends(require("dashboard.read"))):
    return to_dict(ctx.company, branches=[to_dict(b) for b in ctx.company.branches])


@router.put("/company")
def update_company(data: dict, ctx: Ctx = Depends(require("settings.manage"))):
    c = ctx.company
    for k in ("name", "legal_name", "ruc", "address", "phone", "email"):
        if k in data:
            setattr(c, k, data[k])
    if "settings" in data and isinstance(data["settings"], dict):
        new = dict(c.settings or {})
        for k, v in data["settings"].items():
            if k == "accounts":
                for key, code in v.items():
                    if not setup.account_by_code(ctx.db, c.id, code):
                        raise BusinessError(f"La cuenta {code} no existe en el catálogo")
                new["accounts"] = {**new.get("accounts", {}), **v}
            else:
                new[k] = v
        c.settings = new
    ctx.db.commit()
    return to_dict(c)


@router.post("/branches")
def create_branch(data: dict, ctx: Ctx = Depends(require("settings.manage"))):
    if not data.get("code") or not data.get("name"):
        raise BusinessError("Código y nombre son obligatorios")
    b = Branch(company_id=ctx.company_id, code=data["code"], name=data["name"], address=data.get("address"))
    ctx.db.add(b)
    ctx.db.commit()
    return to_dict(b)


@router.put("/branches/{bid}")
def update_branch(bid: int, data: dict, ctx: Ctx = Depends(require("settings.manage"))):
    b = ctx.db.get(Branch, bid)
    if not b or b.company_id != ctx.company_id:
        raise NotFound("Sucursal")
    for k in ("code", "name", "address", "active"):
        if k in data:
            setattr(b, k, data[k])
    ctx.db.commit()
    return to_dict(b)


# ------------------------------------------------------------------ usuarios y roles
@router.get("/permissions")
def permissions(_: User = Depends(current_user)):
    return [{"code": k, "name": v, "module": k.split(".")[0]} for k, v in PERMISSIONS.items()]


@router.get("/roles")
def roles(ctx: Ctx = Depends(require("users.manage"))):
    return [to_dict(r) for r in ctx.db.scalars(select(Role).order_by(Role.id))]


class RoleIn(BaseModel):
    code: str
    name: str
    description: str | None = None
    permissions: list[str]


@router.post("/roles")
def create_role(data: RoleIn, ctx: Ctx = Depends(require("users.manage"))):
    bad = [p for p in data.permissions if p not in PERMISSIONS]
    if bad:
        raise BusinessError(f"Permisos inválidos: {bad}")
    if ctx.db.scalar(select(Role).where(Role.code == data.code)):
        raise BusinessError("Ya existe un rol con ese código")
    r = Role(code=data.code, name=data.name, description=data.description, permissions=data.permissions)
    ctx.db.add(r)
    ctx.db.commit()
    return to_dict(r)


@router.put("/roles/{rid}")
def update_role(rid: int, data: RoleIn, ctx: Ctx = Depends(require("users.manage"))):
    r = ctx.db.get(Role, rid)
    if not r:
        raise NotFound("Rol")
    if r.code == "superadmin":
        raise BusinessError("El rol Superadministrador no se puede modificar")
    bad = [p for p in data.permissions if p not in PERMISSIONS]
    if bad:
        raise BusinessError(f"Permisos inválidos: {bad}")
    r.name, r.description, r.permissions = data.name, data.description, data.permissions
    ctx.db.commit()
    return to_dict(r)


@router.get("/users")
def users(ctx: Ctx = Depends(require("users.manage"))):
    rows = ctx.db.execute(select(User, UserCompany, Role).join(UserCompany, UserCompany.user_id == User.id)
                          .join(Role, Role.id == UserCompany.role_id).where(UserCompany.company_id == ctx.company_id).order_by(User.id))
    return [to_dict(u, exclude={"password_hash"}, role_id=r.id, role=r.name, branch_id=m.branch_id) for u, m, r in rows]


class UserIn(BaseModel):
    email: str
    full_name: str
    password: str | None = None
    role_id: int
    branch_id: int | None = None
    active: bool = True


@router.post("/users")
def create_user(data: UserIn, ctx: Ctx = Depends(require("users.manage"))):
    email = data.email.strip().lower()
    if "@" not in email:
        raise BusinessError("Correo inválido")
    role = ctx.db.get(Role, data.role_id)
    if not role:
        raise NotFound("Rol")
    if role.code == "superadmin" and not ctx.user.is_superadmin:
        raise Forbidden("Solo un superadministrador puede asignar ese rol")
    u = ctx.db.scalar(select(User).where(User.email == email))
    if u is None:
        if not data.password:
            raise BusinessError("Indique una contraseña para el nuevo usuario")
        validate_password_strength(data.password)
        u = User(email=email, full_name=data.full_name, password_hash=hash_password(data.password), active=data.active)
        ctx.db.add(u)
        ctx.db.flush()
    elif ctx.db.scalar(select(UserCompany).where(UserCompany.user_id == u.id, UserCompany.company_id == ctx.company_id)):
        raise BusinessError("El usuario ya tiene acceso a esta empresa")
    ctx.db.add(UserCompany(user_id=u.id, company_id=ctx.company_id, role_id=role.id, branch_id=data.branch_id))
    ctx.db.commit()
    return to_dict(u, exclude={"password_hash"})


@router.put("/users/{uid}")
def update_user(uid: int, data: UserIn, ctx: Ctx = Depends(require("users.manage"))):
    m = ctx.db.scalar(select(UserCompany).where(UserCompany.user_id == uid, UserCompany.company_id == ctx.company_id))
    if not m:
        raise NotFound("Usuario")
    u = m.user
    if u.id == ctx.user.id and not data.active:
        raise BusinessError("No puede desactivar su propio usuario")
    role = ctx.db.get(Role, data.role_id)
    if role.code == "superadmin" and not ctx.user.is_superadmin:
        raise Forbidden("Solo un superadministrador puede asignar ese rol")
    u.full_name, u.active = data.full_name, data.active
    m.role_id, m.branch_id = data.role_id, data.branch_id
    if data.password:
        validate_password_strength(data.password)
        u.password_hash = hash_password(data.password)
    ctx.db.commit()
    return to_dict(u, exclude={"password_hash"})


@router.delete("/users/{uid}")
def remove_user(uid: int, ctx: Ctx = Depends(require("users.manage"))):
    if uid == ctx.user.id:
        raise BusinessError("No puede quitarse acceso a sí mismo")
    m = ctx.db.scalar(select(UserCompany).where(UserCompany.user_id == uid, UserCompany.company_id == ctx.company_id))
    if not m:
        raise NotFound("Usuario")
    ctx.db.delete(m)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ bitácora
@router.get("/audit", dependencies=[Depends(require_app("auditoria"))])
def audit_logs(model: str | None = None, action: str | None = None, user_id: int | None = None, q: str | None = None,
               date_from: date | None = None, date_to: date | None = None, limit: int = Query(200, le=2000), offset: int = 0,
               ctx: Ctx = Depends(require("audit.read"))):
    s = select(AuditLog).where(AuditLog.company_id == ctx.company_id)
    if model:
        s = s.where(AuditLog.model == model)
    if action:
        s = s.where(AuditLog.action == action)
    if user_id:
        s = s.where(AuditLog.user_id == user_id)
    if q:
        s = s.where(AuditLog.summary.ilike(f"%{q}%"))
    if date_from:
        s = s.where(AuditLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        s = s.where(AuditLog.created_at <= datetime.combine(date_to, datetime.max.time()))
    total = ctx.db.scalar(select(func.count()).select_from(s.subquery()))
    rows = ctx.db.scalars(s.order_by(AuditLog.id.desc()).limit(limit).offset(offset))
    return {"total": total, "items": [to_dict(r) for r in rows]}


# ------------------------------------------------------------------ respaldos
def _json_default(o):
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    return str(o)


@router.get("/backup")
def backup(ctx: Ctx = Depends(require("settings.manage"))):
    """Respaldo lógico completo de la empresa en JSON (todas las tablas con company_id + detalle relacionado)."""
    from ..core import audit

    data = {"generated_at": datetime.now().isoformat(), "company": to_dict(ctx.company), "tables": {}}
    company_tables = [t for t in Base.metadata.sorted_tables if "company_id" in t.c and t.name not in ("user_companies",)]
    for t in company_tables:
        data["tables"][t.name] = [dict(r._mapping) for r in ctx.db.execute(t.select().where(t.c.company_id == ctx.company_id))]
    for child, fk, parent in (("journal_lines", None, None), ("invoice_lines", "invoice_id", "invoices"),
                              ("payment_allocations", "payment_id", "payments"), ("budget_lines", "budget_id", "budgets"),
                              ("bank_statement_lines", "statement_id", "bank_statements"), ("depreciation_lines", "asset_id", "fixed_assets")):
        if not fk:
            continue
        ct, pt = Base.metadata.tables[child], Base.metadata.tables[parent]
        ids = select(pt.c.id).where(pt.c.company_id == ctx.company_id)
        data["tables"][child] = [dict(r._mapping) for r in ctx.db.execute(ct.select().where(ct.c[fk].in_(ids)))]
    audit.log(ctx.db, "backup", "Company", ctx.company_id, "Descarga de respaldo de la empresa")
    ctx.db.commit()
    body = json.dumps(data, default=_json_default, ensure_ascii=False, indent=1)
    fn = f"respaldo_{ctx.company.name.replace(' ', '_')}_{date.today()}.json"
    from urllib.parse import quote
    return Response(body, media_type="application/json", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})
