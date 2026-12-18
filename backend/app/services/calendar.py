"""Lógica de la app Calendario: reuniones, participantes, recordatorios, Google Meet y datos de demostración."""
import calendar as _cal
import re
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError, Forbidden, NotFound
from ..models import Company, JournalEntry, Partner, User, UserCompany
from ..models.calendar import EVENT_KINDS, RECURRENCE_FREQ, RESPONSES, CalendarAttendee, CalendarEvent
from . import google_calendar as gcal
from . import mailer
from .notify import notify

NI_TZ = timezone(timedelta(hours=-6))  # Nicaragua: UTC-6 todo el año (sin horario de verano)
MEET_RE = re.compile(r"^https://meet\.google\.com/[a-z0-9\-]{3,}(\?.*)?$", re.I)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utc(d: datetime | None) -> datetime | None:
    """Normaliza a UTC con zona (SQLite devuelve fechas sin zona: se interpretan como UTC)."""
    if d is None:
        return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


def now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ consultas y permisos
def visible_clause(user: User):
    att = select(CalendarAttendee.event_id).where(CalendarAttendee.user_id == user.id)
    return or_(CalendarEvent.visibility == "public", CalendarEvent.organizer_id == user.id, CalendarEvent.id.in_(att))


def get_event(db: Session, cid: int, user: User, event_id: int) -> CalendarEvent:
    ev = db.get(CalendarEvent, event_id)
    if not ev or ev.company_id != cid:
        raise NotFound("Evento")
    if ev.visibility == "private" and not is_involved(ev, user):
        raise NotFound("Evento")
    return ev


def is_involved(ev: CalendarEvent, user: User) -> bool:
    return ev.organizer_id == user.id or any(a.user_id == user.id for a in ev.attendees)


def can_edit(ev: CalendarEvent, user: User, perms: set[str]) -> bool:
    return ev.organizer_id == user.id or user.is_superadmin or "settings.manage" in perms


def check_edit(ev: CalendarEvent, user: User, perms: set[str]):
    if not can_edit(ev, user, perms):
        raise Forbidden("Solo el organizador (o un administrador) puede modificar este evento")


def serialize(db: Session, ev: CalendarEvent, user: User, perms: set[str], names: dict | None = None) -> dict:
    org = names.get(ev.organizer_id) if names is not None else (db.get(User, ev.organizer_id).full_name if ev.organizer_id else None)
    me = next((a for a in ev.attendees if a.user_id == user.id), None)
    return {"id": ev.id, "title": ev.title, "description": ev.description, "location": ev.location, "kind": ev.kind,
            "kind_label": EVENT_KINDS.get(ev.kind, ev.kind), "start_at": utc(ev.start_at), "end_at": utc(ev.end_at),
            "all_day": ev.all_day, "organizer_id": ev.organizer_id, "organizer_name": org, "visibility": ev.visibility,
            "state": ev.state, "reminder_minutes": ev.reminder_minutes, "meet_link": ev.meet_link, "meet_provider": ev.meet_provider,
            "google_event_id": ev.google_event_id, "google_html_link": ev.google_html_link, "is_demo": ev.is_demo,
            "can_edit": can_edit(ev, user, perms), "my_response": me.response if me else None,
            "reminder_email": ev.reminder_email is not False, "series_id": ev.series_id,
            "recurrence": _series_rule(db, ev), "recurrence_label": recurrence_label(_series_rule(db, ev)),
            "attendees": [{"id": a.id, "user_id": a.user_id, "partner_id": a.partner_id, "name": a.name, "email": a.email,
                           "response": a.response, "response_label": RESPONSES.get(a.response, a.response)} for a in ev.attendees]}


def list_events(db: Session, cid: int, user: User, start: datetime, end: datetime, only_user: int | None = None,
                include_cancelled=True) -> list[CalendarEvent]:
    q = select(CalendarEvent).where(CalendarEvent.company_id == cid, CalendarEvent.start_at < utc(end), CalendarEvent.end_at > utc(start),
                                    visible_clause(user))
    if only_user:
        att = select(CalendarAttendee.event_id).where(CalendarAttendee.user_id == only_user)
        q = q.where(or_(CalendarEvent.organizer_id == only_user, CalendarEvent.id.in_(att)))
    if not include_cancelled:
        q = q.where(CalendarEvent.state != "cancelled")
    return list(db.scalars(q.order_by(CalendarEvent.start_at, CalendarEvent.id)))


