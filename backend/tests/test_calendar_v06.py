"""Calendario v0.6: reuniones recurrentes, alcance «esta y las siguientes», invitaciones y recordatorios por correo."""
import smtplib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.calendar import CalendarEvent
from app.models.mail import EmailOutbox
from app.services import calendar as cal_svc
from app.services import mailer, scheduler


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def _outbox(ref=None, category=None, subject=None):
    with SessionLocal() as db:
        q = select(EmailOutbox)
        if subject:
            q = q.where(EmailOutbox.subject.contains(subject))
        if ref:
            q = q.where(EmailOutbox.ref == ref)
        if category:
            q = q.where(EmailOutbox.category == category)
        return list(db.scalars(q))


def test_occurrence_rules():
    start = datetime(2027, 1, 4, 15, 0, tzinfo=timezone.utc)  # lunes 9:00 a. m. en Nicaragua
    weekly = cal_svc.normalize_recurrence({"freq": "weekly", "weekdays": [0, 2], "count": 5}, start)
    days = [d.astimezone(cal_svc.NI_TZ) for d in cal_svc.occurrence_starts(start, weekly)]
    assert [d.day for d in days] == [4, 6, 11, 13, 18] and all(d.hour == 9 for d in days)
    monthly = cal_svc.normalize_recurrence({"freq": "monthly", "until": "2027-05-31"}, datetime(2027, 1, 31, 20, tzinfo=timezone.utc))
    assert [d.astimezone(cal_svc.NI_TZ).date().isoformat() for d in cal_svc.occurrence_starts(datetime(2027, 1, 31, 20, tzinfo=timezone.utc), monthly)] == \
        ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]
    daily = cal_svc.normalize_recurrence({"freq": "daily", "interval": 2, "count": 3}, start)
    assert len(cal_svc.occurrence_starts(start, daily)) == 3
    no_end = cal_svc.normalize_recurrence({"freq": "daily"}, start)
    assert len(cal_svc.occurrence_starts(start, no_end)) == cal_svc.MAX_OCCURRENCES


def test_recurring_series_edit_and_cancel(admin):
    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
    body = {"title": "Comité semanal", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)),
            "recurrence": {"freq": "weekly", "count": 4},
            "attendees": [{"email": "socio@empresa.com.ni", "name": "Socio"}]}
    r = admin.post("/calendar/events", body)
    assert r.status_code == 200, r.text
    ev = r.json()
    assert ev["series_id"] == ev["id"] and ev["recurrence"]["occurrences"] == 4 and "Cada semana" in ev["recurrence_label"]
    r = admin.get("/calendar/events", params={"start": iso(start - timedelta(days=1)), "end": iso(start + timedelta(days=30))})
    series = [e for e in r.json() if e["series_id"] == ev["id"]]
    assert len(series) == 4 and all(e["recurrence_label"] for e in series)
    # invitación por correo con .ics (RRULE) al participante externo
    inv = _outbox(f"calendar_event:{ev['id']}", "invitation")
    assert len(inv) == 1 and "RRULE:FREQ=WEEKLY;INTERVAL=1" in inv[0].ics and "COUNT=4" in inv[0].ics and inv[0].state == "pending"
    # editar la 2.ª y siguientes: cambia título y hora en 2.ª, 3.ª y 4.ª; la 1.ª queda igual
    second = series[1]
    new_start = datetime.fromisoformat(second["start_at"]) + timedelta(hours=2)
    upd = {**body, "title": "Comité semanal (nuevo horario)", "start_at": iso(new_start), "end_at": iso(new_start + timedelta(minutes=90)),
           "scope": "following", "recurrence": None}
    r = admin.put(f"/calendar/events/{second['id']}", upd)
    assert r.status_code == 200, r.text
    r = admin.get("/calendar/events", params={"start": iso(start - timedelta(days=1)), "end": iso(start + timedelta(days=30))})
    series = sorted([e for e in r.json() if e["series_id"] == ev["id"]], key=lambda e: e["start_at"])
    assert series[0]["title"] == "Comité semanal"
    assert all(e["title"] == "Comité semanal (nuevo horario)" for e in series[1:])
    hours = {datetime.fromisoformat(e["start_at"]).astimezone(cal_svc.NI_TZ).hour for e in series[1:]}
    assert len(hours) == 1
    assert all(datetime.fromisoformat(e["end_at"]) - datetime.fromisoformat(e["start_at"]) == timedelta(minutes=90) for e in series[1:])
    # cancelar la 3.ª y siguientes
    r = admin.post(f"/calendar/events/{series[2]['id']}/cancel?scope=following")
    assert r.status_code == 200, r.text
    r = admin.get("/calendar/events", params={"start": iso(start - timedelta(days=1)), "end": iso(start + timedelta(days=30))})
    states = [e["state"] for e in sorted([e for e in r.json() if e["series_id"] == ev["id"]], key=lambda e: e["start_at"])]
    assert states == ["confirmed", "confirmed", "cancelled", "cancelled"]
    assert _outbox(f"calendar_event:{series[2]['id']}", "cancellation")
    # eliminar la serie completa desde la maestra
    r = admin.delete(f"/calendar/events/{ev['id']}?scope=following")
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert not db.scalars(select(CalendarEvent).where(CalendarEvent.series_id == ev["id"])).first()


def test_invalid_recurrence(admin):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    r = admin.post("/calendar/events", {"title": "x", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)),
                                        "recurrence": {"freq": "yearly"}})
    assert r.status_code == 422 and "Frecuencia" in r.json()["detail"]


def test_email_reminder_and_smtp_delivery(admin, monkeypatch):
    start = datetime.now(timezone.utc) + timedelta(minutes=10)
    r = admin.post("/calendar/events", {"title": "Llamada con banco", "start_at": iso(start), "end_at": iso(start + timedelta(minutes=30)),
                                        "reminder_minutes": 15, "reminder_email": True, "send_invitations": False,
                                        "attendees": [{"email": "gerente@banco.com.ni", "name": "Gerente banco"}]})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert not _outbox(f"calendar_event:{eid}", "invitation", "Llamada con banco")
    out = scheduler.tick()  # la tarea periódica genera el recordatorio
    assert out["reminders"] >= 1 and out["sent"] == 0  # sin SMTP configurado: queda pendiente
    rem = _outbox(f"calendar_event:{eid}", "reminder", "Llamada con banco")
    assert len(rem) == 1 and rem[0].state == "pending" and rem[0].to_email == "gerente@banco.com.ni"
    # con un servidor SMTP (simulado) se envía la bandeja de salida
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            assert host == "smtp.prueba.ni"

        def starttls(self, context=None):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg):
            sent.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.prueba.ni")
    monkeypatch.setattr(s, "smtp_user", "avisos@prueba.ni")
    r = admin.post("/calendar/mail/send-now")
    assert r.status_code == 200 and r.json()["sent"] >= 1, r.text
    assert any(m["Subject"].startswith("Recordatorio: Llamada con banco") for m in sent)
    assert _outbox(f"calendar_event:{eid}", "reminder", "Llamada con banco")[0].state == "sent"
    box = admin.get("/calendar/mail/outbox").json()
    assert box["status"]["configured"] and any(i["state"] == "sent" for i in box["items"])
    # usuarios de demostración (@*.local) no reciben correo
    with SessionLocal() as db:
        assert mailer.queue(db, to="x@demo.systra.local", subject="s", body="b") is None
