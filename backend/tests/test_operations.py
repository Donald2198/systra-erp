"""Operaciones: inventario perpetuo integrado a contabilidad, compras con aprobación, ventas, POS, CRM, lotes,
código de barras, logística y producción."""
from datetime import date, timedelta
from decimal import Decimal as D

from conftest import Api, login
from test_core import _partner

TODAY = date.today().isoformat()


def _gl(api, code):
    tb = api.get(f"/reports/trial-balance?date_from={date.today().year}-01-01&date_to={TODAY}").json()
    rows = tb["rows"] if isinstance(tb, dict) else tb
    for r in rows:
        if r.get("code") == code:
            return D(str(r.get("closing_debit", 0))) - D(str(r.get("closing_credit", 0))) if "closing_debit" in r else D(str(r.get("balance", 0)))
    return D(0)


def _valuation(api):
    v = api.get("/stock/valuation").json()
    return D(str(v["total_value"])), D(str(v["gl_balance"]))


def _product(api, **kw):
    data = {"name": "Producto prueba", "sale_price": 100, "purchase_price": 60, "sale_tax_codes": ["IVA-15"],
            "purchase_tax_codes": ["IVA-15-C"], **kw}
    r = api.post("/products", data)
    assert r.status_code == 200, r.text
    return r.json()


def test_demo_operations_loaded_and_reconciled(admin):
    prods = admin.get("/products").json()
    assert len(prods) >= 10 and all("(DEMO)" in p["name"] for p in prods if p["code"] != "CONTADO")
    total, gl = _valuation(admin)
    assert total > 0 and abs(total - gl) < D("1.00"), (total, gl)  # el kardex cuadra con la cuenta de inventario
    assert admin.get("/purchase-control/pending").json()  # hay una orden esperando aprobación
    assert admin.get("/crm/pipeline").json()["open_amount"] > 0
    assert admin.get("/lots-alerts?days=30").json()  # un lote vence pronto
    assert any(s["state"] == "open" for s in admin.get("/pos/sessions").json())
    assert admin.get("/routes").json()
    assert admin.get("/production-orders?state=done").json()


def test_purchase_sale_cycle_with_perpetual_inventory(clean):
    a = clean.accs
    sup = _partner(clean, name="Proveedor Inventario", is_supplier=True)
    cust = _partner(clean, name="Cliente Inventario", is_customer=True)
    p = _product(clean, code="INV-1", name="Caja de prueba")
    # Orden de compra: 10 a 60 y luego 10 a 80 -> costo promedio 70
    for price in (60, 80):
        r = clean.post("/purchase-orders", {"partner_id": sup["id"], "date": TODAY, "confirm": True,
                                            "lines": [{"product_id": p["id"], "quantity": 10, "unit_price": price}]})
        assert r.status_code == 200, r.text
        po = r.json()
        assert po["state"] == "approved"  # dentro del límite de aprobación
        r = clean.post(f"/purchase-orders/{po['id']}/receive", {})
        assert r.status_code == 200, r.text
    prod = clean.get(f"/products/{p['id']}").json()
    assert D(str(prod["qty_on_hand"])) == 20 and D(str(prod["avg_cost"])) == 70 and D(str(prod["stock_value"])) == 1400
    assert _gl(clean, "21406000") == -1400  # mercadería recibida pendiente de facturar
    r = clean.post(f"/purchase-orders/{po['id']}/bill", {"supplier_reference": "F-1"})
    assert r.status_code == 200, r.text
    assert r.json()["order"]["bill_status"] == "billed" and r.json()["order"]["state"] == "done"
    assert _gl(clean, "21406000") == -600
    # Venta de 15: costo 15 x 70 = 1050
    r = clean.post("/sale-orders", {"partner_id": cust["id"], "date": TODAY, "commission_pct": 5,
                                    "lines": [{"product_id": p["id"], "quantity": 15}]})
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["number"].startswith("COT/") and D(str(so["amount_total"])) == D("1725.00")
    assert clean.post(f"/sale-orders/{so['id']}/invoice", {}).status_code == 422  # no hay nada despachado
    so = clean.post(f"/sale-orders/{so['id']}/confirm", {}).json()
    assert so["number"].startswith("PV/") and so["state"] == "confirmed"
    r = clean.post(f"/sale-orders/{so['id']}/deliver", {"quantities": {str(so["lines"][0]["id"]): 20}})
    assert r.status_code == 422  # más de lo pedido
    r = clean.post(f"/sale-orders/{so['id']}/deliver", {})
    assert r.status_code == 200, r.text
    assert _gl(clean, "51101000") == 1050
    r = clean.post(f"/sale-orders/{so['id']}/invoice", {})
    assert r.status_code == 200, r.text
    so = clean.get(f"/sale-orders/{so['id']}").json()
    assert so["state"] == "done" and so["invoices"][0]["state"] == "posted"
    k = clean.get(f"/kardex/{p['id']}").json()
    assert D(str(k["closing_qty"])) == 5 and D(str(k["closing_value"])) == 350
    total, gl = _valuation(clean)
    assert total == gl == 350
    com = clean.get(f"/sales/commissions?date_from={TODAY}&date_to={TODAY}").json()
    assert D(str(com[0]["commission"])) == D("75.00")
    # no se puede vender más de lo que hay
    so2 = clean.post("/sale-orders", {"partner_id": cust["id"], "date": TODAY, "confirm": True,
                                      "lines": [{"product_id": p["id"], "quantity": 6}]}).json()
    r = clean.post(f"/sale-orders/{so2['id']}/deliver", {})
    assert r.status_code == 422 and "insuficientes" in r.json()["detail"]


