import os
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="systra_test_")
# Use SYSTRA_TEST_DATABASE_URL para probar contra PostgreSQL (base vacía)
os.environ["SYSTRA_DATABASE_URL"] = os.environ.get("SYSTRA_TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["SYSTRA_STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["SYSTRA_LOAD_DEMO_ON_INIT"] = "true"
os.environ["SYSTRA_SCHEDULER_ENABLED"] = "false"
os.environ.pop("SYSTRA_SMTP_HOST", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

API = "/api/v1"


class Api:
    def __init__(self, client, token=None, company_id=None):
        self.c, self.token, self.company_id = client, token, company_id

    def h(self):
        h = {}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.company_id:
            h["X-Company-Id"] = str(self.company_id)
        return h

    def get(self, url, **kw):
        return self.c.get(API + url, headers=self.h(), **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(API + url, json=json, headers=self.h(), **kw)

    def put(self, url, json=None, **kw):
        return self.c.put(API + url, json=json, headers=self.h(), **kw)

    def delete(self, url, **kw):
        return self.c.delete(API + url, headers=self.h(), **kw)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def login(client, email, password):
    r = client.post(API + "/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="session")
def admin(client):
    data = login(client, "admin@systra.local", "Admin123*")
    demo = next(c for c in data["user"]["companies"] if c["is_demo"])
    return Api(client, data["access_token"], demo["id"])


@pytest.fixture(scope="session")
def clean(client, admin):
    """Empresa nueva sin datos de demostración, para pruebas transaccionales controladas."""
    r = client.post(API + "/companies", data={"name": "Empresa Prueba"}, headers={"Authorization": f"Bearer {admin.token}"})
    assert r.status_code == 200, r.text
    cid = r.json()["company"]["id"]
    api = Api(client, admin.token, cid)
    accs = {a["code"]: a["id"] for a in api.get("/accounts").json()}
    api.accs = accs
    api.post("/exchange-rates", {"currency_code": "USD", "date": "2026-01-01", "rate": "36.6243"})
    return api
