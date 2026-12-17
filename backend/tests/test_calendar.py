"""Pruebas de la app Calendario (reuniones, recordatorios y Google Meet con Google simulado)."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.db import SessionLocal
from app.models.calendar import CalendarEvent
from app.services import calendar as cal_svc
from app.services import google_calendar as gcal
from conftest import Api, login


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def window(days=31):
    t = datetime.now(timezone.utc)
    return {"start": iso(t - timedelta(days=days)), "end": iso(t + timedelta(days=days))}


@pytest.fixture(scope="module")
def contador(client, admin):
    data = login(client, "contador@demo.systra.local", "Demo1234*")
    return Api(client, data["access_token"], admin.company_id)


@pytest.fixture(scope="module")
def people(admin):
    r = admin.get("/calendar/people")
    assert r.status_code == 200, r.text
    return r.json()


def uid(people, prefix):
    return next(u["id"] for u in people["users"] if u["email"].startswith(prefix))


def test_demo_agenda_loaded(admin):
    r = admin.get("/calendar/events", params=window())
    assert r.status_code == 200, r.text
    evs = r.json()
    assert len(evs) >= 8 and all(e["is_demo"] for e in evs)
    assert any(e["kind"] == "deadline" and e["all_day"] for e in evs)
    # el administrador quedó invitado a reuniones demo
    assert any(e["my_response"] == "pending" for e in evs)
    meta = admin.get("/calendar/meta").json()
    assert meta["google"] == {"configured": False, "connected": False, "email": None}


def test_create_meeting_with_attendees_and_manual_meet(admin, contador, people):
    start = datetime.now(timezone.utc) + timedelta(days=2)
    body = {"title": "Revisión de cierre", "start_at": iso(start), "end_at": iso(start + timedelta(hours=1)),
            "attendees": [{"user_id": uid(people, "contador@demo")}, {"email": "externo@cliente.com", "name": "Cliente externo"},
                          {"email": "externo@cliente.com"}],
            "meet_link": "https://meet.google.com/abc-defg-hij", "reminder_minutes": 30}
    r = admin.post("/calendar/events", body)
    assert r.status_code == 200, r.text
    ev = r.json()
    assert ev["meet_provider"] == "manual" and ev["meet_link"].endswith("abc-defg-hij")
    assert len(ev["attendees"]) == 3  # organizador + contador + externo (sin duplicado)
    assert ev["my_response"] == "accepted" and ev["can_edit"]
    # el invitado recibe notificación y puede responder, pero no editar
    notes = contador.get("/notifications").json()["items"]
    assert any(n["title"] == "Nueva reunión: Revisión de cierre" for n in notes)
    r = contador.post(f"/calendar/events/{ev['id']}/respond", {"response": "accepted"})
    assert r.status_code == 200 and r.json()["my_response"] == "accepted" and not r.json()["can_edit"]
    assert contador.put(f"/calendar/events/{ev['id']}", body).status_code == 403
    # reprogramar notifica a los participantes
    body["start_at"], body["end_at"] = iso(start + timedelta(days=1)), iso(start + timedelta(days=1, hours=1))
    assert admin.put(f"/calendar/events/{ev['id']}", body).status_code == 200
    assert any(n["title"].startswith("Reunión reprogramada") for n in contador.get("/notifications").json()["items"])
    # iCalendar
    r = admin.get(f"/calendar/events/{ev['id']}/ics")
    assert r.status_code == 200 and "BEGIN:VEVENT" in r.text and "meet.google.com/abc-defg-hij" in r.text
    # cancelar
    r = admin.post(f"/calendar/events/{ev['id']}/cancel")
    assert r.json()["state"] == "cancelled"
    assert admin.post(f"/calendar/events/{ev['id']}/cancel").status_code == 422
    assert admin.delete(f"/calendar/events/{ev['id']}").status_code == 200
    assert admin.get(f"/calendar/events/{ev['id']}").status_code == 404


def test_validations(admin):
    t = datetime.now(timezone.utc)
    base = {"title": "X", "start_at": iso(t), "end_at": iso(t - timedelta(hours=1))}
    assert admin.post("/calendar/events", base).status_code == 422
    base["end_at"] = iso(t + timedelta(hours=1))
    assert admin.post("/calendar/events", {**base, "meet_link": "http://inseguro"}).status_code == 422
    assert admin.post("/calendar/events", {**base, "attendees": [{"email": "no-es-correo"}]}).status_code == 422
    assert admin.post("/calendar/events", {**base, "kind": "fiesta"}).status_code == 422
    assert admin.get("/calendar/events", params={"start": iso(t), "end": iso(t + timedelta(days=90))}).status_code == 422


def test_private_events_hidden(admin, contador, people):
    t = datetime.now(timezone.utc) + timedelta(days=3)
    r = admin.post("/calendar/events", {"title": "Privado", "visibility": "private", "start_at": iso(t), "end_at": iso(t + timedelta(hours=1))})
    eid = r.json()["id"]
    assert all(e["id"] != eid for e in contador.get("/calendar/events", params=window()).json())
    assert contador.get(f"/calendar/events/{eid}").status_code == 404


def test_reminders_dispatch(admin, contador, people):
    t = datetime.now(timezone.utc) + timedelta(minutes=10)
    r = admin.post("/calendar/events", {"title": "Llamada urgente", "kind": "call", "start_at": iso(t), "end_at": iso(t + timedelta(minutes=30)),
                                        "reminder_minutes": 15, "attendees": [{"user_id": uid(people, "contador@demo")}]})
    assert r.status_code == 200
    up = contador.get("/calendar/upcoming").json()
    assert any(e["title"] == "Llamada urgente" for e in up)
    notes = contador.get("/notifications").json()["items"]
    assert sum(n["title"] == "Recordatorio: Llamada urgente" for n in notes) == 1
    contador.get("/notifications")  # no se duplica
    assert sum(n["title"] == "Recordatorio: Llamada urgente" for n in contador.get("/notifications").json()["items"]) == 1


class FakeGoogle:
    def __init__(self):
        self.calls = []

    def handler(self, request: httpx.Request):
        self.calls.append((request.method, str(request.url)))
        url = str(request.url)
        if url.startswith(gcal.TOKEN_URL):
            form = parse_qs(request.content.decode())
            assert form["client_id"] == ["cid-test"]
            return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600,
                                             "scope": " ".join(gcal.SCOPES)})
        if url.startswith(gcal.USERINFO_URL):
            return httpx.Response(200, json={"email": "donald@example.com"})
        if url.startswith(gcal.EVENTS_URL):
            assert request.headers["Authorization"] == "Bearer at-1"
            q = parse_qs(urlparse(url).query)
            if request.method == "DELETE":
                return httpx.Response(204)
            assert q["conferenceDataVersion"] == ["1"] and q["sendUpdates"] == ["all"]
            body = json.loads(request.content)
            out = {"id": "gev123", "htmlLink": "https://calendar.google.com/event?eid=x", "summary": body["summary"]}
            if "conferenceData" in body:
                assert body["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"
                out["hangoutLink"] = "https://meet.google.com/xyz-abcd-efg"
            return httpx.Response(200, json=out)
        if url.startswith(gcal.REVOKE_URL):
            return httpx.Response(200)
        return httpx.Response(404)


def test_google_meet_flow(admin, client, monkeypatch):
    t = datetime.now(timezone.utc) + timedelta(days=4)
    ev = admin.post("/calendar/events", {"title": "Junta con Meet", "start_at": iso(t), "end_at": iso(t + timedelta(hours=1)),
                                         "create_meet": True}).json()
    assert "no está conectada" in ev["warning"] and not ev["meet_link"]
    assert admin.post(f"/calendar/events/{ev['id']}/meet").json()["code"] == "google_not_configured"
    assert admin.get("/calendar/google/connect").json()["code"] == "google_not_configured"

    monkeypatch.setenv("SYSTRA_GOOGLE_CLIENT_ID", "cid-test")
    monkeypatch.setenv("SYSTRA_GOOGLE_CLIENT_SECRET", "secret-test")
    fake = FakeGoogle()
    monkeypatch.setattr(gcal, "http", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler)))
    url = admin.get("/calendar/google/connect").json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["access_type"] == ["offline"] and "calendar.events" in q["scope"][0]
    assert q["redirect_uri"][0].endswith("/api/v1/calendar/google/callback")
    # estado manipulado -> error
    r = client.get("/api/v1/calendar/google/callback", params={"state": "malo", "code": "c"}, follow_redirects=False)
    assert r.status_code == 303 and "google=error" in r.headers["location"]
    r = client.get("/api/v1/calendar/google/callback", params={"state": q["state"][0], "code": "c"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/calendario?google=ok"
    meta = admin.get("/calendar/meta").json()["google"]
    assert meta == {"configured": True, "connected": True, "email": "donald@example.com"}
    with SessionLocal() as db:  # tokens cifrados en la base
        from app.models.calendar import GoogleAccount
        acct = db.query(GoogleAccount).one()
        assert "rt-1" not in acct.refresh_token_enc and gcal.dec(acct.refresh_token_enc) == "rt-1"

    r = admin.post(f"/calendar/events/{ev['id']}/meet")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["meet_link"] == "https://meet.google.com/xyz-abcd-efg" and d["meet_provider"] == "google" and d["google_event_id"] == "gev123"
    # crear directamente con Meet
    d2 = admin.post("/calendar/events", {"title": "Directo", "start_at": iso(t), "end_at": iso(t + timedelta(hours=1)),
                                         "create_meet": True}).json()
    assert d2["meet_link"].startswith("https://meet.google.com/") and "warning" not in d2
    # cancelar borra el evento en Google
    admin.post(f"/calendar/events/{d2['id']}/cancel")
    assert ("DELETE", f"{gcal.EVENTS_URL}/gev123?sendUpdates=all") in fake.calls
    assert admin.post("/calendar/google/disconnect").json() == {"ok": True}
    assert admin.get("/calendar/meta").json()["google"]["connected"] is False


def test_app_can_be_deactivated(admin):
    assert admin.post("/apps/calendario/deactivate").status_code == 200, admin.post("/apps/calendario/deactivate").text
    assert admin.get("/calendar/meta").status_code == 403
    assert admin.get("/notifications").status_code == 200
    assert admin.post("/apps/calendario/install").status_code == 200
    assert admin.get("/calendar/meta").status_code == 200


def test_purge_and_reseed(admin):
    with SessionLocal() as db:
        from app.models import Company
        c = db.get(Company, admin.company_id)
        cal_svc.purge_demo(db, c.id)
        db.commit()
        assert not db.query(CalendarEvent).filter_by(company_id=c.id, is_demo=True).count()
        assert cal_svc.seed_demo(db, c) == 10
        db.commit()