def test_purchase_approval_and_segregation(client, clean):
    sup = _partner(clean, name="Proveedor Grande", is_supplier=True)
    p = _product(clean, code="INV-2", name="Equipo caro")
    r = clean.post("/purchase-orders", {"partner_id": sup["id"], "date": TODAY, "confirm": True,
                                        "lines": [{"product_id": p["id"], "quantity": 2, "unit_price": 40000}]})
    po = r.json()
    assert po["state"] == "to_approve"
    assert clean.post(f"/purchase-orders/{po['id']}/receive", {}).status_code == 422
    r = clean.post(f"/purchase-control/{po['id']}/decide", {"approve": True, "note": "OK"})
    assert r.status_code == 200 and r.json()["state"] == "approved"  # superadministrador puede aprobar
    # límite por comprador
    r = clean.put("/purchase-control/settings", {"approval_limit": 1000000})
    assert r.status_code == 200 and r.json()["approval_limit"] == 1000000
    r = clean.post("/purchase-orders", {"partner_id": sup["id"], "date": TODAY, "confirm": True,
                                        "lines": [{"product_id": p["id"], "quantity": 2, "unit_price": 40000}]})
    assert r.json()["state"] == "approved"
    clean.put("/purchase-control/settings", {"approval_limit": 50000})
    # comparación de cotizaciones
    for price in (100, 90, 95):
        clean.post("/purchase-orders", {"partner_id": sup["id"], "date": TODAY, "tender_ref": "T-1",
                                        "lines": [{"product_id": p["id"], "quantity": 1, "unit_price": price}]})
    cmp = clean.get("/purchase-control/compare/T-1").json()
    assert len(cmp["orders"]) == 3 and sum(o["best"] for o in cmp["orders"]) == 1
    assert D(str(next(o for o in cmp["orders"] if o["best"])["total_nio"])) == 90


