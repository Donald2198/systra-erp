from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def validate_password_strength(password: str) -> None:
    from .errors import BusinessError

    if len(password) < 8 or password.lower() == password or not any(c.isdigit() for c in password):
        raise BusinessError("La contraseña debe tener al menos 8 caracteres, una mayúscula y un número")


def create_access_token(user_id: int) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=s.access_token_minutes)
    return jwt.encode({"sub": str(user_id), "exp": exp, "typ": "access"}, s.secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> int | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        if payload.get("typ", "access") != "access":
            return None  # p. ej. el token intermedio de la verificación en dos pasos no da acceso
        return int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        return None


def create_mfa_token(user_id: int, minutes: int = 5) -> str:
    """Token intermedio tras validar la contraseña, para enviar el código de verificación en dos pasos."""
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({"sub": str(user_id), "exp": exp, "typ": "mfa"}, get_settings().secret_key, algorithm=ALGORITHM)


def decode_mfa_token(token: str) -> int | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        return int(payload["sub"]) if payload.get("typ") == "mfa" else None
    except (JWTError, KeyError, ValueError):
        return None
