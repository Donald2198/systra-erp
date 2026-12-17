"""Pruebas funcionales del núcleo contable (API de extremo a extremo)."""
from decimal import Decimal

from conftest import API, Api, login


def D(x):
    return Decimal(str(x))


# ------------------------------------------------------------------ seguridad
def test_login_and_lockout(client):
    assert client.post(API + "/auth/login", json={"email": "admin@systra.local", "password": "x"}).status_code == 401
    for _ in range(5):
        client.post(API + "/auth/login", json={"email": "consulta@demo.systra.local", "password": "malo"})
    r = client.post(API + "/auth/login", json={"email": "consulta@demo.systra.local", "password": "Demo1234*"})
    assert r.status_code == 423  # bloqueado tras 5 intentos


def test_requires_auth(client):
    assert client.get(API + "/accounts", headers={"X-Company-Id": "1"}).status_code == 401


def test_company_isolation(client, admin, clean):
    data = login(client, "contador@demo.systra.local", "Demo1234*")
    contador = Api(client, data["access_token"], admin.company_id)
    assert contador.get("/accounts").status_code == 200
    other = Api(client, data["access_token"], clean.company_id)
    assert other.get("/accounts").status_code == 403


def test_role_permissions(client, admin):
    aux = Api(client, login(client, "auxiliar@demo.systra.local", "Demo1234*")["access_token"], admin.company_id)
    accs = {a["code"]: a["id"] for a in aux.get("/accounts").json()}
    jid = aux.get("/journals").json()[0]["id"]
    body = {"journal_id": jid, "date": "2026-12-10", "description": "Prueba auxiliar", "post": True,
            "lines": [{"account_id": accs["61201000"], "debit": 100}, {"account_id": accs["11101000"], "credit": 100}]}
    assert aux.post("/entries", body).status_code == 403  # no puede contabilizar
    body["post"] = False
    r = aux.post("/entries", body)
    assert r.status_code == 200 and r.json()["state"] == "draft"
    assert aux.get("/users").status_code == 403
    consulta = Api(client, login(client, "auditor@demo.systra.local", "Demo1234*")["access_token"], admin.company_id)
    assert consulta.post("/entries", body).status_code == 403
    assert consulta.get("/audit").status_code == 200


# ------------------------------------------------------------------ catálogo
def test_catalog_loaded_from_excel(clean):
    accs = clean.get("/accounts").json()
    detail = [a for a in accs if not a["is_group"]]
    assert len(detail) == 204  # 205 cuentas de detalle del Excel original menos la provisión de incobrables eliminada
    codes = {a["code"] for a in accs}
    assert "11305000" in codes  # código de 7 dígitos corregido
    assert "11207000" not in codes and next(a for a in accs if a["code"] == "11206000")["name"] == "Anticipo a Proveedores"
    usd = {a["code"] for a in accs if a["currency_code"] == "USD"}
    assert {"11102002", "11104002", "21102000", "11104008", "11104010"} <= usd
    tree = {a["code"]: a for a in accs}
    assert tree["11101000"]["parent_id"] == tree["111"]["id"]
    assert tree["111"]["parent_id"] == tree["11"]["id"]


def test_catalog_import_preview_reports_issues(clean):
    from pathlib import Path
    # Excel original recibido (con el código 11206000 duplicado): el analizador debe detectarlo
    path = Path(__file__).resolve().parent / "fixtures" / "catalogo_original_con_duplicado.xlsx"
    r = clean.post("/accounts/import?preview=true", files={"file": ("c.xlsx", path.read_bytes())})
    assert r.status_code == 200
    msgs = " ".join(i["message"] for i in r.json()["issues"])
    assert "duplicado" in msgs and "7 dígitos" in msgs


def test_catalog_export_roundtrip(clean):
    r = clean.get("/accounts/export")
    assert r.status_code == 200
    r2 = clean.post("/accounts/import?preview=false", files={"file": ("cat.xlsx", r.content)})
    assert r2.status_code == 200, r2.text
    assert r2.json()["result"]["created"] == 0


def test_cannot_delete_account_with_moves(admin):
    acc = next(a for a in admin.get("/accounts?q=41101000").json())
    assert admin.delete(f"/accounts/{acc['id']}").status_code == 422


# ------------------------------------------------------------------ partida doble
def _entry(api, lines, date="2026-03-15", post=True, desc="Asiento de prueba"):
    jid = next(j["id"] for j in api.get("/journals").json() if j["code"] == "DIA")
    return api.post("/entries", {"journal_id": jid, "date": date, "description": desc, "post": post, "lines": lines})


