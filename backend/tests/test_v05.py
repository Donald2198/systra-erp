"""Pruebas v0.5: Finanzas, Caja de resguardo, Documentos, DGI/VET, numeración fiscal y restauración de respaldos."""
import io
from decimal import Decimal as D

from openpyxl import load_workbook

from conftest import Api, login
from test_core import _partner


def _bank(api, cur="NIO"):
    banks = [b for b in api.get("/bank/accounts").json() if b["currency_code"] == cur]
    if banks:
        return banks[0]
    code = "11104004" if cur == "NIO" else "11104002"
    r = api.post("/bank/accounts", {"name": f"Banco {cur}", "currency_code": cur, "account_id": api.accs[code]})
    assert r.status_code == 200, r.text
    return r.json()


def _second_user(client, admin_api, email, role="gerente_general"):
    roles = {r["code"]: r["id"] for r in admin_api.get("/roles").json()}
    r = admin_api.post("/users", {"email": email, "full_name": "Usuario " + role, "password": "Segura12345*", "role_id": roles[role]})
    assert r.status_code == 200, r.text
    tok = login(client, email, "Segura12345*")
    return Api(client, tok["access_token"], admin_api.company_id), r.json()


def test_new_apps_available(clean):
    apps = {a["code"]: a for a in clean.get("/apps").json()["apps"]}
    for code in ("finanzas", "caja_resguardo", "documentos"):
        assert apps[code]["status"] == "available" and apps[code]["state"] == "active"


def test_credit_line_and_investment(clean):
    bank = _bank(clean)
    r = clean.post("/finance/instruments", {"kind": "credit_line", "name": "Línea BAC", "limit_amount": 100000, "rate": 12,
                                            "start_date": "2026-02-01"})
    assert r.status_code == 200, r.text
    line = r.json()
    assert line["account_code"] == "21301000"
    mv = lambda iid, **k: clean.post(f"/finance/instruments/{iid}/movements", {"bank_account_id": bank["id"], **k})  # noqa: E731
    assert mv(line["id"], kind="draw", date="2026-02-10", amount=150000).status_code == 422  # excede el cupo
    r = mv(line["id"], kind="draw", date="2026-02-10", amount=80000)
    assert r.status_code == 200, r.text
    assert D(str(r.json()["available"])) == 20000
    assert mv(line["id"], kind="repay", date="2026-03-10", amount=90000).status_code == 422
    r = mv(line["id"], kind="repay", date="2026-03-10", amount=30000)
    r = mv(line["id"], kind="interest", date="2026-03-10", amount=800)
    d = r.json()
    assert D(str(d["balance"])) == 50000 and D(str(d["interest_total"])) == 800 and len(d["movements"]) == 3
    inv = clean.post("/finance/instruments", {"kind": "investment", "name": "CDP", "rate": 6, "start_date": "2026-02-01"}).json()
    assert inv["account_code"] == "11507000"
    assert mv(inv["id"], kind="invest", date="2026-02-15", amount=40000).status_code == 200
    assert mv(inv["id"], kind="withdraw", date="2026-03-15", amount=50000).status_code == 422
    bs = clean.get("/reports/balance-sheet?as_of=2026-12-31").json()
    assert bs["balanced"]
    lst = clean.get("/finance/instruments").json()
    assert D(str(lst["totals_nio"]["debt"])) == 50000 and D(str(lst["totals_nio"]["investments"])) == 40000
    a = clean.get("/finance/analysis?as_of=2026-12-31").json()
    assert {g["key"] for g in a["groups"]} == {"liquidez", "endeudamiento", "rentabilidad", "actividad"}


def test_cash_forecast(clean):
    a = clean.accs
    cust = _partner(clean, name="Cliente Flujo", is_customer=True, payment_terms_days=10)
    r = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-11-20", "post": True,
                                 "lines": [{"account_id": a["41101000"], "quantity": 1, "unit_price": 10000, "tax_codes": ["IVA-15"]}]})
    assert r.status_code == 200, r.text
    assert clean.post("/finance/plan", {"date": "2026-12-05", "description": "Planilla", "direction": "out", "amount": 3000,
                                        "recurrence": "monthly"}).status_code == 200
    f = clean.get("/finance/forecast?start=2026-12-01&weeks=8").json()
    assert D(str(f["totals"]["collections"])) >= 11500  # factura vencida el 30/11 → primera semana
    assert D(str(f["totals"]["plan_out"])) == 6000  # diciembre y enero
    assert D(str(f["closing"])) == D(str(f["opening"])) + D(str(f["totals"]["net"]))


