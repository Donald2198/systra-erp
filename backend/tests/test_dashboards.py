"""Tableros personalizables."""
from conftest import Api, login


def test_catalog_and_templates(admin):
    r = admin.get("/dashboards/widgets").json()
    keys = {w["key"] for w in r["widgets"]}
    assert {"cash", "monthly_pnl", "aging", "top_suppliers"} <= keys
    assert all(w["allowed"] for w in r["widgets"])
    assert {t["key"] for t in r["templates"]} == {"blank", "gerencial", "tesoreria", "cobranza"}


def test_demo_dashboards_visible(admin):
    names = {d["name"] for d in admin.get("/dashboards").json()}
    assert {"Tablero gerencial (DEMO)", "Cobranza y cartera (DEMO)", "Mi tesorería (DEMO)"} <= names


def test_crud_validation_and_data(admin):
    r = admin.post("/dashboards", {"name": "Prueba", "widgets": [{"key": "cash", "size": 1}, {"key": "monthly_pnl", "size": 1}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["widgets"][1]["size"] == 2  # tamaño ajustado al mínimo permitido para gráficos
    assert admin.post("/dashboards", {"name": "Mal", "widgets": [{"key": "no_existe"}]}).status_code == 422
    r = admin.put(f"/dashboards/{d['id']}", {"name": "Prueba 2", "shared": True, "widgets": [{"key": "revenue_ytd"}]})
    assert r.json()["name"] == "Prueba 2" and len(r.json()["widgets"]) == 1
    vals = admin.get("/dashboards/data", params={"as_of": "2026-12-15"}).json()["values"]
    assert float(vals["revenue_ytd"]) > 0 and len(vals["monthly_pnl"]) == 12 and "receivable" in vals["aging"]
    assert admin.delete(f"/dashboards/{d['id']}").status_code == 200


def test_privacy_sharing_and_permissions(client, admin):
    priv = admin.post("/dashboards", {"name": "Privado", "widgets": []}).json()
    d = login(client, "contralor@demo.systra.local", "Demo1234*")
    other = Api(client, d["access_token"], admin.company_id)
    names = {x["name"] for x in other.get("/dashboards").json()}
    assert "Privado" not in names and "Tablero gerencial (DEMO)" in names
    assert other.get(f"/dashboards/{priv['id']}").status_code == 404
    shared = next(x for x in other.get("/dashboards").json() if x["name"] == "Tablero gerencial (DEMO)")
    assert not shared["can_edit"]
    assert other.put(f"/dashboards/{shared['id']}", {"name": "X", "widgets": []}).status_code == 403
    copy = other.post(f"/dashboards/{shared['id']}/duplicate").json()
    assert copy["can_edit"] and not copy["shared"] and len(copy["widgets"]) == len(shared["widgets"])
    # el cajero no tiene reports.read: no recibe esos valores
    d = login(client, "cajero@demo.systra.local", "Demo1234*")
    caj = Api(client, d["access_token"], admin.company_id)
    vals = caj.get("/dashboards/data").json()["values"]
    assert "cash" in vals and "revenue_ytd" not in vals and "monthly_pnl" not in vals