def test_unbalanced_entry_rejected(clean):
    a = clean.accs
    r = _entry(clean, [{"account_id": a["11101000"], "debit": 100}, {"account_id": a["31101000"], "credit": 90}])
    assert r.status_code == 422 and "descuadrado" in r.json()["detail"]


def test_group_account_rejected(clean):
    a = clean.accs
    r = _entry(clean, [{"account_id": a["111"], "debit": 100}, {"account_id": a["31101000"], "credit": 100}])
    assert r.status_code == 422 and "grupo" in r.json()["detail"]


def test_currency_restricted_account(clean):
    a = clean.accs
    r = _entry(clean, [{"account_id": a["11104002"], "debit": 100}, {"account_id": a["31101000"], "credit": 100}])
    assert r.status_code == 422 and "USD" in r.json()["detail"]


def test_post_reverse_and_immutability(clean):
    a = clean.accs
    r = _entry(clean, [{"account_id": a["11102001"], "debit": 50000}, {"account_id": a["31101000"], "credit": 50000}])
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["state"] == "posted" and e["number"].startswith("DIA/2026/")
    assert clean.delete(f"/entries/{e['id']}").status_code == 422
    rev = clean.post(f"/entries/{e['id']}/reverse", {"reason": "error"})
    assert rev.status_code == 200
    assert clean.post(f"/entries/{e['id']}/reverse", {}).status_code == 422
    tb = clean.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    row = next(x for x in tb["rows"] if x["code"] == "11102001")
    assert D(row["closing_debit"]) == 0 and D(row["debit"]) == 50000


def test_closed_period_protected(clean):
    a = clean.accs
    fy = next(f for f in clean.get("/fiscal-years").json() if f["year"] == 2026)
    jan = next(p for p in fy["periods"] if p["month"] == 1)
    assert clean.post(f"/periods/{jan['id']}/close").status_code == 200
    r = _entry(clean, [{"account_id": a["11102001"], "debit": 10}, {"account_id": a["31101000"], "credit": 10}], date="2026-01-20")
    assert r.status_code == 422 and "cerrado" in r.json()["detail"]
    assert clean.post(f"/periods/{jan['id']}/reopen").status_code == 200


# ------------------------------------------------------------------ facturación, retenciones y diferencial cambiario
def _partner(api, **kw):
    r = api.post("/partners", {"name": kw.pop("name"), **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_sale_invoice_payment_with_withholding(clean):
    a = clean.accs
    cust = _partner(clean, name="Cliente Retenedor", is_customer=True, is_withholding_agent=True, payment_terms_days=30)
    bank = clean.post("/bank/accounts", {"name": "BAC C$", "currency_code": "NIO", "account_id": a["11104004"]}).json()
    inv = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-04-10", "post": True,
                                   "withholding_codes": ["RET-IR-2-V"],
                                   "lines": [{"account_id": a["41101000"], "quantity": 10, "unit_price": 1000, "tax_codes": ["IVA-15"]}]})
    assert inv.status_code == 200, inv.text
    inv = inv.json()
    assert D(inv["amount_untaxed"]) == 10000 and D(inv["amount_tax"]) == 1500 and D(inv["amount_total"]) == 11500
    assert inv["due_date"] == "2026-05-10"
    pay = clean.post("/payments", {"payment_type": "inbound", "partner_id": cust["id"], "bank_account_id": bank["id"], "date": "2026-05-05",
                                   "allocations": [{"invoice_id": inv["id"], "amount": 11500}]})
    assert pay.status_code == 200, pay.text
    p = pay.json()
    assert D(p["amount"]) == 11300 and D(p["withholding_amount"]) == 200  # 2% sobre 10,000
    inv2 = clean.get(f"/invoices/{inv['id']}").json()
    assert inv2["payment_state"] == "paid" and D(inv2["amount_residual"]) == 0
    tb = clean.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    rows = {r["code"]: r for r in tb["rows"]}
    assert D(rows["11402000"]["closing_debit"]) == 200
    assert D(rows["21501000"]["closing_credit"]) == 1500
    # anulación del pago restituye el saldo
    assert clean.post(f"/payments/{p['id']}/cancel", {}).status_code == 200
    assert D(clean.get(f"/invoices/{inv['id']}").json()["amount_residual"]) == 11500
    assert clean.post(f"/invoices/{inv['id']}/cancel", {}).status_code == 200


def test_overpayment_rejected(clean):
    a = clean.accs
    cust = _partner(clean, name="Cliente Simple", is_customer=True)
    bank = clean.get("/bank/accounts").json()[0]
    inv = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-04-11", "post": True,
                                   "lines": [{"account_id": a["41102000"], "quantity": 1, "unit_price": 100}]}).json()
    r = clean.post("/payments", {"payment_type": "inbound", "partner_id": cust["id"], "bank_account_id": bank["id"], "date": "2026-04-12",
                                 "allocations": [{"invoice_id": inv["id"], "amount": 150}]})
    assert r.status_code == 422