def test_vault_movements_and_count(client, clean):
    bank = _bank(clean)
    r = clean.post("/vaults", {"name": "Bóveda principal", "max_amount": 50000})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["account_code"].startswith("11106")
    r = clean.post(f"/vaults/{v['id']}/movements", {"direction": "in", "date": "2026-06-01", "amount": 40000, "bank_account_id": bank["id"]})
    assert r.status_code == 200, r.text
    assert clean.post(f"/vaults/{v['id']}/movements", {"direction": "out", "date": "2026-06-02", "amount": 90000,
                                                        "bank_account_id": bank["id"]}).status_code == 422
    r = clean.post(f"/vaults/{v['id']}/movements", {"direction": "in", "date": "2026-06-03", "amount": 20000, "bank_account_id": bank["id"]})
    assert r.json()["warning"]  # supera el tope asegurado
    r = clean.post(f"/vaults/{v['id']}/counts", {"date": "2026-06-05", "denominations": {"bill:1000": 59, "bill:500": 1, "coin:0.25": 4}})
    assert r.status_code == 200, r.text
    cnt = r.json()
    assert D(str(cnt["counted"])) == 59501 and D(str(cnt["difference"])) == -499
    assert clean.post(f"/vaults/counts/{cnt['id']}/approve").status_code == 422  # control dual
    boss, _ = _second_user(client, clean, "gerente.boveda@prueba.local")
    r = boss.post(f"/vaults/counts/{cnt['id']}/approve")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "approved" and r.json()["entry_id"]
    d = clean.get(f"/vaults/{v['id']}").json()
    assert D(str(d["balance"])) == 59501 and D(str(d["last_count_difference"])) == -499
    assert clean.get("/reports/balance-sheet?as_of=2026-12-31").json()["balanced"]


