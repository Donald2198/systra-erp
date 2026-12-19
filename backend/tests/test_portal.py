"""Portal de aplicaciones: módulos por empresa, permisos, mensajería, notificaciones y actividades."""
from conftest import Api, login


def _apps(api):
    r = api.get("/apps")
    assert r.status_code == 200, r.text
    return {a["code"]: a for a in r.json()["apps"]}


def test_apps_registry_and_defaults(clean):
    apps = _apps(clean)
    assert len(apps) == 29
    assert apps["contabilidad"]["state"] == "active" and apps["contabilidad"]["core"]
    assert apps["facturacion"]["state"] == "active"
    assert apps["nomina"]["state"] == "active"
    assert apps["inventarios"]["state"] == "active" and apps["ventas"]["state"] == "active"
    assert sum(a["status"] == "available" for a in apps.values()) >= 28  # 18 previas + 10 de operaciones


def test_coming_app_cannot_be_installed(clean):
    from app.core import apps as reg
    coming = [a for a in reg.APPS if a.get("status") == "coming"]
    if not coming:  # todas las apps del registro ya están disponibles
        assert clean.post("/apps/no_existe/install").status_code in (404, 422)
        return
    r = clean.post(f"/apps/{coming[0]["code"]}/install")
    assert r.status_code == 422 and r.json()["code"] == "app_not_available"


def test_core_and_dependencies_protected(clean):
    assert clean.post("/apps/contabilidad/deactivate").json()["code"] == "app_core"
    r = clean.post("/apps/contactos/deactivate")  # Facturación depende de Contactos
    assert r.status_code == 422 and "Facturación" in r.json()["detail"]


def test_deactivate_blocks_api_and_reactivate(clean):
    assert clean.get("/bank/accounts").status_code == 200
    assert clean.post("/apps/tesoreria/deactivate").json()["code"] == "app_dependency"  # Finanzas y Caja de resguardo dependen de ella
    for dep in ("finanzas", "caja_resguardo"):
        assert clean.post(f"/apps/{dep}/deactivate").status_code == 200
    r = clean.post("/apps/tesoreria/deactivate")
    assert r.status_code == 200, r.text
    r = clean.get("/bank/accounts")
    assert r.status_code == 403 and r.json()["code"] == "app_inactive"
    assert _apps(clean)["tesoreria"]["state"] == "inactive"
    r = clean.post("/apps/tesoreria/install")
    assert r.status_code == 200 and r.json()["activated"] == ["tesoreria"]
    assert clean.get("/bank/accounts").status_code == 200
    for dep in ("finanzas", "caja_resguardo"):
        assert clean.post(f"/apps/{dep}/install").status_code == 200


def test_install_activates_dependencies(clean):
    for code in ("pos", "ventas", "control_compras", "compras", "crm"):  # apps que dependen de Facturación/Contactos
        assert clean.post(f"/apps/{code}/deactivate").status_code == 200
    for dep in ("finanzas", "caja_resguardo"):
        assert clean.post(f"/apps/{dep}/deactivate").status_code == 200
    assert clean.post("/apps/tesoreria/deactivate").status_code == 200
    assert clean.post("/apps/facturacion/deactivate").status_code == 200
    assert clean.post("/apps/contactos/deactivate").status_code == 200
    assert clean.get("/partners").status_code == 403
    r = clean.post("/apps/tesoreria/install")
    assert set(r.json()["activated"]) == {"tesoreria", "facturacion", "contactos"}
    assert clean.get("/partners").status_code == 200
    r = clean.post("/apps/caja_resguardo/install")
    assert r.json()["activated"] == ["caja_resguardo"]
    assert clean.post("/apps/finanzas/install").status_code == 200
    for code in ("pos", "control_compras", "crm"):
        assert clean.post(f"/apps/{code}/install").status_code == 200