def test_usd_invoice_realized_fx_difference(clean):
    a = clean.accs
    cust = _partner(clean, name="Foreign Buyer", is_customer=True, country="US")
    usd_bank = clean.post("/bank/accounts", {"name": "Avanz US$", "currency_code": "USD", "account_id": a["11104002"]}).json()
    clean.post("/exchange-rates", {"currency_code": "USD", "date": "2026-06-01", "rate": "36.0000"})
    inv = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-06-02", "currency_code": "USD",
                                   "post": True, "lines": [{"account_id": a["41101000"], "quantity": 1, "unit_price": 1000, "tax_codes": ["IVA-0"]}]}).json()
    assert D(inv["exchange_rate"]) == 36
    clean.post("/exchange-rates", {"currency_code": "USD", "date": "2026-07-01", "rate": "36.5000"})
    p = clean.post("/payments", {"payment_type": "inbound", "partner_id": cust["id"], "bank_account_id": usd_bank["id"], "date": "2026-07-02",
                                 "allocations": [{"invoice_id": inv["id"], "amount": 1000}]})
    assert p.status_code == 200, p.text
    assert D(p.json()["amount"]) == 1000
    gl = clean.get(f"/reports/general-ledger?date_from=2026-07-01&date_to=2026-07-31&account_ids={a['71105000']}").json()
    assert D(gl["accounts"][0]["credit"]) == 500  # (36.5 - 36.0) * 1000
    clean.post("/exchange-rates", {"currency_code": "USD", "date": "2026-07-31", "rate": "37.0000"})
    prev = clean.post("/fx-revaluation", {"date": "2026-07-31", "preview": True}).json()
    assert D(prev["net"]) == 500  # US$1,000 en banco revaluados de 36.5 a 37.0
    done = clean.post("/fx-revaluation", {"date": "2026-07-31", "preview": False}).json()
    assert done["entry"]


def test_purchase_with_withholdings(clean):
    a = clean.accs
    sup = _partner(clean, name="Proveedor Servicios", is_supplier=True)
    bank = next(b for b in clean.get("/bank/accounts").json() if b["currency_code"] == "NIO")
    bill = clean.post("/invoices", {"move_type": "in_invoice", "partner_id": sup["id"], "date": "2026-08-05", "post": True,
                                    "withholding_codes": ["RET-IR-2", "RET-IMI-1"],
                                    "lines": [{"account_id": a["62226000"], "quantity": 1, "unit_price": 20000, "tax_codes": ["IVA-15-C"]}]}).json()
    assert D(bill["amount_total"]) == 23000
    p = clean.post("/payments", {"payment_type": "outbound", "partner_id": sup["id"], "bank_account_id": bank["id"], "date": "2026-08-20",
                                 "allocations": [{"invoice_id": bill["id"], "amount": 23000}]}).json()
    assert D(p["amount"]) == 22400  # 23,000 - 2% (400) - 1% (200)
    s = clean.get("/reports/tax-summary?date_from=2026-08-01&date_to=2026-08-31").json()
    rows = {r["code"]: r for r in s["rows"]}
    assert D(rows["RET-IR-2"]["net"]) == 400 and D(rows["RET-IMI-1"]["net"]) == 200


# ------------------------------------------------------------------ activos y cierre
def test_fixed_asset_depreciation(clean):
    a = clean.accs
    r = clean.post("/assets", {"code": "T-1", "name": "Laptop", "category": "Cómputo", "acquisition_date": "2026-01-10", "cost": 30000,
                               "salvage_value": 0, "useful_life_months": 24, "asset_account_id": a["12108000"],
                               "depreciation_account_id": a["19105000"], "expense_account_id": a["61305000"]})
    assert r.status_code == 200, r.text
    sched = r.json()["schedule"]
    assert len(sched) == 24 and sum(D(x["amount"]) for x in sched) == 30000
    d = clean.post("/assets/depreciate", {"date": "2026-03-31"}).json()
    assert len(d["entries"]) == 3 and D(d["total"]) == 3750
    again = clean.post("/assets/depreciate", {"date": "2026-03-31"}).json()
    assert again["entries"] == []  # idempotente


