"""Pruebas v0.4: IR (anticipos y liquidación anual) y restricción por sucursal."""
from decimal import Decimal as D

from conftest import Api, login
from test_core import _partner


def test_income_tax_advance_and_annual(clean):
    a = clean.accs
    cust = _partner(clean, name="Cliente IR", is_customer=True)
    for d, price in (("2025-03-10", 100000), ("2025-09-15", 50000)):
        r = clean.post("/invoices", {"move_type": "out_invoice", "partner_id": cust["id"], "date": d, "post": True,
                                     "lines": [{"account_id": a["41101000"], "quantity": 1, "unit_price": price, "tax_codes": ["IVA-15"]}]})
        assert r.status_code == 200, r.text
    adv = {m["month"]: m for m in clean.get("/income-tax/advances?year=2025").json()}
    assert D(str(adv[3]["base"])) == 100000 and D(str(adv[3]["amount"])) == 1000 and adv[3]["entry_id"] is None
    r = clean.post("/income-tax/advances", {"year": 2025, "month": 3})
    assert r.status_code == 200, r.text
    assert clean.post("/income-tax/advances", {"year": 2025, "month": 3}).status_code == 422  # no se duplica
    assert clean.post("/income-tax/advances", {"year": 2025, "month": 4}).status_code == 422  # mes sin ingresos
    clean.post("/income-tax/advances", {"year": 2025, "month": 9})
    ann = clean.get("/income-tax/annual?year=2025").json()
    profit = D(str(ann["profit_before_tax"]))
    assert profit == 150000  # sin costos registrados en 2025 en esta empresa
    assert D(str(ann["ir_by_rate"])) == 45000 and D(str(ann["advances"])) == 1500
    assert D(str(ann["ir"])) == 45000 and D(str(ann["payable"])) == 43500
    r = clean.post("/income-tax/annual", {"year": 2025})
    assert r.status_code == 200, r.text
    ist = clean.get("/reports/income-statement?date_from=2025-01-01&date_to=2025-12-31").json()
    assert D(str(ist["result_before_tax"])) == 150000 and D(str(ist["income_tax"])) == 45000 and D(str(ist["net_income"])) == 105000
    bs = clean.get("/reports/balance-sheet?as_of=2025-12-31").json()
    assert bs["balanced"]
    again = clean.get("/income-tax/annual?year=2025").json()
    assert again["entry_id"] and D(str(again["profit_before_tax"])) == 150000  # el gasto IR no se recalcula sobre sí mismo


def test_branch_restricted_user(client, admin):
    comp = admin.get("/company").json()
    leon = next(b for b in comp["branches"] if b["code"] == "LEO")
    roles = {r["code"]: r["id"] for r in admin.get("/roles").json()}
    r = admin.post("/users", {"email": "sucursal.leon@prueba.local", "full_name": "Usuario León", "password": "Leon12345*",
                              "role_id": roles["contador"], "branch_id": leon["id"]})
    assert r.status_code == 200, r.text
    tok = login(client, "sucursal.leon@prueba.local", "Leon12345*")
    u = Api(client, tok["access_token"], admin.company_id)
    ents = u.get("/entries?limit=1000").json()["items"]
    assert ents and all(e["branch_id"] == leon["id"] for e in ents)
    other = admin.get("/entries?limit=1000").json()["items"]
    foreign = next(e for e in other if e["branch_id"] != leon["id"])
    assert u.get(f"/entries/{foreign['id']}").status_code == 403
    accs = {x["code"]: x["id"] for x in u.get("/accounts").json()}
    jr = u.get("/journals").json()[0]
    r = u.post("/entries", {"date": "2026-12-01", "description": "Prueba sucursal", "journal_id": jr["id"], "branch_id": None,
                            "lines": [{"account_id": accs["11101001"] if "11101001" in accs else accs["11201000"], "debit": 10},
                                      {"account_id": accs["41101000"], "credit": 10}]})
    assert r.status_code == 200, r.text
    assert r.json()["branch_id"] == leon["id"]
    u.delete(f"/entries/{r.json()['id']}")
    tb_all = admin.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    tb_leon = u.get("/reports/trial-balance?date_from=2026-01-01&date_to=2026-12-31").json()
    assert tb_leon["totals"] != tb_all["totals"] and tb_leon["totals"]["balanced"]
