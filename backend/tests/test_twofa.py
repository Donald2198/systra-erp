"""Verificación en dos pasos (TOTP) en el inicio de sesión."""
from conftest import API, Api, login
from app.services import twofa


def _code(secret, delta=0):
    return twofa.totp(secret, twofa.current_step() + delta)


def test_totp_rfc6238_vector():
    # RFC 6238, anexo B (SHA-1, secreto "12345678901234567890"), T = 59 s -> 94287082 (8 dígitos) -> 287082 (6)
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert twofa.totp(secret, 59 // 30) == "287082"


def test_enable_login_and_disable_2fa(client, admin):
    r = admin.post("/users", {"email": "dosfactores@empresa.com.ni", "full_name": "Usuario 2FA", "password": "Clave2FA*x9",
                              "role_id": next(x["id"] for x in admin.get("/roles").json() if x["code"] == "contador")})
    assert r.status_code == 200, r.text
    assert "totp_secret" not in r.json()
    data = login(client, "dosfactores@empresa.com.ni", "Clave2FA*x9")
    u = Api(client, data["access_token"])
    setup = u.post("/auth/2fa/setup").json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/SyStra%20ERP:") and len(setup["secret"]) >= 32
    assert u.post("/auth/2fa/enable", {"code": "000000"}).status_code == 422
    r = u.post("/auth/2fa/enable", {"code": _code(setup["secret"])})
    assert r.status_code == 200, r.text
    recovery = r.json()["recovery_codes"]
    assert len(recovery) == 8 and u.get("/auth/2fa").json() == {"enabled": True, "recovery_codes_left": 8}
    # ahora la contraseña sola no da acceso
    r = client.post(API + "/auth/login", json={"email": "dosfactores@empresa.com.ni", "password": "Clave2FA*x9"})
    assert r.status_code == 200 and r.json()["mfa_required"] and "access_token" not in r.json()
    mfa = r.json()["mfa_token"]
    # el token intermedio no sirve como sesión
    assert client.get(API + "/auth/me", headers={"Authorization": f"Bearer {mfa}"}).status_code == 401
    assert client.post(API + "/auth/login/2fa", json={"mfa_token": mfa, "code": "123456"}).status_code == 401
    r = client.post(API + "/auth/login/2fa", json={"mfa_token": mfa, "code": _code(setup["secret"], 1)})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["totp_enabled"] is True
    # un código ya usado no se acepta otra vez
    assert client.post(API + "/auth/login/2fa", json={"mfa_token": mfa, "code": _code(setup["secret"], 1)}).status_code == 401
    # código de recuperación: sirve una sola vez
    r = client.post(API + "/auth/login/2fa", json={"mfa_token": mfa, "code": recovery[0].lower()})
    assert r.status_code == 200, r.text
    assert client.post(API + "/auth/login/2fa", json={"mfa_token": mfa, "code": recovery[0]}).status_code == 401
    tok = r.json()["access_token"]
    u = Api(client, tok)
    assert u.get("/auth/2fa").json()["recovery_codes_left"] == 7
    # el administrador puede restablecerla (teléfono perdido)
    uid = r.json()["user"]["id"]
    users = admin.get("/users").json()
    assert next(x for x in users if x["id"] == uid)["totp_enabled"] is True and all("totp_secret" not in x for x in users)
    assert admin.post(f"/users/{uid}/reset-2fa").status_code == 200
    r = client.post(API + "/auth/login", json={"email": "dosfactores@empresa.com.ni", "password": "Clave2FA*x9"})
    assert "access_token" in r.json()


def test_user_disables_own_2fa(client):
    data = login(client, "contador@systra.local", "Contador123*")
    u = Api(client, data["access_token"])
    s = u.post("/auth/2fa/setup").json()["secret"]
    assert u.post("/auth/2fa/enable", {"code": _code(s)}).status_code == 200
    assert u.post("/auth/2fa/disable", {"password": "mala", "code": _code(s, 1)}).status_code == 422
    assert u.post("/auth/2fa/disable", {"password": "Contador123*", "code": _code(s, 1)}).status_code == 200
    assert "access_token" in login(client, "contador@systra.local", "Contador123*")
