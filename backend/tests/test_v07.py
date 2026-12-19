"""v0.7: facturación con productos de Inventarios, notas de crédito/débito, devoluciones, Tesorería integrada,
POS con pagos combinados/crédito/autorizaciones, expediente de contactos, apps integradas y orden personal del portal."""
from datetime import date
from decimal import Decimal as D

import pytest

from conftest import API, Api, login

TODAY = date.today().isoformat()


@pytest.fixture(scope="module")
def co(client, admin):
    r = client.post(API + "/companies", data={"name": "Empresa v0.7"}, headers={"Authorization": f"Bearer {admin.token}"})
    assert r.status_code == 200, r.text
    api = Api(client, admin.token, r.json()["company"]["id"])
    api.accs = {a["code"]: a["id"] for a in api.get("/accounts").json()}
    api.post("/exchange-rates", {"currency_code": "USD", "date": "2026-01-01", "rate": "36.6243"})
    api.cust = api.post("/partners", {"name": "Cliente Uno S.A.", "trade_name": "Cliente Uno", "is_customer": True, "ruc": "J0310000000001",
                                      "payment_terms_days": 30}).json()
    api.sup = api.post("/partners", {"name": "Proveedor Uno S.A.", "is_supplier": True, "ruc": "J0310000000002"}).json()
    api.wh = api.get("/warehouses").json()[0]["id"]
    p = api.post("/products", {"code": "P-1", "name": "Producto uno", "barcode": "7501234567893", "category": "Abarrotes", "uom": "Caja",
                               "sale_price": 200, "purchase_price": 100, "sale_tax_codes": ["IVA-15"], "purchase_tax_codes": ["IVA-15-C"]})
    assert p.status_code == 200, p.text
    api.prod = p.json()
    api.svc = api.post("/products", {"code": "S-1", "name": "Servicio de instalación", "kind": "service", "sale_price": 500,
                                     "sale_tax_codes": ["IVA-15"]}).json()
    r = api.post("/stock/initial", {"warehouse_id": api.wh, "date": TODAY, "items": [{"product_id": api.prod["id"], "quantity": 20, "unit_cost": 100}]})
    assert r.status_code == 200, r.text
    cash = next(x for x in api.get("/accounts").json() if x["code"].startswith("111") and not x["is_group"] and not x["currency_code"])
    api.cash = api.post("/bank/accounts", {"name": "Caja general", "kind": "cash", "currency_code": "NIO", "account_id": cash["id"]}).json()
    api.bank = api.post("/bank/accounts", {"name": "BAC C$", "currency_code": "NIO", "account_id": api.accs["11104004"]}).json()
    return api


def _qty(api, pid):
    return D(str(api.get(f"/products/{pid}").json()["qty_on_hand"]))


def _tb(api, code):
    tb = api.get(f"/reports/trial-balance?date_from={date.today().year}-01-01&date_to={TODAY}").json()
    for r in tb["rows"] if isinstance(tb, dict) else tb:
        if r.get("code") == code:
            return D(str(r.get("closing_debit", 0))) - D(str(r.get("closing_credit", 0))) if "closing_debit" in r else D(str(r.get("balance", 0)))
    return D(0)


def test_product_search_for_invoice_lines(co):
    rows = co.get("/invoices/products?q=7501234567893").json()
    assert rows and rows[0]["code"] == "P-1" and rows[0]["uom"] == "Caja" and rows[0]["category"] == "Abarrotes"
    assert D(str(rows[0]["stock"][0]["quantity"])) == 20
    assert co.get("/invoices/products?q=instal").json()[0]["kind"] == "service"