def test_reports_consistency_and_year_close(clean):
    bs = clean.get("/reports/balance-sheet?as_of=2026-12-31").json()
    assert bs["balanced"]
    inc = clean.get("/reports/income-statement?date_from=2026-01-01&date_to=2026-12-31").json()
    assert D(inc["net_income"]) == D(bs["current_result"])
    cf = clean.get("/reports/cash-flow?date_from=2026-01-01&date_to=2026-12-31").json()
    assert D(cf["unexplained_difference"]) == 0
    fy = next(f for f in clean.get("/fiscal-years").json() if f["year"] == 2026)
    r = clean.post(f"/fiscal-years/{fy['id']}/close")
    assert r.status_code == 200, r.text
    assert D(r.json()["net_result"]) == D(inc["net_income"])
    bs2 = clean.get("/reports/balance-sheet?as_of=2027-01-01").json()
    assert bs2["balanced"] and D(bs2["current_result"]) == 0
    retained = next(x for x in bs2["equity"] if x["code"] == "31103000")
    assert D(retained["amount"]) == D(inc["net_income"])
    inc_after = clean.get("/reports/income-statement?date_from=2026-01-01&date_to=2026-12-31").json()
    assert D(inc_after["net_income"]) == D(inc["net_income"])  # el asiento de cierre no altera el estado de resultados
    a = clean.accs
    assert _entry(clean, [{"account_id": a["11102001"], "debit": 1}, {"account_id": a["31101000"], "credit": 1}], date="2026-05-05").status_code == 422
    assert clean.post(f"/fiscal-years/{fy['id']}/reopen").status_code == 200
    assert clean.get("/reports/balance-sheet?as_of=2027-01-01").json()["balanced"]


# ------------------------------------------------------------------ datos demo
def test_demo_reports_balanced(admin):
    tb = admin.get("/reports/trial-balance?date_from=2025-01-01&date_to=2026-12-31").json()
    assert tb["totals"]["balanced"]
    for d in ("2025-12-31", "2026-06-30"):
        assert admin.get(f"/reports/balance-sheet?as_of={d}").json()["balanced"]
    dash = admin.get("/reports/dashboard").json()
    assert D(dash["kpis"]["revenue_ytd"]) > 0 and len(dash["monthly"]) == 12
    for url in ("/reports/trial-balance", "/reports/balance-sheet", "/reports/income-statement", "/reports/cash-flow",
                "/reports/general-ledger", "/reports/journal", "/reports/aging", "/invoices?kind=sale", "/partners/export"):
        sep = "&" if "?" in url else "?"
        r = admin.get(url + (sep + "format=xlsx" if "export" not in url else ""))
        assert r.status_code == 200 and r.content[:2] == b"PK", url


def test_bank_reconciliation_demo(admin):
    bac = next(b for b in admin.get("/bank/accounts").json() if b["name"].startswith("BAC"))
    rep = admin.get(f"/bank/accounts/{bac['id']}/reconciliation").json()
    assert D(rep["difference"]) == 0
    assert len(rep["unreconciled_statement_lines"]) == 2


def test_audit_trail(admin):
    logs = admin.get("/audit?limit=50").json()
    assert logs["total"] > 0
    actions = {l["action"] for l in logs["items"]}
    assert actions & {"create", "post", "login"}


def test_attachments(admin):
    e = admin.get("/entries?limit=1").json()["items"][0]
    r = admin.post("/attachments", data={"res_model": "JournalEntry", "res_id": e["id"]}, files={"file": ("soporte.pdf", b"%PDF-1.4 test")})
    assert r.status_code == 200, r.text
    lst = admin.get(f"/attachments?res_model=JournalEntry&res_id={e['id']}").json()
    assert lst and admin.get(f"/attachments/{lst[0]['id']}/download").content == b"%PDF-1.4 test"
    bad = admin.post("/attachments", data={"res_model": "JournalEntry", "res_id": e["id"]}, files={"file": ("x.exe", b"MZ")})
    assert bad.status_code == 422


def test_demo_purge_keeps_configuration(admin):
    n_accounts = len(admin.get("/accounts").json())
    n_taxes = len(admin.get("/taxes").json())
    r = admin.post("/demo/purge")
    assert r.status_code == 200, r.text
    st = admin.get("/demo/status").json()
    assert st["entries"] == 0 and st["invoices"] == 0 and st["partners"] == 0
    assert len(admin.get("/accounts").json()) == n_accounts and len(admin.get("/taxes").json()) == n_taxes
    tb = admin.get("/reports/trial-balance?date_from=2025-01-01&date_to=2026-12-31").json()
    assert all(not r["is_group"] or True for r in tb["rows"]) and tb["totals"]["balanced"]
    r = admin.post("/demo/load")
    assert r.status_code == 200, r.text
    assert admin.get("/demo/status").json()["entries"] > 500