def user_names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids or {0})))}


# ------------------------------------------------------------------ alta / edición
def _attendees(db: Session, cid: int, ev: CalendarEvent, items: list[dict]):
    """items: [{user_id} | {partner_id} | {email, name}] -> reemplaza la lista conservando las respuestas previas."""
    prev = {(a.user_id, a.partner_id, (a.email or "").lower()): a.response for a in ev.attendees}
    members = set(db.scalars(select(UserCompany.user_id).where(UserCompany.company_id == cid)))
    seen, new = set(), []
    for it in items:
        uid, pid = it.get("user_id"), it.get("partner_id")
        email = (it.get("email") or "").strip().lower() or None
        name = (it.get("name") or "").strip()
        if uid:
            if uid not in members:
                raise BusinessError("Uno de los participantes no pertenece a esta empresa")
            u = db.get(User, uid)
            if not u or not u.active:
                raise BusinessError("Uno de los usuarios participantes está inactivo")
            name, email = u.full_name, u.email
        elif pid:
            p = db.get(Partner, pid)
            if not p or p.company_id != cid:
                raise NotFound("Contacto participante")
            name, email = p.name, (p.email or "").lower() or None
        else:
            if not email or not EMAIL_RE.match(email):
                raise BusinessError(f"Correo de participante inválido: {it.get('email') or '(vacío)'}")
            name = name or email
        key = ("u", uid) if uid else ("p", pid) if pid else ("e", email)
        if key in seen:
            continue
        seen.add(key)
        resp = prev.get((uid, pid, email or ""), "accepted" if uid and uid == ev.organizer_id else "pending")
        new.append(CalendarAttendee(user_id=uid, partner_id=pid, name=name[:200], email=email, response=resp))
    ev.attendees.clear()
    db.flush()
    ev.attendees.extend(new)


def _validate(data: dict):
    title = (data.get("title") or "").strip()
    if not title:
        raise BusinessError("El título es obligatorio")
    start, end = utc(data["start_at"]), utc(data["end_at"])
    if end <= start:
        raise BusinessError("La hora de finalización debe ser posterior a la de inicio")
    if end - start > timedelta(days=31):
        raise BusinessError("Un evento no puede durar más de 31 días")
    if data.get("kind", "meeting") not in EVENT_KINDS:
        raise BusinessError("Tipo de evento inválido")
    if data.get("visibility", "public") not in ("public", "private"):
        raise BusinessError("Visibilidad inválida")
    rm = data.get("reminder_minutes")
    if rm is not None and not (0 <= int(rm) <= 60 * 24 * 7):
        raise BusinessError("El recordatorio debe estar entre 0 minutos y 7 días antes")
    link = (data.get("meet_link") or "").strip()
    if link and not link.startswith("https://"):
        raise BusinessError("El enlace de videollamada debe comenzar con https://")
    return title, start, end, link or None


# ------------------------------------------------------------------ recurrencia
MAX_OCCURRENCES = 104
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
ICS_DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _series_rule(db: Session, ev: CalendarEvent) -> dict | None:
    if ev.recurrence:
        return ev.recurrence
    if ev.series_id and ev.series_id != ev.id:
        master = db.get(CalendarEvent, ev.series_id)
        return master.recurrence if master else None
    return None


def recurrence_label(r: dict | None) -> str | None:
    if not r:
        return None
    n = int(r.get("interval") or 1)
    unit = {"daily": ("día", "días"), "weekly": ("semana", "semanas"), "monthly": ("mes", "meses")}[r["freq"]]
    txt = f"Cada {unit[0]}" if n == 1 else f"Cada {n} {unit[1]}"
    if r["freq"] == "weekly" and r.get("weekdays"):
        txt += " (" + ", ".join(WEEKDAYS[d] for d in sorted(r["weekdays"])) + ")"
    total = r.get("occurrences")
    if total:
        txt += f" · {total} ocurrencias"
    if r.get("until"):
        txt += f" hasta {date.fromisoformat(r['until']):%d/%m/%Y}"
    return txt