def test_invoice_with_product_moves_stock_once(co):
    before = _qty(co, co.prod["id"])
    r = co.post("/invoices", {"move_type": "out_invoice", "partner_id": co.cust["id"], "date": TODAY, "warehouse_id": co.wh,
                              "lines": [{"product_id": co.prod["id"], "quantity": 3},
                                        {"product_id": co.svc["id"], "quantity": 1},
                                        {"description": "Flete", "account_id": co.accs["41102000"] if "41102000" in co.accs else None,
                                         "quantity": 1, "unit_price": 100, "tax_codes": []}]})
    assert r.status_code == 200, r.text
    inv = r.json()
    l0 = inv["lines"][0]
    # precio, impuesto, unidad y cuenta de ingresos completados desde Inventarios
    assert D(str(l0["unit_price"])) == 200 and l0["tax_codes"] == ["IVA-15"] and l0["uom"] == "Caja" and l0["product_id"] == co.prod["id"]
    assert l0["account_code"].startswith("411")
    assert inv["stock_check"][0]["ok"] and _qty(co, co.prod["id"]) == before  # el borrador no mueve inventario
    r = co.post(f"/invoices/{inv['id']}/post")
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["picking"] and _qty(co, co.prod["id"]) == before - 3  # sale una sola vez (el servicio no mueve existencias)
    assert co.post(f"/invoices/{inv['id']}/post").status_code == 422  # no se puede validar dos veces
    assert _qty(co, co.prod["id"]) == before - 3
    k = co.get(f"/kardex/{co.prod['id']}").json()
    assert any(m.get("reference") == inv["number"] for m in k["rows"])
    assert _tb(co, "51101000") == 300  # costo de ventas 3 x 100
    co.sale_inv = inv


def test_invoice_rejects_insufficient_stock(co):
    r = co.post("/invoices", {"move_type": "out_invoice", "partner_id": co.cust["id"], "date": TODAY, "post": True,
                              "lines": [{"product_id": co.prod["id"], "quantity": 999}]})
    assert r.status_code == 422 and "insuficientes" in r.json()["detail"]


def test_collection_from_treasury_and_partial_sale_return(co):
    inv = co.sale_inv
    r = co.post("/payments", {"payment_type": "inbound", "partner_id": co.cust["id"], "bank_account_id": co.bank["id"], "date": TODAY,
                              "allocations": [{"invoice_id": inv["id"], "amount": 300}], "method": "transfer"})
    assert r.status_code == 200, r.text
    before = _qty(co, co.prod["id"])
    rl = co.get(f"/invoices/{inv['id']}/returnable").json()["lines"]
    line = next(l for l in rl if l["product_id"] == co.prod["id"])
    assert D(str(line["returnable"])) == 3
    r = co.post("/returns", {"kind": "sale", "invoice_id": inv["id"], "reason": "return", "date": TODAY,
                             "lines": [{"invoice_line_id": line["invoice_line_id"], "quantity": 1, "condition": "good"},
                                       ]})
    assert r.status_code == 200, r.text
    ret = r.json()
    assert ret["credit_note_number"].startswith("NC/") and _qty(co, co.prod["id"]) == before + 1
    note = co.get(f"/invoices/{ret['credit_note_id']}").json()
    assert note["move_type"] == "out_refund" and D(str(note["amount_total"])) == 230 and note["refund_of"]["id"] == inv["id"]
    orig = co.get(f"/invoices/{inv['id']}").json()
    # total 3x200 + 500 + 100 (flete sin IVA) = 1200 + IVA (600+500)*15% = 1365; cobrado 300; nota 230 -> saldo 835
    assert D(str(orig["amount_total"])) == 1365 and D(str(orig["amount_residual"])) == 835
    assert _tb(co, "51101000") == 200  # el costo de lo devuelto vuelve al inventario
    # no se puede devolver más de lo facturado
    r = co.post("/returns", {"kind": "sale", "invoice_id": inv["id"], "lines": [{"invoice_line_id": line["invoice_line_id"], "quantity": 3}]})
    assert r.status_code == 422
    # devolución dañada: va a la bodega de averías
    r = co.post("/returns", {"kind": "sale", "invoice_id": inv["id"], "reason": "damaged",
                             "lines": [{"invoice_line_id": line["invoice_line_id"], "quantity": 1, "condition": "damaged"}]})
    assert r.status_code == 200, r.text
    assert any(w["code"] == "AVER" for w in co.get("/warehouses").json())
    assert len(co.get(f"/returns?kind=sale&invoice_id={inv['id']}").json()) == 2