def test_lots_fefo_adjust_transfer_and_barcode(clean):
    p = _product(clean, code="LOT-1", name="Medicamento", tracking="lot", use_expiry=True)
    whs = clean.get("/warehouses").json()
    wh = whs[0]["id"]
    r = clean.post("/stock/initial", {"warehouse_id": wh, "date": TODAY, "items": [{"product_id": p["id"], "quantity": 5, "unit_cost": 10}]})
    assert r.status_code == 422  # requiere lote
    soon, later = (date.today() + timedelta(days=10)).isoformat(), (date.today() + timedelta(days=200)).isoformat()
    r = clean.post("/stock/initial", {"warehouse_id": wh, "date": TODAY, "counterpart_account_id": clean.accs["31101000"] if "31101000" in clean.accs else None,
                                      "items": [{"product_id": p["id"], "quantity": 5, "unit_cost": 10, "lot_name": "B", "expiry_date": later},
                                                {"product_id": p["id"], "quantity": 5, "unit_cost": 10, "lot_name": "A", "expiry_date": soon}]})
    assert r.status_code == 200, r.text
    # traslado FEFO: sale primero el lote A
    w2 = clean.post("/warehouses", {"code": "SUC", "name": "Sucursal"}).json()
    r = clean.post("/stock/transfer", {"from_warehouse_id": wh, "to_warehouse_id": w2["id"], "date": TODAY,
                                       "items": [{"product_id": p["id"], "quantity": 6}]})
    assert r.status_code == 200, r.text
    stock = {(s["warehouse_id"], s["lot"]): D(str(s["quantity"])) for s in clean.get(f"/products/{p['id']}").json()["stock"]}
    assert stock[(w2["id"], "A")] == 5 and stock[(w2["id"], "B")] == 1 and stock[(wh, "B")] == 4
    alerts = clean.get("/lots-alerts?days=30").json()
    assert any(x["lot"] == "A" for x in alerts)
    # ajuste por conteo: faltan 2 del lote B en bodega principal -> pérdida 20
    r = clean.post("/stock/adjust", {"warehouse_id": wh, "date": TODAY, "reason": "Conteo",
                                     "items": [{"product_id": p["id"], "counted_qty": 2, "lot_name": "B"}]})
    assert r.status_code == 200, r.text
    assert D(r.json()["value"]) == -20
    # código de barras
    r = clean.post(f"/products/{p['id']}/barcode")
    code = r.json()["barcode"]
    assert len(code) == 13
    lk = clean.get(f"/barcode/lookup?code={code}").json()
    assert lk["valid_ean13"] and lk["product"]["id"] == p["id"]
    assert clean.get("/barcode/lookup?code=A").json()["lot"]["name"] == "A"
    r = clean.post("/barcode/count", {"warehouse_id": wh, "date": TODAY, "counts": {"B": 3}})
    assert r.status_code == 200, r.text
    trace = clean.get(f"/lots/{lk['lot']['id'] if lk['lot'] else clean.get('/barcode/lookup?code=A').json()['lot']['id']}/trace").json()
    assert trace["moves"]


def test_pos_session_and_cash_count(clean):
    a = clean.accs
    p = _product(clean, code="POS-1", name="Refresco", sale_price=50)
    wh = clean.get("/warehouses").json()[0]["id"]
    clean.post("/stock/initial", {"warehouse_id": wh, "date": TODAY, "items": [{"product_id": p["id"], "quantity": 10, "unit_cost": 20}]})
    cash = next(x for x in clean.get("/accounts").json() if x["code"].startswith("111") and not x["is_group"] and not x["currency_code"])
    r = clean.post("/bank/accounts", {"name": "Caja POS", "kind": "cash", "currency_code": "NIO", "account_id": cash["id"]})
    assert r.status_code == 200, r.text
    box = r.json()
    s = clean.post("/pos/sessions", {"cash_account_id": box["id"], "opening_cash": 500}).json()
    assert clean.post("/pos/sessions", {"cash_account_id": box["id"]}).status_code == 422  # una sesión abierta por caja
    r = clean.post(f"/pos/sessions/{s['id']}/orders", {"amount_paid": 120, "lines": [{"product_id": p["id"], "quantity": 2}]})
    assert r.status_code == 200, r.text
    t = r.json()
    assert D(str(t["amount_total"])) == 115 and D(str(t["change"])) == 5
    r = clean.post(f"/pos/sessions/{s['id']}/orders", {"amount_paid": 50, "lines": [{"product_id": p["id"], "quantity": 2}]})
    assert r.status_code == 422  # efectivo insuficiente
    r = clean.post(f"/pos/sessions/{s['id']}/orders", {"amount_paid": 200, "lines": [{"product_id": p["id"], "quantity": 1}]})
    assert D(str(r.json()["change"])) == D("142.50")
    r = clean.post(f"/pos/sessions/{s['id']}/close", {"counted_cash": 600})
    assert r.status_code == 200, r.text
    ss = r.json()
    assert D(str(ss["expected_cash"])) == D("672.50") and D(str(ss["difference"])) == D("-72.50") and ss["difference_entry_id"]
    assert clean.get(f"/products/{p['id']}").json()["qty_on_hand"] == 7