def normalize_recurrence(r: dict | None, start: datetime) -> dict | None:
    if not r or not r.get("freq"):
        return None
    freq = r["freq"]
    if freq not in RECURRENCE_FREQ:
        raise BusinessError("Frecuencia de repetición inválida (diaria, semanal o mensual)")
    interval = int(r.get("interval") or 1)
    if not 1 <= interval <= 12:
        raise BusinessError("El intervalo de repetición debe estar entre 1 y 12")
    local_start = utc(start).astimezone(NI_TZ).date()
    until = r.get("until")
    until = date.fromisoformat(str(until)[:10]) if until else None
    count = int(r["count"]) if r.get("count") else None
    if until and until < local_start:
        raise BusinessError("La fecha final de la repetición es anterior al inicio")
    if count is not None and not 2 <= count <= MAX_OCCURRENCES:
        raise BusinessError(f"El número de repeticiones debe estar entre 2 y {MAX_OCCURRENCES}")
    if not until and not count:
        until = local_start + timedelta(days=365)  # sin fin indicado: un año
    weekdays = sorted({int(d) for d in (r.get("weekdays") or [])}) if freq == "weekly" else []
    if any(not 0 <= d <= 6 for d in weekdays):
        raise BusinessError("Día de la semana inválido")
    if freq == "weekly" and not weekdays:
        weekdays = [local_start.weekday()]
    return {"freq": freq, "interval": interval, "until": until.isoformat() if until else None, "count": count, "weekdays": weekdays}


def occurrence_starts(start: datetime, rule: dict) -> list[datetime]:
    """Inicios de todas las ocurrencias (la primera es el propio inicio), en hora local de Nicaragua."""
    loc = utc(start).astimezone(NI_TZ)
    d0, t0 = loc.date(), loc.timetz()
    until = date.fromisoformat(rule["until"]) if rule.get("until") else None
    limit = min(rule.get("count") or MAX_OCCURRENCES, MAX_OCCURRENCES)
    n = rule["interval"]
    days: list[date] = []

    def push(d: date) -> bool:
        if d < d0:
            return True
        if (until and d > until) or len(days) >= limit:
            return False
        days.append(d)
        return True

    if rule["freq"] == "daily":
        k = 0
        while push(d0 + timedelta(days=k * n)):
            k += 1
    elif rule["freq"] == "weekly":
        monday, k, going = d0 - timedelta(days=d0.weekday()), 0, True
        while going:
            for wd in rule["weekdays"]:
                if not push(monday + timedelta(days=k * 7 * n + wd)):
                    going = False
                    break
            k += 1
    else:  # mensual: mismo día del mes (último día si el mes es más corto)
        k = 0
        while True:
            y, m = divmod(d0.month - 1 + k * n, 12)
            y, m = d0.year + y, m + 1
            if not push(date(y, m, min(d0.day, _cal.monthrange(y, m)[1]))):
                break
            k += 1
    if not days or days[0] != d0:
        days.insert(0, d0)  # la primera ocurrencia siempre es la fecha indicada
        days = days[:limit]
    return [datetime.combine(d, t0).astimezone(timezone.utc) for d in days]


def series_members(db: Session, ev: CalendarEvent, following_only=True) -> list[CalendarEvent]:
    if not ev.series_id:
        return [ev]
    q = select(CalendarEvent).where(CalendarEvent.series_id == ev.series_id, CalendarEvent.company_id == ev.company_id)
    if following_only:
        q = q.where(CalendarEvent.start_at >= ev.start_at)
    return list(db.scalars(q.order_by(CalendarEvent.start_at)))


def _link(ev):
    return f"/calendario?evento={ev.id}"


def _when(ev) -> str:
    s = utc(ev.start_at).astimezone(NI_TZ)
    return s.strftime("%d/%m/%Y") if ev.all_day else s.strftime("%d/%m/%Y %I:%M %p")


def _notify_attendees(db, ev, actor_id, title, body, level="info"):
    ids = [a.user_id for a in ev.attendees if a.user_id and a.user_id != actor_id and a.response != "declined"]
    if ev.organizer_id and ev.organizer_id != actor_id:
        ids.append(ev.organizer_id)
    notify(db, ev.company_id, ids, title, body, _link(ev), level, is_demo=ev.is_demo)