def test_debit_note_and_credit_note_application(co):
    inv = co.sale_inv
    r = co.post("/invoices", {"move_type": "out_debit", "partner_id": co.cust["id"], "date": TODAY, "refund_of_id": inv["id"],
                              "reason": "price_difference", "post": True,
                              "lines": [{"description": "Diferencia de precio", "account_id": inv["lines"][0]["account_id"], "quantity": 1,
                                         "unit_price": 100, "tax_codes": ["IVA-15"]}]})
    assert r.status_code == 200, r.text
    nd = r.json()
    assert nd["number"].startswith("ND/") and nd["state"] == "posted" and D(str(nd["amount_residual"])) == 115
    # nota sin motivo: rechazada
    r = co.post("/invoices", {"move_type": "out_refund", "partner_id": co.cust["id"], "date": TODAY,
                              "lines": [{"description": "x", "account_id": inv["lines"][0]["account_id"], "quantity": 1, "unit_price": 1}]})
    assert r.status_code == 422
    # nota de crédito por descuento sin factura vinculada -> saldo a favor, que luego se aplica a la nota de débito
    r = co.post("/invoices", {"move_type": "out_refund", "partner_id": co.cust["id"], "date": TODAY, "reason": "discount", "post": True,
                              "lines": [{"description": "Descuento comercial", "account_id": inv["lines"][0]["account_id"], "quantity": 1,
                                         "unit_price": 50, "tax_codes": []}]})
    nc = r.json()
    r = co.post("/invoices/reconcile", {"credit_id": nc["id"], "debit_id": nd["id"], "amount": 50})
    assert r.status_code == 200, r.text
    assert D(str(co.get(f"/invoices/{nd['id']}").json()["amount_residual"])) == 65
    aging = co.get(f"/reports/aging?kind=receivable&as_of={TODAY}").json()
    assert aging["totals"]["total"] > 0
    # al anular la nota de crédito se deshace su aplicación
    r = co.post(f"/invoices/{nc['id']}/cancel", {"reason": "prueba"})
    assert r.status_code == 200, r.text
    assert D(str(co.get(f"/invoices/{nd['id']}").json()["amount_residual"])) == 115


def test_purchase_invoice_with_product_and_purchase_return(co):
    before = _qty(co, co.prod["id"])
    r = co.post("/invoices", {"move_type": "in_invoice", "partner_id": co.sup["id"], "date": TODAY, "supplier_reference": "FP-10",
                              "warehouse_id": co.wh, "post": True, "lines": [{"product_id": co.prod["id"], "quantity": 10, "unit_price": 120}]})
    assert r.status_code == 200, r.text
    bill = r.json()
    assert _qty(co, co.prod["id"]) == before + 10 and bill["lines"][0]["account_code"] == "21406000"
    grni = _tb(co, "21406000")
    line = co.get(f"/invoices/{bill['id']}/returnable").json()["lines"][0]
    r = co.post("/returns", {"kind": "purchase", "invoice_id": bill["id"], "reason": "damaged",
                             "lines": [{"invoice_line_id": line["invoice_line_id"], "quantity": 2}]})
    assert r.status_code == 200, r.text
    ret = r.json()
    assert _qty(co, co.prod["id"]) == before + 8
    note = co.get(f"/invoices/{ret['credit_note_id']}").json()
    assert note["move_type"] == "in_refund" and note["number"].startswith("NCP/")
    assert D(str(co.get(f"/invoices/{bill['id']}").json()["amount_residual"])) == D("1380") - D("276")
    assert _tb(co, "21406000") == grni  # la cuenta puente queda igual: entrada y salida se compensan
    # nota de débito de proveedor
    r = co.post("/invoices", {"move_type": "in_debit", "partner_id": co.sup["id"], "date": TODAY, "refund_of_id": bill["id"],
                              "reason": "extra_charge", "post": True,
                              "lines": [{"description": "Flete adicional", "account_id": bill["lines"][0]["account_id"], "quantity": 1, "unit_price": 40}]})
    assert r.status_code == 200, r.text
    assert r.json()["number"].startswith("NDP/")
    # pago desde Tesorería a la factura del proveedor
    r = co.post("/payments", {"payment_type": "outbound", "partner_id": co.sup["id"], "bank_account_id": co.bank["id"], "date": TODAY,
                              "allocations": [{"invoice_id": bill["id"], "amount": 100}], "apply_withholdings": False})
    assert r.status_code == 200, r.text


