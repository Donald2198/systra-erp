from dataclasses import dataclass, field

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..models import Company, User, UserCompany
from .audit import current_actor
from .db import get_db
from .errors import BusinessError, Forbidden
from .permissions import PERMISSIONS
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class Ctx:
    db: Session
    user: User
    company: Company
    permissions: set[str] = field(default_factory=set)
    branch_id: int | None = None

    @property
    def company_id(self) -> int:
        return self.company.id

    def can(self, perm: str) -> bool:
        return self.user.is_superadmin or perm in self.permissions

    def scope(self, branch_id: int | None) -> int | None:
        """Sucursal efectiva: un usuario restringido a una sucursal solo opera y consulta la suya."""
        return self.branch_id or branch_id

    def check_branch(self, obj, label: str = "Registro"):
        if self.branch_id and getattr(obj, "branch_id", None) != self.branch_id:
            raise Forbidden(f"{label} de otra sucursal: su usuario está restringido a su sucursal asignada")
        return obj

    def require(self, perm: str):
        if not self.can(perm):
            raise Forbidden(f"Permiso requerido: {PERMISSIONS.get(perm, perm)}")


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    token = creds.credentials if creds else request.query_params.get("token")
    uid = decode_token(token) if token else None
    user = db.get(User, uid) if uid else None
    if not user or not user.active:
        raise BusinessError("Sesión inválida o expirada", "unauthorized", 401)
    current_actor.set({"user_id": user.id, "email": user.email, "ip": request.client.host if request.client else None})
    return user


def company_ctx(request: Request, x_company_id: int | None = Header(default=None), user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> Ctx:
    cid = x_company_id or request.query_params.get("company_id")
    if not cid:
        raise BusinessError("Debe indicar la empresa (encabezado X-Company-Id)", "company_required", 400)
    cid = int(cid)
    membership = db.query(UserCompany).filter_by(user_id=user.id, company_id=cid).first()
    company = db.get(Company, cid)
    if not company or (not membership and not user.is_superadmin):
        raise Forbidden("No tiene acceso a esta empresa")
    perms = set(membership.role.permissions) if membership else set(PERMISSIONS)
    actor = current_actor.get() or {}
    current_actor.set({**actor, "company_id": cid})
    return Ctx(db=db, user=user, company=company, permissions=perms, branch_id=membership.branch_id if membership else None)


def require(perm: str):
    def _dep(ctx: Ctx = Depends(company_ctx)) -> Ctx:
        ctx.require(perm)
        return ctx

    return _dep


def require_app(code: str):
    """Bloquea la API de una aplicación desactivada o no instalada en la empresa."""
    def _dep(ctx: Ctx = Depends(company_ctx)) -> Ctx:
        from ..core.apps import APP_BY_CODE
        from ..services.apps import is_active

        if not is_active(ctx.db, ctx.company_id, code):
            raise BusinessError(f"La aplicación «{APP_BY_CODE[code]['name']}» no está activa en esta empresa", "app_inactive", 403)
        return ctx

    return _dep