def save_event(db: Session, cid: int, user: User, perms: set[str], data: dict, ev: CalendarEvent | None = None,
               is_demo=False) -> tuple[CalendarEvent, str | None]:
    """Crea o actualiza. Devuelve (evento, aviso). El aviso informa si la sincronización con Google falló."""
    title, start, end, link = _validate(data)
    creating = ev is None
    if creating:
        ev = CalendarEvent(company_id=cid, organizer_id=user.id, is_demo=is_demo, attendees=[])
        db.add(ev)
    else:
        check_edit(ev, user, perms)
        if ev.state == "cancelled":
            raise BusinessError("El evento está cancelado; no puede modificarse")
    moved = not creating and (utc(ev.start_at) != start or utc(ev.end_at) != end)
    ev.title, ev.start_at, ev.end_at = title[:200], start, end
    ev.description = (data.get("description") or "").strip() or None
    ev.location = (data.get("location") or "").strip()[:300] or None
    ev.kind = data.get("kind", "meeting")
    ev.all_day = bool(data.get("all_day"))
    ev.visibility = data.get("visibility", "public")
    rm = data.get("reminder_minutes")
    ev.reminder_minutes = None if rm is None else int(rm)
    if creating or moved or "reminder_minutes" in data:
        ev.reminder_sent = start <= now()  # los eventos ya iniciados no generan recordatorio
    if link and link != ev.meet_link:
        ev.meet_link, ev.meet_provider = link, "manual"
    elif not link and ev.meet_provider != "google":
        ev.meet_link, ev.meet_provider = None, None
    items = list(data.get("attendees") or [])
    if creating and not any(i.get("user_id") == user.id for i in items):
        items.insert(0, {"user_id": user.id})
    _attendees(db, cid, ev, items)
    db.flush()
    warning = None
    acct = gcal.account(db, ev.organizer_id)
    want_meet = bool(data.get("create_meet"))
    if want_meet and not acct:
        warning = ("No se generó la sala de Google Meet porque su cuenta de Google no está conectada. "
                   "Conéctela en Calendario o use «Crear sala en Google Meet» y pegue el enlace.")
    elif acct and gcal.configured() and (want_meet or ev.google_event_id or data.get("sync_google")):
        try:
            gcal.push_event(db, acct, ev, with_meet=want_meet)
        except BusinessError as e:
            warning = f"El evento se guardó en SyStra, pero no se sincronizó con Google: {e.message}"
    ev.reminder_email = bool(data.get("reminder_email", True))
    rule = normalize_recurrence(data.get("recurrence"), start) if creating else None
    extra = 0
    if rule:
        starts = occurrence_starts(start, rule)
        rule["occurrences"] = len(starts)
        ev.recurrence, ev.series_id = rule, ev.id
        for st in starts[1:]:
            occ = CalendarEvent(company_id=cid, organizer_id=ev.organizer_id, is_demo=is_demo, attendees=[], series_id=ev.id)
            db.add(occ)
            _copy_fields(ev, occ, st)
            _attendees(db, cid, occ, items)
            extra += 1
        db.flush()
    elif not creating and data.get("scope") == "following" and ev.series_id:
        for occ in series_members(db, ev):
            if occ.id == ev.id or occ.state == "cancelled":
                continue
            loc = utc(occ.start_at).astimezone(NI_TZ).date()
            st = datetime.combine(loc, utc(ev.start_at).astimezone(NI_TZ).timetz()).astimezone(timezone.utc)
            _copy_fields(ev, occ, st)
            _attendees(db, cid, occ, items)
            extra += 1
        db.flush()
    if creating:
        label = recurrence_label(rule)
        _notify_attendees(db, ev, user.id, f"Nueva reunión{' recurrente' if rule else ''}: {ev.title}",
                          f"{user.full_name} lo invitó · {_when(ev)}" + (f" · {label}" if label else ""))
        if data.get("send_invitations", True):
            _email_attendees(db, ev, user, "invitation", f"Invitación: {ev.title} — {_when(ev)}",
                             f"{user.full_name} lo invita a «{ev.title}».", with_ics=True)
    elif moved:
        _notify_attendees(db, ev, user.id, f"Reunión reprogramada: {ev.title}", f"Nueva fecha: {_when(ev)}", "warning")
        if data.get("send_invitations", True):
            _email_attendees(db, ev, user, "invitation", f"Reunión reprogramada: {ev.title} — {_when(ev)}",
                             f"{user.full_name} cambió la fecha de «{ev.title}».", with_ics=True)
    db.flush()
    return ev, warning


def _copy_fields(src: CalendarEvent, dst: CalendarEvent, start: datetime):
    """Copia los datos de una ocurrencia a otra de la misma serie, con su propio inicio y la misma duración."""
    dur = utc(src.end_at) - utc(src.start_at)
    for f in ("title", "description", "location", "kind", "all_day", "visibility", "reminder_minutes", "reminder_email"):
        setattr(dst, f, getattr(src, f))
    if src.meet_provider == "manual" or not src.meet_provider:
        dst.meet_link, dst.meet_provider = src.meet_link, src.meet_provider
    dst.start_at, dst.end_at = start, start + dur
    dst.reminder_sent = start <= now()


