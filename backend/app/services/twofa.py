"""Verificación en dos pasos (2FA) con códigos TOTP (RFC 6238): Google Authenticator, Microsoft Authenticator, Authy…

El secreto se guarda cifrado; los códigos de recuperación, solo como hash. Cada código TOTP se acepta una sola vez.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from ..core.config import get_settings
from ..core.errors import BusinessError
from ..models import User

STEP = 30
DIGITS = 6
ISSUER = "SyStra ERP"


def _fernet() -> Fernet:
    key = hashlib.sha256(("totp:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _enc(v: str) -> str:
    return _fernet().encrypt(v.encode()).decode()


def _dec(v: str | None) -> str | None:
    if not v:
        return None
    try:
        return _fernet().decrypt(v.encode()).decode()
    except InvalidToken:
        return None


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return str(code).zfill(DIGITS)


def current_step(t: float | None = None) -> int:
    return int((t if t is not None else time.time()) // STEP)


def otpauth_uri(email: str, secret: str) -> str:
    return f"otpauth://totp/{quote(ISSUER)}:{quote(email)}?secret={secret}&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


def _hash_recovery(code: str) -> str:
    norm = code.replace("-", "").replace(" ", "").upper()
    return hashlib.sha256(("recovery:" + get_settings().secret_key + ":" + norm).encode()).hexdigest()


def new_recovery_codes(user: User, n: int = 8) -> list[str]:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes = ["-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2)) for _ in range(n)]
    user.totp_recovery = [_hash_recovery(c) for c in codes]
    return codes


def _check_totp(user: User, secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == DIGITS):
        return False
    now = current_step()
    for step in (now - 1, now, now + 1):  # tolera ±30 s de desfase de reloj
        if hmac.compare_digest(totp(secret, step), code):
            if user.totp_last_step and step <= user.totp_last_step:
                return False  # código ya usado
            user.totp_last_step = step
            return True
    return False


def verify(user: User, code: str, allow_recovery=True) -> str | None:
    """Devuelve "totp" o "recovery" si el código es válido (y lo consume); None si no."""
    secret = _dec(user.totp_secret)
    if secret and _check_totp(user, secret, code):
        return "totp"
    if allow_recovery and user.totp_recovery:
        h = _hash_recovery(code or "")
        if h in user.totp_recovery:
            user.totp_recovery = [x for x in user.totp_recovery if x != h]
            return "recovery"
    return None


def start_setup(user: User) -> dict:
    if user.totp_enabled:
        raise BusinessError("La verificación en dos pasos ya está activa; desactívela antes de configurar otro dispositivo")
    secret = new_secret()
    user.totp_secret = _enc(secret)
    user.totp_last_step = None
    return {"secret": secret, "otpauth_uri": otpauth_uri(user.email, secret), "issuer": ISSUER}


def enable(user: User, code: str) -> list[str]:
    secret = _dec(user.totp_secret)
    if user.totp_enabled:
        raise BusinessError("La verificación en dos pasos ya está activa")
    if not secret:
        raise BusinessError("Inicie primero la configuración (escanee el código QR)")
    if not _check_totp(user, secret, code):
        raise BusinessError("Código incorrecto. Verifique la hora de su teléfono e intente con el código actual")
    user.totp_enabled = True
    return new_recovery_codes(user)


def disable(user: User):
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_recovery = None
    user.totp_last_step = None