def test_documents_versions_and_signatures(client, clean):
    f = clean.post("/documents/folders", {"name": "Contratos"}).json()
    files = {"file": ("contrato.pdf", b"%PDF-1.4 version uno", "application/pdf")}
    r = clean.c.post("/api/v1/documents", data={"folder_id": f["id"], "tags": "banco, crédito"}, files=files, headers=clean.h())
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["current_version"] == 1 and doc["tags"] == ["banco", "crédito"] and doc["name"] == "contrato"
    bad = clean.c.post("/api/v1/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=clean.h())
    assert bad.status_code == 422
    r = clean.c.post(f"/api/v1/documents/{doc['id']}/versions", data={"note": "Ajuste cláusula 3"},
                     files={"file": ("contrato_v2.pdf", b"%PDF-1.4 version dos", "application/pdf")}, headers=clean.h())
    assert r.json()["current_version"] == 2 and len(r.json()["versions"]) == 2
    assert clean.get(f"/documents/{doc['id']}/download?version=1").content == b"%PDF-1.4 version uno"
    signer, info = _second_user(client, clean, "firmante@prueba.local", "contador")
    r = clean.post(f"/documents/{doc['id']}/request-signatures", {"user_ids": [info["id"]]})
    assert r.status_code == 200 and r.json()["state"] == "to_sign"
    assert clean.post(f"/documents/{doc['id']}/sign", {"approve": True}).status_code == 403  # no es firmante
    assert len(signer.get("/documents?mine_to_sign=true").json()) == 1
    r = signer.post(f"/documents/{doc['id']}/sign", {"approve": True, "comment": "Conforme"})
    d = r.json()
    assert d["state"] == "signed" and d["signatures"][0]["sha256"] == d["sha256"]
    assert clean.delete(f"/documents/{doc['id']}").status_code == 422  # con firmas no se elimina
    assert clean.c.post(f"/api/v1/documents/{doc['id']}/versions", files={"file": ("v3.pdf", b"%PDF v3", "application/pdf")},
                        headers=clean.h()).status_code == 422
    assert clean.delete(f"/documents/folders/{f['id']}").status_code == 422


def test_dgi_monthly_and_fiscal_numbering(clean):
    a = clean.accs
    bank = _bank(clean)
    assert clean.put("/dgi/settings", {"renglones": {"RET-IR-2": "30"}, "auth_number": "ASFC 01/0001/2026", "series": "A",
                                       "range_from": 1, "range_to": 2}).status_code == 200
    cust = _partner(clean, name="Cliente DGI", ruc="J0310000099999", is_customer=True)
    nums = []
    for _ in range(2):
        r = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-07-03", "post": True,
                                     "lines": [{"account_id": a["41101000"], "quantity": 1, "unit_price": 1000, "tax_codes": ["IVA-15"]}]})
        assert r.status_code == 200, r.text
        nums.append(r.json()["fiscal_number"])
    assert nums == ["A-000001", "A-000002"]
    r = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": "2026-07-03", "post": True,
                                 "lines": [{"account_id": a["41101000"], "quantity": 1, "unit_price": 1000, "tax_codes": ["IVA-15"]}]})
    assert r.status_code == 422 and "agotó" in r.json()["detail"]
    sup = _partner(clean, name="Proveedor, S.A.", ruc="J0310000088888", is_supplier=True)
    bill = clean.post("/invoices", {"move_type": "in_invoice", "partner_id": sup["id"], "date": "2026-07-05", "post": True,
                                    "supplier_reference": "F-778", "withholding_codes": ["RET-IR-2"],
                                    "lines": [{"account_id": a["62226000"], "quantity": 1, "unit_price": 10000, "tax_codes": ["IVA-15-C"]}]}).json()
    clean.post("/payments", {"payment_type": "outbound", "partner_id": sup["id"], "bank_account_id": bank["id"], "date": "2026-07-20",
                             "allocations": [{"invoice_id": bill["id"], "amount": 11500}]})
    d = clean.get("/dgi/monthly?year=2026&month=7").json()
    assert D(str(d["vat_debit"])) == 300 and D(str(d["vat_credit"])) == 1500 and D(str(d["vat_balance"])) == -1200
    w = d["withholdings"][0]
    assert w["ruc"] == "J0310000088888" and w["name"] == "PROVEEDOR S A" and D(str(w["withheld"])) == 200 and w["renglon"] == "30"
    r = clean.get("/dgi/monthly/export?year=2026&month=7")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    vet = wb["VET Retenciones"]
    row = [c.value for c in vet[1]]
    assert row[0] == "J0310000088888" and row[6] == 200 and row[8] == "30" and vet.max_row == 1


def test_backup_restore_as_new_company(clean):
    tb = clean.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    r = clean.c.get("/api/v1/backup", headers=clean.h())
    assert r.status_code == 200
    r = clean.c.post("/api/v1/backup/restore", files={"file": ("r.json", r.content, "application/json")}, data={"name": "Copia restaurada"},
                     headers=clean.h())
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["company_name"] == "Copia restaurada" and info["total_rows"] > 200
    copy = Api(clean.c, clean.token, info["company_id"])
    tb2 = copy.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    assert tb2["totals"] == tb["totals"]
    docs = copy.get("/documents").json()
    assert docs and copy.get(f"/documents/{docs[0]['id']}/download?version=1").content == b"%PDF-1.4 version uno"
    assert len(copy.get("/vaults").json()["items"]) == len(clean.get("/vaults").json()["items"])
    bad = clean.c.post("/api/v1/backup/restore", files={"file": ("r.json", b"no json", "application/json")}, headers=clean.h())
    assert bad.status_code == 422


def test_demo_has_new_modules(admin):
    assert len(admin.get("/finance/instruments").json()["items"]) >= 3
    assert any(v["last_count_date"] for v in admin.get("/vaults").json()["items"])
    assert len(admin.get("/documents").json()) >= 5