def _email_body(ev: CalendarEvent, intro: str) -> str:
    rule = recurrence_label(ev.recurrence)
    parts = [intro, "", f"Fecha: {_when(ev)}" + ("" if ev.all_day else f" a {utc(ev.end_at).astimezone(NI_TZ):%I:%M %p}") + " (hora de Nicaragua)"]
    if rule:
        parts.append(f"Repetición: {rule}")
    if ev.location:
        parts.append(f"Lugar: {ev.location}")
    if ev.meet_link:
        parts.append(f"Videollamada: {ev.meet_link}")
    if ev.description:
        parts += ["", ev.description]
    parts += ["", f"Ver en SyStra: {mailer.link(_link(ev))}"]
    return "\n".join(parts)


def _email_attendees(db: Session, ev: CalendarEvent, actor: User | None, category: str, subject: str, intro: str,
                     with_ics=False, include_organizer=False):
    company = db.get(Company, ev.company_id)
    ics = to_ics(ev, company, method="REQUEST") if with_ics else None
    for a in ev.attendees:
        if not a.email or a.response == "declined":
            continue
        if not include_organizer and ((actor and a.user_id == actor.id) or a.user_id == ev.organizer_id):
            continue
        mailer.queue(db, to=a.email, to_name=a.name, subject=subject, body=_email_body(ev, intro), company_id=ev.company_id,
                     ics=ics, category=category, ref=f"calendar_event:{ev.id}")


def create_meet(db: Session, ev: CalendarEvent, user: User, perms: set[str]) -> CalendarEvent:
    """Genera la sala de Google Meet del evento con la cuenta de Google del organizador."""
    check_edit(ev, user, perms)
    if ev.state == "cancelled":
        raise BusinessError("El evento está cancelado")
    if not gcal.configured():
        raise BusinessError("La creación automática de Google Meet no está configurada en el servidor. "
                            "Use «Crear sala en Google Meet» y pegue el enlace.", "google_not_configured")
    acct = gcal.account(db, ev.organizer_id)
    if not acct:
        raise BusinessError("El organizador debe conectar su cuenta de Google en Calendario para generar la sala de Meet",
                            "google_not_connected")
    if ev.meet_provider == "manual":
        ev.meet_link = ev.meet_provider = None
    gcal.push_event(db, acct, ev, with_meet=True)
    if not ev.meet_link:
        raise BusinessError("Google no devolvió el enlace de Meet (verifique que su cuenta tenga Google Meet habilitado)")
    _notify_attendees(db, ev, user.id, f"Enlace de Google Meet listo: {ev.title}", _when(ev), "success")
    return ev


def cancel_event(db: Session, ev: CalendarEvent, user: User, perms: set[str], scope: str = "this") -> str | None:
    check_edit(ev, user, perms)
    if ev.state == "cancelled":
        raise BusinessError("El evento ya está cancelado")
    if scope == "following" and ev.series_id:
        warning = None
        members = [o for o in series_members(db, ev) if o.state != "cancelled"]
        for o in members:
            o.state = "cancelled"
        _notify_attendees(db, ev, user.id, f"Serie cancelada: {ev.title}", f"Se cancelaron {len(members)} ocurrencias desde {_when(ev)}",
                          "warning")
        if utc(ev.end_at) > now():
            _email_attendees(db, ev, user, "cancellation", f"Cancelada: {ev.title} (desde {_when(ev)})",
                             f"{user.full_name} canceló {len(members)} ocurrencias de «{ev.title}» a partir de esta fecha.")
        db.flush()
        return warning
    ev.state = "cancelled"
    warning = None
    acct = gcal.account(db, ev.organizer_id)
    if acct and ev.google_event_id and gcal.configured():
        try:
            gcal.delete_event(db, acct, ev)
        except BusinessError as e:
            warning = f"Cancelado en SyStra, pero no en Google Calendar: {e.message}"
    _notify_attendees(db, ev, user.id, f"Reunión cancelada: {ev.title}", f"Estaba programada para {_when(ev)}", "warning")
    if utc(ev.end_at) > now():
        _email_attendees(db, ev, user, "cancellation", f"Cancelada: {ev.title} — {_when(ev)}", f"{user.full_name} canceló «{ev.title}».")
    db.flush()
    return warning