def test_configure_label_and_order(clean):
    r = clean.put("/apps/contabilidad", {"label": "Contabilidad NIC", "sequence": 1})
    assert r.status_code == 200
    a = _apps(clean)["contabilidad"]
    assert a["label"] == "Contabilidad NIC" and a["sequence"] == 1
    assert clean.put("/apps/contabilidad", {"label": "x" * 41}).status_code == 422
    clean.put("/apps/contabilidad", {"label": ""})
    assert _apps(clean)["contabilidad"]["label"] == "Contabilidad"


def test_apps_permissions_by_role(client, admin):
    d = login(client, "auxiliar@demo.systra.local", "Demo1234*")
    aux = Api(client, d["access_token"], admin.company_id)
    apps = _apps(aux)
    assert apps["contabilidad"]["accessible"] and not apps["aplicaciones"]["accessible"]
    assert aux.post("/apps/activos/deactivate").status_code == 403
    d = login(client, "cajero@demo.systra.local", "Demo1234*")
    caj = _apps(Api(client, d["access_token"], admin.company_id))
    assert caj["tesoreria"]["accessible"] and not caj["auditoria"]["accessible"]
    # v0.7: Tesorería está integrada en Contabilidad; el cajero entra a Contabilidad solo por su menú de Tesorería
    assert caj["contabilidad"]["accessible"] and caj["contabilidad"].get("via_children")
    assert caj["tesoreria"]["hosted_by"] == "contabilidad"


def test_messages_between_users(client, admin):
    d = login(client, "contador@demo.systra.local", "Demo1234*")
    cont = Api(client, d["access_token"], admin.company_id)
    cont_id = d["user"]["id"]
    before = admin.get("/messages/unread").json()["total"]
    r = cont.post("/messages", {"recipient_id": client.get("/api/v1/auth/me", headers=admin.h()).json()["id"], "body": "Prueba de mensaje"})
    assert r.status_code == 200, r.text
    assert admin.get("/messages/unread").json()["total"] == before + 1
    th = admin.get(f"/messages/with/{cont_id}").json()
    assert th[-1]["body"] == "Prueba de mensaje"
    assert admin.get("/messages/unread").json()["total"] <= before  # se marcó como leído al abrir
    convs = admin.get("/messages/conversations").json()
    assert any(c["user_id"] == cont_id for c in convs)
    # no se puede escribir a alguien fuera de la empresa ni a sí mismo
    assert cont.post("/messages", {"recipient_id": 999999, "body": "x"}).status_code == 404
    assert cont.post("/messages", {"recipient_id": cont_id, "body": "x"}).status_code == 422


def test_notification_when_other_user_posts_entry(client, admin):
    d = login(client, "auxiliar@demo.systra.local", "Demo1234*")
    aux = Api(client, d["access_token"], admin.company_id)
    accs = {a["code"]: a["id"] for a in admin.get("/accounts").json()}
    jid = next(j["id"] for j in admin.get("/journals").json() if j["code"] == "DIA")
    r = aux.post("/entries", {"journal_id": jid, "date": "2026-12-10", "description": "Asiento del auxiliar", "lines": [
        {"account_id": accs["61219000"], "debit": 100}, {"account_id": accs["11101000"], "credit": 100}]})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert admin.post(f"/entries/{eid}/post").status_code == 200
    notes = aux.get("/notifications").json()
    assert notes["unread"] >= 1 and "contabilizó su asiento" in notes["items"][0]["title"]
    aux.post("/notifications/read")
    assert aux.get("/notifications").json()["unread"] == 0


def test_activities_respect_permissions(client, admin):
    acts = admin.get("/activities").json()
    assert any(a["app"] == "contabilidad" for a in acts)
    # El auditor (solo lectura) no recibe tareas que no puede ejecutar
    d = login(client, "auditor@demo.systra.local", "Demo1234*")
    q = Api(client, d["access_token"], admin.company_id)
    assert not [a for a in q.get("/activities").json() if a["app"] not in ("conversaciones", "facturacion")]