def test_production_and_logistics(clean):
    raw = _product(clean, code="MP-1", name="Harina")
    fg = _product(clean, code="PT-1", name="Pan", sale_price=30)
    wh = clean.get("/warehouses").json()[0]["id"]
    clean.post("/stock/initial", {"warehouse_id": wh, "date": TODAY, "items": [{"product_id": raw["id"], "quantity": 10, "unit_cost": 50}]})
    r = clean.post("/boms", {"product_id": fg["id"], "quantity": 10, "labor_cost": 100, "components": [{"product_id": raw["id"], "quantity": 2}]})
    assert r.status_code == 200, r.text
    bom = r.json()
    r = clean.post("/production-orders", {"bom_id": bom["id"], "quantity": 100, "date": TODAY, "produce": True})
    assert r.status_code == 422  # requiere 20 de harina, hay 10
    r = clean.post("/production-orders", {"bom_id": bom["id"], "quantity": 40, "date": TODAY, "produce": True})
    assert r.status_code == 200, r.text
    mo = r.json()
    assert mo["state"] == "done" and D(str(mo["total_cost"])) == 800 and D(str(mo["unit_cost"])) == 20  # 8 x 50 + 4 x 100
    assert _gl(clean, "11307000") == 800 and _gl(clean, "51103000") == -400
    # despacho y ruta de entrega
    cust = _partner(clean, name="Cliente Ruta", is_customer=True)
    so = clean.post("/sale-orders", {"partner_id": cust["id"], "date": TODAY, "confirm": True,
                                     "lines": [{"product_id": fg["id"], "quantity": 10}]}).json()
    pk = clean.post(f"/sale-orders/{so['id']}/deliver", {}).json()["picking"]
    v = clean.post("/vehicles", {"plate": "M-1", "description": "Moto", "capacity_kg": 100}).json()
    r = clean.post("/routes", {"date": TODAY, "vehicle_id": v["id"], "picking_ids": [pk["id"]]})
    assert r.status_code == 200, r.text
    route = r.json()
    assert clean.post(f"/routes/{route['id']}/start").json()["state"] == "in_transit"
    assert clean.post(f"/deliveries/{pk['id']}/confirm", {"delivered": True}).status_code == 422  # falta quién recibe
    clean.post(f"/deliveries/{pk['id']}/confirm", {"delivered": True, "received_by": "Juan"})
    assert clean.get(f"/routes/{route['id']}").json()["state"] == "done"


def test_crm_to_quotation(clean):
    r = clean.post("/crm/leads", {"name": "Oportunidad X", "contact_name": "Prospecto Nuevo", "expected_revenue": 1000})
    assert r.status_code == 200, r.text
    lead = r.json()
    assert clean.post(f"/crm/leads/{lead['id']}/stage", {"stage": "lost"}).status_code == 422  # exige motivo
    r = clean.post(f"/crm/leads/{lead['id']}/quotation")
    assert r.status_code == 200, r.text
    so = clean.get(f"/sale-orders/{r.json()['sale_order_id']}").json()
    assert so["state"] == "draft" and so["partner_name"] == "Prospecto Nuevo"
    assert clean.get("/crm/leads").json()[0]["stage"] in ("proposal", "new", "qualified")


def test_cashier_permissions(client, admin):
    tok = login(client, "cajero@demo.systra.local", "Demo1234*")
    u = Api(client, tok["access_token"], admin.company_id)
    assert u.get("/products").status_code == 200
    assert u.get("/pos/sessions").status_code == 200
    assert u.post("/stock/adjust", {"warehouse_id": 1, "date": TODAY, "items": []}).status_code == 403
    assert u.get("/purchase-orders").status_code == 403