def delete_event(db: Session, ev: CalendarEvent, user: User, perms: set[str], scope: str = "this"):
    check_edit(ev, user, perms)
    if ev.state != "cancelled" and utc(ev.end_at) > now():
        cancel_event(db, ev, user, perms, scope)
    targets = series_members(db, ev) if scope == "following" and ev.series_id else [ev]
    master = db.get(CalendarEvent, ev.series_id) if ev.series_id else None
    for o in targets:
        db.delete(o)
    db.flush()
    if master is not None and master in targets:
        # se eliminó la ocurrencia maestra: la siguiente que quede toma la regla de la serie
        rest = list(db.scalars(select(CalendarEvent).where(CalendarEvent.series_id == master.id).order_by(CalendarEvent.start_at)))
        if rest:
            rest[0].recurrence = master.recurrence
            for o in rest:
                o.series_id = rest[0].id
        db.flush()


def respond(db: Session, ev: CalendarEvent, user: User, response: str):
    if response not in ("accepted", "declined", "tentative"):
        raise BusinessError("Respuesta inválida")
    a = next((a for a in ev.attendees if a.user_id == user.id), None)
    if not a:
        raise BusinessError("Usted no está invitado a este evento")
    a.response = response
    if ev.organizer_id and ev.organizer_id != user.id:
        notify(db, ev.company_id, [ev.organizer_id], f"{user.full_name}: {RESPONSES[response].lower()}", ev.title, _link(ev),
               "success" if response == "accepted" else "info", is_demo=ev.is_demo)
    db.flush()


# ------------------------------------------------------------------ recordatorios
def dispatch_reminders(db: Session, cid: int) -> int:
    """Genera las notificaciones de recordatorio vencidas. Se ejecuta cuando los usuarios consultan el sistema
    (campana de notificaciones o calendario), sin depender de un proceso en segundo plano."""
    t = now()
    q = select(CalendarEvent).where(CalendarEvent.company_id == cid, CalendarEvent.state == "confirmed",
                                    CalendarEvent.reminder_minutes.is_not(None), CalendarEvent.reminder_sent.is_(False),
                                    CalendarEvent.start_at <= utc(t + timedelta(days=7)))
    n = 0
    for ev in db.scalars(q):
        start = utc(ev.start_at)
        if start - timedelta(minutes=ev.reminder_minutes) > t:
            continue
        ev.reminder_sent = True
        if start < t - timedelta(minutes=30):
            continue  # ya pasó: no se avisa tarde
        mins = max(0, int((start - t).total_seconds() // 60))
        when = "comienza ahora" if mins <= 1 else f"comienza en {mins} min" if mins < 120 else f"es el {_when(ev)}"
        ids = [a.user_id for a in ev.attendees if a.user_id and a.response != "declined"] + [ev.organizer_id]
        notify(db, cid, [i for i in ids if i], f"Recordatorio: {ev.title}", when + (" · tiene enlace de Google Meet" if ev.meet_link else ""),
               _link(ev), "warning", is_demo=ev.is_demo)
        if ev.reminder_email is not False:
            _email_attendees(db, ev, None, "reminder", f"Recordatorio: {ev.title} {when}", f"Recordatorio: «{ev.title}» {when}.",
                             include_organizer=True)
        n += 1
    if n:
        db.flush()
    return n


# ------------------------------------------------------------------ iCalendar (.ics)
def _ics_esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def rrule(r: dict | None) -> str | None:
    if not r:
        return None
    parts = [f"FREQ={r['freq'].upper()}", f"INTERVAL={int(r.get('interval') or 1)}"]
    if r["freq"] == "weekly" and r.get("weekdays"):
        parts.append("BYDAY=" + ",".join(ICS_DAYS[d] for d in r["weekdays"]))
    if r.get("occurrences"):
        parts.append(f"COUNT={r['occurrences']}")
    return "RRULE:" + ";".join(parts)


def to_ics(ev: CalendarEvent, company: Company, method: str = "PUBLISH") -> str:
    fmt = lambda d: utc(d).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SyStra Solutions//SyStra ERP//ES", f"METHOD:{method}", "BEGIN:VEVENT",
             f"UID:systra-{company.id}-{ev.id}@systra", f"DTSTAMP:{fmt(now())}"]
    if method == "REQUEST":
        lines.append(f"ORGANIZER;CN=SyStra ERP:mailto:{mailer.sender()}")
    if ev.recurrence:
        lines.append(rrule(ev.recurrence))
    if ev.all_day:
        s = utc(ev.start_at).astimezone(NI_TZ).date()
        e = utc(ev.end_at).astimezone(NI_TZ).date() + timedelta(days=1)
        lines += [f"DTSTART;VALUE=DATE:{s:%Y%m%d}", f"DTEND;VALUE=DATE:{e:%Y%m%d}"]
    else:
        lines += [f"DTSTART:{fmt(ev.start_at)}", f"DTEND:{fmt(ev.end_at)}"]
    desc = (ev.description or "") + (f"\n\nGoogle Meet: {ev.meet_link}" if ev.meet_link else "")
    lines += [f"SUMMARY:{_ics_esc(ev.title)}", f"DESCRIPTION:{_ics_esc(desc.strip())}",
              f"LOCATION:{_ics_esc(ev.location or ev.meet_link or '')}", f"STATUS:{'CANCELLED' if ev.state == 'cancelled' else 'CONFIRMED'}"]
    if ev.meet_link:
        lines.append(f"URL:{ev.meet_link}")
    for a in ev.attendees:
        if a.email:
            lines.append(f"ATTENDEE;CN={_ics_esc(a.name)}:mailto:{a.email}")
    if ev.reminder_minutes is not None:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_esc(ev.title)}", f"TRIGGER:-PT{ev.reminder_minutes}M", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