def test_treasury_transfer_income_expense_and_dashboard(co):
    r = co.post("/treasury/moves", {"kind": "income", "date": TODAY, "to_account_id": co.cash["id"], "amount": 5000,
                                    "counterpart_account_id": co.accs["71106000"], "description": "Aporte"})
    assert r.status_code == 200, r.text
    r = co.post("/treasury/moves", {"kind": "deposit", "date": TODAY, "from_account_id": co.cash["id"], "to_account_id": co.bank["id"],
                                    "amount": 3000})
    assert r.status_code == 200, r.text
    dep = r.json()
    assert dep["number"].startswith("DEP/")
    r = co.post("/treasury/moves", {"kind": "expense", "date": TODAY, "from_account_id": co.cash["id"], "amount": 999999,
                                    "counterpart_account_id": co.accs["62229000"] if "62229000" in co.accs else co.accs["64109000"]})
    assert r.status_code == 422 and "insuficiente" in r.json()["detail"]
    dash = co.get("/treasury/dashboard").json()
    cash = next(a for a in dash["accounts"] if a["id"] == co.cash["id"])
    assert D(str(cash["balance"])) == 2000 and D(str(dash["receivable_nio"])) > 0
    rep = co.get(f"/treasury/report?date_from={TODAY}&date_to={TODAY}").json()
    assert D(str(rep["totals"]["inflow_nio"])) >= 8000
    rec = co.get("/treasury/receipts").json()
    assert any(x["number"] == dep["number"] for x in rec)
    assert co.get(f"/treasury/receipts/treasury/{dep['id']}").json()["kind"] == "transfer"
    r = co.post(f"/treasury/moves/{dep['id']}/cancel", {})
    assert r.status_code == 200 and r.json()["state"] == "cancelled"


def test_pos_mixed_payment_credit_authorization_and_return(client, co):
    s = co.post("/pos/sessions", {"cash_account_id": co.cash["id"], "card_account_id": co.bank["id"], "opening_cash": 100}).json()
    before = _qty(co, co.prod["id"])
    # pago combinado: total 230; 100 tarjeta + 200 efectivo -> vuelto 70
    r = co.post(f"/pos/sessions/{s['id']}/orders", {"lines": [{"product_id": co.prod["id"], "quantity": 1}],
                                                    "payments": [{"method": "card", "amount": 100}, {"method": "cash", "amount": 200}]})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["payment_method"] == "mixed" and D(str(t["change"])) == 70 and t["invoice_number"] and t["state"] == "paid"
    assert _qty(co, co.prod["id"]) == before - 1  # una sola salida: la factura del ticket no vuelve a mover inventario
    inv = co.get(f"/invoices/{t['invoice_id']}").json()
    assert inv["source_label"] == "Ticket de punto de venta" and inv["picking"] is None and D(str(inv["amount_residual"])) == 0
    # a crédito con cliente registrado
    r = co.post(f"/pos/sessions/{s['id']}/orders", {"partner_id": co.cust["id"], "credit": True,
                                                    "lines": [{"product_id": co.prod["id"], "quantity": 1}]})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "credit" and D(str(r.json()["invoice_residual"])) == 230
    # descuento sobre el límite: requiere autorización (el cajero de la demo no tiene permiso)
    caj = login(client, "cajero@demo.systra.local", "Demo1234*")
    assert caj  # existe en la demo; en esta empresa se valida con el superadministrador
    r = co.post(f"/pos/sessions/{s['id']}/orders", {"lines": [{"product_id": co.prod["id"], "quantity": 1, "discount_pct": 50}]})
    assert r.status_code == 200, r.text  # el superadministrador tiene el permiso
    # devolución desde el POS con reembolso en efectivo
    r = co.post(f"/pos/orders/{t['id']}/return", {"lines": [{"product_id": co.prod["id"], "quantity": 1}], "refund_method": "cash"})
    assert r.status_code == 200, r.text
    assert r.json()["order"]["state"] == "refunded" and _qty(co, co.prod["id"]) == before - 2
    hist = co.get("/pos/orders").json()
    assert len(hist) >= 3
    ss = co.get(f"/pos/sessions/{s['id']}").json()
    # fondo 100 + efectivo del ticket mixto 130 + ticket con descuento 115 − reembolso en efectivo 230
    assert D(str(ss["expected_cash"])) == D("115")


