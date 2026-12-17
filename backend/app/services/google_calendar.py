"""Integración con Google Calendar / Google Meet (OAuth 2.0 por usuario).

Configuración (variables de entorno, opcionales):
  SYSTRA_GOOGLE_CLIENT_ID, SYSTRA_GOOGLE_CLIENT_SECRET  -> credenciales OAuth "Aplicación web" de Google Cloud
  SYSTRA_GOOGLE_REDIRECT_URI                             -> opcional; por defecto <url del sitio>/api/v1/calendar/google/callback

Sin credenciales, el Calendario funciona igual y la videollamada se agrega con «Crear sala en Google Meet»
(meet.google.com/new) y pegando el enlace, o con la plantilla de Google Calendar.
"""
import base64
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import BusinessError
from ..models.calendar import CalendarEvent, GoogleAccount

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/calendar.events"]
TIMEZONE = "America/Managua"


class GoogleSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SYSTRA_GOOGLE_", env_file=".env", extra="ignore")
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = ""


def gsettings() -> GoogleSettings:
    return GoogleSettings()


def configured() -> bool:
    s = gsettings()
    return bool(s.client_id and s.client_secret)


def http() -> httpx.Client:
    """Cliente HTTP (reemplazable en pruebas)."""
    return httpx.Client(timeout=20)


