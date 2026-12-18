from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit
from ..core.db import get_db
from ..core.deps import current_user
from ..core.errors import BusinessError
from ..core.permissions import PERMISSIONS
from ..core.security import (
    create_access_token, create_mfa_token, decode_mfa_token, hash_password, validate_password_strength, verify_password,
)
from ..services import twofa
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
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "is_superadmin": user.is_superadmin, "companies": companies,
            "totp_enabled": bool(user.totp_enabled)}


def _fail(db: Session, user: User | None, now: datetime, what="Intento fallido de acceso"):
    if user:
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        audit.log(db, "login_failed", "User", user.id, f"{what} {user.email}")
        db.commit()


def _check_lock(user: User | None, now: datetime):
    if user and user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        raise BusinessError("Usuario bloqueado temporalmente por intentos fallidos. Intente más tarde.", "locked", 423)


def _grant(db: Session, user: User, now: datetime, how="") -> dict:
    user.failed_logins = 0
    user.locked_until = None
    user.last_login = now
    audit.log(db, "login", "User", user.id, f"Inicio de sesión {user.email}{how}")
    db.commit()
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "user": _me(db, user)}


@router.post("/login")
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.strip().lower()).first()
    now = datetime.now(timezone.utc)
    ip = request.client.host if request.client else None
    _check_lock(user, now)
    if user:
        audit.current_actor.set({"user_id": user.id, "email": user.email, "ip": ip})
    if not user or not user.active or not verify_password(data.password, user.password_hash):
        _fail(db, user, now)
        raise BusinessError("Credenciales inválidas", "unauthorized", 401)
    if user.totp_enabled:
        # contraseña correcta: falta el segundo paso (código de la app autenticadora o de recuperación)
        return {"mfa_required": True, "mfa_token": create_mfa_token(user.id), "email": user.email}
    return _grant(db, user, now)


class Login2faIn(BaseModel):
    mfa_token: str
    code: str


@router.post("/login/2fa")
def login_2fa(data: Login2faIn, request: Request, db: Session = Depends(get_db)):
    uid = decode_mfa_token(data.mfa_token)
    user = db.get(User, uid) if uid else None
    if not user or not user.active or not user.totp_enabled:
        raise BusinessError("La verificación expiró; vuelva a ingresar su contraseña", "unauthorized", 401)
    now = datetime.now(timezone.utc)
    _check_lock(user, now)
    audit.current_actor.set({"user_id": user.id, "email": user.email, "ip": request.client.host if request.client else None})
    how = twofa.verify(user, data.code)
    if not how:
        _fail(db, user, now, "Código de verificación incorrecto")
        raise BusinessError("Código de verificación incorrecto", "unauthorized", 401)
    return _grant(db, user, now, " (2FA)" if how == "totp" else " (2FA con código de recuperación)")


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



# ------------------------------------------------------------------ verificación en dos pasos (2FA)
class CodeIn(BaseModel):
    code: str


class Disable2faIn(BaseModel):
    password: str
    code: str


@router.get("/2fa")
def twofa_status(user: User = Depends(current_user)):
    return {"enabled": bool(user.totp_enabled), "recovery_codes_left": len(user.totp_recovery or []) if user.totp_enabled else 0}


@router.post("/2fa/setup")
def twofa_setup(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = twofa.start_setup(user)
    db.commit()
    return out


@router.post("/2fa/enable")
def twofa_enable(data: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    codes = twofa.enable(user, data.code)
    audit.log(db, "2fa_enable", "User", user.id, "Verificación en dos pasos activada")
    db.commit()
    return {"enabled": True, "recovery_codes": codes}


@router.post("/2fa/disable")
def twofa_disable(data: Disable2faIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_enabled:
        raise BusinessError("La verificación en dos pasos no está activa")
    if not verify_password(data.password, user.password_hash) or not twofa.verify(user, data.code):
        db.commit()
        raise BusinessError("Contraseña o código incorrectos")
    twofa.disable(user)
    audit.log(db, "2fa_disable", "User", user.id, "Verificación en dos pasos desactivada")
    db.commit()
    return {"enabled": False}


@router.post("/2fa/recovery-codes")
def twofa_new_codes(data: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.totp_enabled:
        raise BusinessError("La verificación en dos pasos no está activa")
    if twofa.verify(user, data.code, allow_recovery=False) != "totp":
        db.commit()
        raise BusinessError("Código incorrecto")
    codes = twofa.new_recovery_codes(user)
    audit.log(db, "2fa_recovery", "User", user.id, "Nuevos códigos de recuperación 2FA")
    db.commit()
    return {"recovery_codes": codes}