# ------------------------------------------------------------------ datos de demostración
def seed_demo(db: Session, company: Company, today: date | None = None) -> int:
    """Agenda ficticia relacionada con la empresa demo: reuniones internas, con clientes y vencimientos fiscales."""
    from .demo import DEMO_DOMAIN, ROLE_USERS

    today = today or datetime.now(NI_TZ).date()
    cid = company.id
    demo = {alias: db.scalar(select(User).where(User.email == f"{alias}@{DEMO_DOMAIN}")) for _, alias in ROLE_USERS}
    demo = {k: v for k, v in demo.items() if v}
    members = [db.get(User, uc.user_id) for uc in db.scalars(select(UserCompany).where(UserCompany.company_id == cid))]
    real = [u for u in members if u and u.active and not u.email.endswith("@" + DEMO_DOMAIN)]
    customers = list(db.scalars(select(Partner).where(Partner.company_id == cid, Partner.is_customer.is_(True),
                                                      Partner.is_demo.is_(True)).limit(3)))
    organizer = demo.get("gerente") or (real[0] if real else None)
    if not organizer:
        return 0
    monday = today - timedelta(days=today.weekday())

    def at(d: date, h: int, m: int = 0):
        return datetime.combine(d, time(h, m), tzinfo=NI_TZ).astimezone(timezone.utc)

    def people(*aliases, real_users=True, partner=None):
        out = [{"user_id": demo[a].id} for a in aliases if a in demo]
        if real_users:
            out += [{"user_id": u.id} for u in real]
        if partner is not None:
            out.append({"partner_id": partner.id} if partner.email else {"email": f"contacto{partner.id}@cliente-demo.ni", "name": partner.name})
        return out

    plan = [  # (día, hora, min, duración min, título, tipo, organizador, participantes, ubicación, descripción, todo el día)
        (monday, 8, 30, 30, "Reunión de arranque semanal (DEMO)", "meeting", "gerente", people("finanzas", "contador", "auxiliar"),
         "Sala de juntas", "Prioridades de la semana: cobranza, pagos a proveedores y cierre del mes.", False),
        (monday + timedelta(days=1), 10, 0, 60, "Revisión de cartera vencida (DEMO)", "meeting", "finanzas", people("contador", "cajero"),
         None, "Repasar el reporte de antigüedad de saldos y asignar gestiones de cobro.", False),
        (today, 15, 0, 45, "Llamada con cliente: renovación de crédito (DEMO)", "call", "finanzas",
         people("gerente", partner=customers[0] if customers else None), None,
         "Evaluar ampliación del límite de crédito según historial de pagos.", False),
        (today + timedelta(days=1), 9, 0, 90, "Cierre contable del mes (DEMO)", "meeting", "contador", people("auxiliar", "finanzas"),
         "Oficina de contabilidad", "Conciliaciones bancarias, depreciaciones, provisiones y revisión de asientos en borrador.", False),
        (today + timedelta(days=2), 11, 0, 60, "Presentación de estados financieros a gerencia (DEMO)", "meeting", "contador",
         people("gerente", "finanzas", "auditor"), None, "Balance general, estado de resultados y flujo de efectivo del período.", False),
        (today + timedelta(days=3), 14, 30, 60, "Visita a cliente en León (DEMO)", "meeting", "gerente",
         people("cajero", partner=customers[1] if len(customers) > 1 else None, real_users=False), "Sucursal León",
         "Presentación del nuevo catálogo de productos.", False),
        (date(today.year, today.month, 15) if today.day < 15 else date(today.year + (today.month == 12), today.month % 12 + 1, 15),
         0, 0, 0, "Vence declaración mensual DGI: IVA, retenciones y anticipo IR (DEMO)", "deadline", "contador",
         people("finanzas", real_users=True), None, "Verifique fechas y tasas vigentes con su contador.", True),
        (today + timedelta(days=7), 16, 0, 30, "Seguimiento presupuesto 2026 vs real (DEMO)", "meeting", "finanzas",
         people("gerente", "contador"), None, "Comparar ejecución presupuestaria por centro de costo.", False),
        (today - timedelta(days=3), 10, 0, 60, "Auditoría interna de caja chica (DEMO)", "meeting", "auditor", people("cajero", "contador"),
         "Sucursal León", "Arqueo sorpresa y revisión de comprobantes.", False),
        (today - timedelta(days=8), 9, 0, 60, "Capacitación del sistema SyStra (DEMO)", "meeting", "gerente",
         people("finanzas", "contador", "auxiliar", "cajero", "auditor", "consulta"), None, "Recorrido por las aplicaciones del ERP.", False),
    ]
    n = 0
    for d, h, mi, dur, title, kind, org_alias, att, loc, desc, all_day in plan:
        org = demo.get(org_alias) or organizer
        start = at(d, h, mi)
        end = at(d, 23, 59) if all_day else start + timedelta(minutes=dur)
        ev = CalendarEvent(company_id=cid, organizer_id=org.id, title=title, description=desc, location=loc, kind=kind,
                           start_at=start, end_at=end, all_day=all_day, visibility="public", reminder_minutes=60 * 24 if all_day else 15,
                           reminder_sent=start <= now(), is_demo=True, attendees=[])
        db.add(ev)
        items = [{"user_id": org.id}] + [i for i in att if i.get("user_id") != org.id]
        _attendees(db, cid, ev, items)
        for i, a in enumerate(ev.attendees):  # respuestas variadas para mostrar el seguimiento
            if a.user_id == org.id:
                a.response = "accepted"
            elif a.user_id in {u.id for u in real}:
                a.response = "pending"
            else:
                a.response = ("accepted", "accepted", "tentative", "declined")[(i + n) % 4]
        n += 1
    db.flush()
    return n


