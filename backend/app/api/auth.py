from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit
from ..core.db import get_db
from ..core.deps import current_user
from ..core.errors import BusinessError
from ..core.permissions import PERMISSIONS
from ..core.security import create_access_token, hash_password, validate_password_strength, verify_password
from ..models import Company, User, UserCompany

router = APIRouter(prefix="/auth", tags=["Autenticación"])
MAX_ATTEMPTS, LOCK_MINUTES = 5, 15


class LoginIn(BaseModel):
    email: str
    password: str


def _me(db: Session, user: User):
    if user.is_superadmin:
        companies = [{"id": c.id, "name": c.name, "is_demo": c.is_demo, "role": "Superadministrador", "permissions": list(PERMISSIONS)}
                     for c in db.query(Company).filter(Company.active.is_(True)).order_by(Company.id)]
    else:
        companies = [{"id": m.company.id, "name": m.company.name, "is_demo": m.company.is_demo, "role": m.role.name,
                      "permissions": m.role.permissions, "branch_id": m.branch_id}
                     for m in db.query(UserCompany).filter_by(user_id=user.id) if m.company.active]
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "is_superadmin": user.is_superadmin, "companies": companies}


@router.post("/login")
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.strip().lower()).first()
    now = datetime.now(timezone.utc)
    ip = request.client.host if request.client else None
    if user and user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        raise BusinessError("Usuario bloqueado temporalmente por intentos fallidos. Intente más tarde.", "locked", 423)
    if not user or not user.active or not verify_password(data.password, user.password_hash):
        if user:
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= MAX_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            audit.current_actor.set({"user_id": user.id, "email": user.email, "ip": ip})
            audit.log(db, "login_failed", "User", user.id, f"Intento fallido de acceso {user.email}")
            db.commit()
        raise BusinessError("Credenciales inválidas", "unauthorized", 401)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login = now
    audit.current_actor.set({"user_id": user.id, "email": user.email, "ip": ip})
    audit.log(db, "login", "User", user.id, f"Inicio de sesión {user.email}")
    db.commit()
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "user": _me(db, user)}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _me(db, user)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/change-password")
def change_password(data: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise BusinessError("La contraseña actual es incorrecta")
    validate_password_strength(data.new_password)
    user.password_hash = hash_password(data.new_password)
    audit.log(db, "password_change", "User", user.id, "Cambio de contraseña")
    db.commit()
    return {"ok": True}
