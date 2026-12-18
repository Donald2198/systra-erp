"""Recorrido de humo: toda consulta GET sin parámetros de ruta responde sin error interno, para admin y contador."""
import re

from conftest import Api, login

SKIP = re.compile(r"google/(connect|callback)|/export|xlsx|\.ics|backup|download|print")


def _paths(client):
    spec = client.get("/openapi.json").json()
    return [p for p, ops in spec["paths"].items() if "get" in ops and "{" not in p and not SKIP.search(p)]


def _run(client, api):
    bad = []
    for p in _paths(client):
        r = client.get(p, headers=api.h())
        if r.status_code >= 500 or r.status_code == 404:
            bad.append(f"{p} {r.status_code}")
    return bad


def test_smoke_admin(client, admin):
    assert _run(client, admin) == []


def test_smoke_contador(client, admin):
    data = login(client, "contador@systra.local", "Contador123*")
    assert _run(client, Api(client, data["access_token"], admin.company_id)) == []


def test_stock_moves_without_filters(admin):
    r = admin.get("/stock/moves")
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list) and r.json()