def invite_user_to_demo(db: Session, cid: int, user: User):
    """Invita a un usuario real a las reuniones demo (excepto las de sucursal), para que las vea en «Mis eventos»."""
    for ev in db.scalars(select(CalendarEvent).where(CalendarEvent.company_id == cid, CalendarEvent.is_demo.is_(True))):
        if ev.location == "Sucursal León" or any(a.user_id == user.id for a in ev.attendees):
            continue
        ev.attendees.append(CalendarAttendee(user_id=user.id, name=user.full_name, email=user.email, response="pending"))
    db.flush()


def ensure_demo_calendar(db: Session):
    """Agrega la agenda de ejemplo a las empresas demo existentes (instalaciones previas a la app Calendario)."""
    for c in db.scalars(select(Company).where(Company.is_demo.is_(True))):
        has_demo = db.scalar(select(JournalEntry.id).where(JournalEntry.company_id == c.id, JournalEntry.is_demo.is_(True)).limit(1))
        has_events = db.scalar(select(CalendarEvent.id).where(CalendarEvent.company_id == c.id).limit(1))
        if has_demo and not has_events:
            seed_demo(db, c)


def purge_demo(db: Session, cid: int):
    ids = select(CalendarEvent.id).where(CalendarEvent.company_id == cid, CalendarEvent.is_demo.is_(True))
    db.execute(delete(CalendarAttendee).where(CalendarAttendee.event_id.in_(ids)))
    db.execute(delete(CalendarEvent).where(CalendarEvent.company_id == cid, CalendarEvent.is_demo.is_(True)))