# ------------------------------------------------------------------ cifrado de tokens
def _fernet() -> Fernet:
    key = hashlib.sha256(("google-tokens:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def enc(v: str | None) -> str | None:
    return _fernet().encrypt(v.encode()).decode() if v else None


def dec(v: str | None) -> str | None:
    if not v:
        return None
    try:
        return _fernet().decrypt(v.encode()).decode()
    except InvalidToken:
        return None


# ------------------------------------------------------------------ OAuth
def redirect_uri(base_url: str) -> str:
    return gsettings().redirect_uri or base_url.rstrip("/") + "/api/v1/calendar/google/callback"


def make_state(user_id: int, company_id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=15)
    return jwt.encode({"sub": str(user_id), "cid": company_id, "purpose": "google", "exp": exp}, get_settings().secret_key,
                      algorithm="HS256")


def read_state(state: str) -> tuple[int, int]:
    try:
        p = jwt.decode(state, get_settings().secret_key, algorithms=["HS256"])
        if p.get("purpose") != "google":
            raise ValueError
        return int(p["sub"]), int(p["cid"])
    except (JWTError, KeyError, ValueError):
        raise BusinessError("Solicitud de conexión con Google inválida o vencida; inténtelo de nuevo", "google_state")


def auth_url(state: str, redirect: str) -> str:
    if not configured():
        raise BusinessError("La conexión con Google no está configurada en el servidor (faltan SYSTRA_GOOGLE_CLIENT_ID y "
                            "SYSTRA_GOOGLE_CLIENT_SECRET). Use la opción de enlace manual de Google Meet.", "google_not_configured")
    q = {"client_id": gsettings().client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
         "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state}
    return AUTH_URL + "?" + urlencode(q)


def _check(r: httpx.Response, what: str) -> dict:
    if r.status_code >= 400:
        try:
            err = r.json().get("error")
            msg = err.get("message") if isinstance(err, dict) else (r.json().get("error_description") or err)
        except Exception:  # noqa: BLE001
            msg = r.text[:200]
        raise BusinessError(f"Google rechazó la operación ({what}): {msg}", "google_error", 502)
    return r.json() if r.content else {}


def connect(db: Session, user_id: int, code: str, redirect: str) -> GoogleAccount:
    s = gsettings()
    with http() as c:
        tok = _check(c.post(TOKEN_URL, data={"code": code, "client_id": s.client_id, "client_secret": s.client_secret,
                                              "redirect_uri": redirect, "grant_type": "authorization_code"}), "token")
        info = _check(c.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok['access_token']}"}), "perfil")
    acct = db.scalar(select(GoogleAccount).where(GoogleAccount.user_id == user_id))
    refresh = tok.get("refresh_token") or (dec(acct.refresh_token_enc) if acct else None)
    if not refresh:
        raise BusinessError("Google no entregó permiso permanente; quite el acceso de SyStra en su cuenta de Google y conecte de nuevo")
    if not acct:
        acct = GoogleAccount(user_id=user_id, refresh_token_enc="")
        db.add(acct)
    acct.email = info.get("email")
    acct.refresh_token_enc = enc(refresh)
    acct.access_token_enc = enc(tok["access_token"])
    acct.expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(tok.get("expires_in", 3600)) - 60)
    acct.scopes = (tok.get("scope") or "").split()
    db.flush()
    return acct


def disconnect(db: Session, acct: GoogleAccount):
    token = dec(acct.refresh_token_enc)
    if token:
        try:
            with http() as c:
                c.post(REVOKE_URL, data={"token": token})
        except httpx.HTTPError:
            pass
    db.delete(acct)
    db.flush()


def account(db: Session, user_id: int | None) -> GoogleAccount | None:
    return db.scalar(select(GoogleAccount).where(GoogleAccount.user_id == user_id)) if user_id else None


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d and d.tzinfo is None else d


def access_token(db: Session, acct: GoogleAccount) -> str:
    tok = dec(acct.access_token_enc)
    if tok and acct.expires_at and _aware(acct.expires_at) > datetime.now(timezone.utc):
        return tok
    s = gsettings()
    with http() as c:
        r = c.post(TOKEN_URL, data={"refresh_token": dec(acct.refresh_token_enc), "client_id": s.client_id,
                                    "client_secret": s.client_secret, "grant_type": "refresh_token"})
    if r.status_code in (400, 401):
        raise BusinessError("El permiso de Google venció o fue revocado. Vuelva a conectar su cuenta de Google en Calendario.",
                            "google_reauth", 409)
    data = _check(r, "renovar acceso")
    acct.access_token_enc = enc(data["access_token"])
    acct.expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in", 3600)) - 60)
    db.flush()
    return data["access_token"]


# ------------------------------------------------------------------ eventos
def _body(ev: CalendarEvent, with_meet: bool) -> dict:
    if ev.all_day:
        start = {"date": _aware(ev.start_at).astimezone(timezone(timedelta(hours=-6))).date().isoformat()}
        end_d = _aware(ev.end_at).astimezone(timezone(timedelta(hours=-6))).date() + timedelta(days=1)
        end = {"date": end_d.isoformat()}
    else:
        start = {"dateTime": _aware(ev.start_at).isoformat(), "timeZone": TIMEZONE}
        end = {"dateTime": _aware(ev.end_at).isoformat(), "timeZone": TIMEZONE}
    body = {"summary": ev.title, "description": ev.description or "", "location": ev.location or "", "start": start, "end": end,
            "attendees": [{"email": a.email, "displayName": a.name} for a in ev.attendees if a.email],
            "reminders": {"useDefault": ev.reminder_minutes is None,
                          **({"overrides": [{"method": "popup", "minutes": ev.reminder_minutes},
                                            {"method": "email", "minutes": ev.reminder_minutes}]} if ev.reminder_minutes is not None else {})}}
    if with_meet:
        body["conferenceData"] = {"createRequest": {"requestId": uuid.uuid4().hex,
                                                    "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    return body


def _meet_from(data: dict) -> str | None:
    if data.get("hangoutLink"):
        return data["hangoutLink"]
    for ep in (data.get("conferenceData") or {}).get("entryPoints", []):
        if ep.get("entryPointType") == "video":
            return ep.get("uri")
    return None


def push_event(db: Session, acct: GoogleAccount, ev: CalendarEvent, with_meet: bool) -> dict:
    """Crea o actualiza el evento en el Google Calendar del organizador; con with_meet genera la sala de Google Meet.
    Google envía la invitación por correo a los participantes."""
    token = access_token(db, acct)
    headers = {"Authorization": f"Bearer {token}"}
    params = {"conferenceDataVersion": 1, "sendUpdates": "all"}
    body = _body(ev, with_meet and not (ev.meet_provider == "google" and ev.meet_link))
    with http() as c:
        if ev.google_event_id:
            r = c.patch(f"{EVENTS_URL}/{ev.google_event_id}", params=params, json=body, headers=headers)
            if r.status_code in (404, 410):
                ev.google_event_id = None
                r = c.post(EVENTS_URL, params=params, json=_body(ev, with_meet), headers=headers)
        else:
            r = c.post(EVENTS_URL, params=params, json=body, headers=headers)
    data = _check(r, "guardar evento")
    ev.google_event_id = data.get("id")
    ev.google_html_link = data.get("htmlLink")
    link = _meet_from(data)
    if link:
        ev.meet_link, ev.meet_provider = link, "google"
    db.flush()
    return data


def delete_event(db: Session, acct: GoogleAccount, ev: CalendarEvent):
    if not ev.google_event_id:
        return
    token = access_token(db, acct)
    with http() as c:
        r = c.delete(f"{EVENTS_URL}/{ev.google_event_id}", params={"sendUpdates": "all"},
                     headers={"Authorization": f"Bearer {token}"})
    if r.status_code not in (404, 410):
        _check(r, "cancelar evento")