def test_contact_dossier_and_cards_fields(co):
    d = co.get(f"/partners/{co.cust['id']}/dossier").json()
    assert d["partner"]["trade_name"] == "Cliente Uno"
    assert {"invoices", "notes", "payments", "statement"} <= set(d["sections"])
    assert d["invoices"] and d["notes"] and d["payments"] and d["returns"]
    assert d["summary"]["receivable_nio"] > 0
    emp = co.post("/partners", {"name": "Empleado Uno", "is_employee": True}).json()
    assert any(p["id"] == emp["id"] for p in co.get("/partners?role=employee").json())
    r = co.put(f"/partners/{co.cust['id']}", {**{k: v for k, v in co.cust.items() if k in (
        "name", "ruc", "is_customer", "trade_name")}, "image": "data:image/png;base64,iVBORw0KGgo="})
    assert r.status_code == 200 and r.json()["image"].startswith("data:image/png")


def test_merged_apps_and_portal_layout(client, admin):
    apps = {a["code"]: a for a in admin.get("/apps").json()["apps"]}
    assert apps["tesoreria"]["hosted_by"] == "contabilidad"
    assert apps["facturacion"]["hosted_by"] == "ventas" and apps["pos"]["hosted_by"] == "ventas"
    assert apps["control_compras"]["hosted_by"] == "compras" and apps["vacaciones"]["hosted_by"] == "empleados"
    assert apps["tableros"]["name"] == "Tablero"
    assert admin.get("/portal/layout").json()["order"] == []
    r = admin.put("/portal/layout", {"order": ["crm", "ventas", "noexiste", "crm", "contabilidad"]})
    assert r.json()["order"] == ["crm", "ventas", "contabilidad"]
    # se conserva al cerrar e iniciar sesión de nuevo
    data = login(client, "admin@systra.local", "Admin123*")
    again = Api(client, data["access_token"], admin.company_id)
    assert again.get("/portal/layout").json()["order"][0] == "crm"
    # el orden es personal: otro usuario no lo ve
    cont = login(client, "contador@demo.systra.local", "Demo1234*")
    assert Api(client, cont["access_token"], admin.company_id).get("/portal/layout").json()["order"] == []
    assert again.delete("/portal/layout").json()["order"] == []
    # mover iconos no cambia permisos: Facturación sigue activa y su API responde
    assert admin.get("/invoices?kind=sale&limit=1").status_code == 200


def test_company_isolation_for_new_endpoints(client, admin, co):
    cont = login(client, "contador@demo.systra.local", "Demo1234*")
    other = Api(client, cont["access_token"], co.company_id)  # el contador demo no pertenece a "Empresa v0.7"
    assert other.get("/treasury/dashboard").status_code == 403
    demo_inv = Api(client, cont["access_token"], admin.company_id)
    assert demo_inv.get(f"/invoices/{co.sale_inv['id']}").status_code == 404
    assert demo_inv.get(f"/partners/{co.cust['id']}/dossier").status_code == 404


def test_financial_indicators_period_and_petty_cash(co):
    """Indicadores Financieros con período elegido (los días de cobro se calculan sobre el período) y caja chica."""
    year = date.today().year
    full = co.get("/finance/analysis", params={"as_of": TODAY}).json()
    ytd = co.get("/finance/analysis", params={"as_of": TODAY, "date_from": f"{year}-01-01"}).json()
    assert ytd["period_from"] == f"{year}-01-01"
    assert full["period_from"] != ytd["period_from"] or date.today().month == 12
    titles = [g["title"] for g in ytd["groups"]]
    assert "Rentabilidad del período" in titles
    cash = next(x for x in co.get("/accounts").json() if x["code"].startswith("111") and not x["is_group"] and not x["currency_code"])
    r = co.post("/bank/accounts", {"name": "Caja chica", "kind": "cash", "cash_type": "petty", "currency_code": "NIO", "account_id": cash["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["cash_type"] == "petty"
    dash = co.get("/treasury/dashboard").json()
    assert any(a["cash_type"] == "petty" for a in dash["accounts"])
