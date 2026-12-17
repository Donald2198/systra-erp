"""Pruebas v0.5: Empleados, Nómina (Nicaragua), Asistencias y Vacaciones/permisos."""
from datetime import date
from decimal import Decimal as D

import pytest

from conftest import API, Api, login
from app.services import payroll as svc


def n(v):
    return D(str(v))


@pytest.fixture(scope="module")
def hr(client, admin):
    r = client.post(API + "/companies", data={"name": "RRHH Prueba"}, headers={"Authorization": f"Bearer {admin.token}"})
    assert r.status_code == 200, r.text
    api = Api(client, admin.token, r.json()["company"]["id"])
    api.accs = {a["code"]: a["id"] for a in api.get("/accounts").json()}
    d = api.post("/hr/departments", {"code": "ADM", "name": "Administración", "expense_group": "611"})
    assert d.status_code == 200, d.text
    api.dept = d.json()["id"]
    b = api.post("/bank/accounts", {"name": "BAC C$", "account_id": api.accs["11104004"]})
    assert b.status_code == 200, b.text
    api.bank = b.json()["id"]
    return api


def _emp(api, name, salary, hire, **kw):
    r = api.post("/hr/employees", {"full_name": name, "monthly_salary": salary, "hire_date": hire, "department_id": api.dept, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_ir_table_and_helpers():
    b = svc.DEFAULTS["ir_brackets"]
    assert svc.annual_ir(D(100000), b) == 0
    assert svc.annual_ir(D(150000), b) == D("7500.00")
    assert svc.annual_ir(D(424080), b) == D("63520.00")  # 45,000 + 25% del exceso sobre 350,000
    assert svc.annual_ir(D(600000), b) == D("112500.00")
    assert svc.days360(date(2026, 2, 1), date(2026, 2, 28)) == 30
    assert svc.days360(date(2026, 1, 16), date(2026, 1, 31)) == 15
    assert svc.count_leave_days(date(2026, 3, 2), date(2026, 3, 8)) == 6  # sin domingo


def test_employee_creates_partner_and_monthly_payroll(hr):
    e = _emp(hr, "Juana Pérez", 20000, "2024-01-01", identification="001-010190-0001A")
    assert e["partner_id"] and e["code"].startswith("E")
    dup = hr.post("/hr/employees", {"full_name": "Otra", "monthly_salary": 1, "hire_date": "2024-01-01", "identification": "001-010190-0001A"})
    assert dup.status_code == 422
    r = hr.post("/payroll/runs", {"year": 2026, "month": 1})
    assert r.status_code == 200, r.text
    run = r.json()
    s = run["slips"][0]
    assert n(s["salary"]) == 20000 and n(s["inss_employee"]) == 1400
    assert n(s["ir"]) == D("1636.67")  # (20,000 - 7%) x 12 = 223,200 -> 15,000 + 20% x 23,200 = 19,640 / 12
    assert n(s["net"]) == D("16963.33")
    assert n(s["inss_employer"]) == 4300 and n(s["inatec"]) == 400  # 21.5% (< 50 trabajadores) y 2%
    assert n(s["prov_aguinaldo"]) == D("1666.67") and n(s["prov_vacation"]) == D("1666.67")
    assert hr.post("/payroll/runs", {"year": 2026, "month": 1}).status_code == 422  # no se duplica
    # entradas variables: horas extra al doble y comisiones
    r = hr.put(f"/payroll/slips/{s['id']}", {"overtime_hours": 10, "commissions": 1000, "bonuses": 0, "other_deductions": 500})
    s = r.json()["slips"][0]
    assert n(s["overtime_pay"]) == D("1666.67")  # 20,000/30/8 x 10 x 2
    assert n(s["gross"]) == D("22666.67") and n(s["other_deductions"]) == 500
    r = hr.post(f"/payroll/runs/{run['id']}/post")
    assert r.status_code == 200, r.text
    entry = hr.get(f"/entries/{r.json()['entry_id']}").json()
    assert entry["state"] == "posted" and n(entry["total_debit"]) == n(entry["total_credit"])
    by = {}
    for l in entry["lines"]:
        by.setdefault(l["account_id"], D(0))
        by[l["account_id"]] += n(l["debit"]) - n(l["credit"])
    a = hr.accs
    assert by[a["61101000"]] == 20000 and by[a["61105000"]] == D("1666.67") and by[a["61102000"]] == 1000
    assert by[a["21606000"]] == -n(s["net"]) and by[a["21502000"]] == -n(s["ir"]) and by[a["11203000"]] == -500
    assert hr.put(f"/payroll/slips/{s['id']}", {"overtime_hours": 1}).status_code == 422  # contabilizada: inmutable
    r = hr.post(f"/payroll/runs/{run['id']}/pay", {"bank_account_id": hr.bank, "date": "2026-01-31"})
    assert r.status_code == 200, r.text
    assert hr.get(f"/payroll/runs/{run['id']}").json()["state"] == "paid"
    x = hr.c.get(API + f"/payroll/runs/{run['id']}/export", headers=hr.h())
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_ir_accumulated_method_for_variable_income(hr):
    emp = next(e for e in hr.get("/hr/employees").json() if e["full_name"] == "Juana Pérez")
    run = hr.post("/payroll/runs", {"year": 2026, "month": 2}).json()
    s = next(x for x in run["slips"] if x["employee_id"] == emp["id"])
    # promedio de enero (con horas extra y comisión) y febrero proyectado al año, menos lo retenido en enero
    jan_base = (D("22666.67") - D("1586.67"))
    feb_base = D(20000) - D(1400)
    annual = (jan_base + feb_base) / 2 * 12
    due = svc.annual_ir(annual, svc.DEFAULTS["ir_brackets"]) / 12 * 2
    jan = hr.get("/payroll/runs").json()
    prior = next(x for x in hr.get(f"/payroll/runs/{jan[-1]['id']}").json()["slips"] if x["employee_id"] == emp["id"])
    assert n(s["ir"]) == (due - n(prior["ir"])).quantize(D("0.01"))
    assert hr.post(f"/payroll/runs/{run['id']}/cancel", {}).status_code == 200  # borrador: se anula sin asiento


def test_leaves_balance_and_unpaid_deduction(hr):
    e = _emp(hr, "Mario Gómez", 15000, "2025-12-01")
    # al 31/03/2026 lleva 4 meses: 10 días acumulados
    r = hr.post("/leaves", {"employee_id": e["id"], "leave_type": "vacation", "date_from": "2026-03-16", "date_to": "2026-03-28"})
    assert r.status_code == 200, r.text
    assert n(r.json()["days"]) == 12
    assert hr.post(f"/leaves/{r.json()['id']}/approve").status_code == 422  # saldo insuficiente
    hr.post(f"/leaves/{r.json()['id']}/reject")
    ok = hr.post("/leaves", {"employee_id": e["id"], "leave_type": "vacation", "date_from": "2026-03-16", "date_to": "2026-03-21"}).json()
    assert hr.post(f"/leaves/{ok['id']}/approve").status_code == 200
    overlap = hr.post("/leaves", {"employee_id": e["id"], "leave_type": "paid", "date_from": "2026-03-20", "date_to": "2026-03-20"})
    assert overlap.status_code == 422
    unpaid = hr.post("/leaves", {"employee_id": e["id"], "leave_type": "unpaid", "date_from": "2026-03-04", "date_to": "2026-03-05"}).json()
    hr.post(f"/leaves/{unpaid['id']}/approve")
    bal = next(b for b in hr.get("/leaves/balances").json() if b["employee_id"] == e["id"])
    assert n(bal["taken"]) == 6
    run = hr.post("/payroll/runs", {"year": 2026, "month": 3}).json()
    s = next(x for x in run["slips"] if x["employee_id"] == e["id"])
    assert n(s["days_worked"]) == 28 and n(s["salary"]) == 14000  # 2 días sin goce descontados; vacaciones se pagan normal
    hr.post(f"/payroll/runs/{run['id']}/cancel", {})


def test_attendance_overtime_feeds_payroll(hr):
    e = _emp(hr, "Luis Torres", 24000, "2023-04-01")
    r = hr.post("/attendance", {"employee_id": e["id"], "date": "2026-04-06", "check_in": "08:00", "check_out": "19:00"})
    assert r.status_code == 200, r.text
    assert n(r.json()["worked_hours"]) == 10 and n(r.json()["overtime_hours"]) == 2  # 1 h de almuerzo; jornada de 8 h
    bad = hr.post("/attendance", {"employee_id": e["id"], "date": "2026-04-07", "check_in": "18:00", "check_out": "08:00"})
    assert bad.status_code == 422
    run = hr.post("/payroll/runs", {"year": 2026, "month": 4}).json()
    s = next(x for x in run["slips"] if x["employee_id"] == e["id"])
    assert n(s["overtime_hours"]) == 2 and n(s["overtime_pay"]) == D("400.00")  # 24,000/30/8 x 2 x 2
    hr.post(f"/payroll/runs/{run['id']}/cancel", {})


def test_settlement_dismissal_with_severance(hr):
    e = _emp(hr, "Rosa Martínez", 18000, "2022-05-01", contract_type="indefinite")
    prev = hr.get(f"/payroll/employees/{e['id']}/settlement-preview?reason=dismissal&date_=2026-04-30").json()
    # 4 años: 3 x 30 + 1 x 20 = 110 días
    assert n(prev["severance_days"]) == 110 and n(prev["severance"]) == 66000
    r = hr.post("/payroll/runs", {"run_type": "settlement", "year": 2026, "employee_id": e["id"], "termination_date": "2026-04-30",
                                  "termination_reason": "dismissal"})
    assert r.status_code == 200, r.text
    s = r.json()["slips"][0]
    assert n(s["severance"]) == 66000 and n(s["salary"]) == 18000
    assert n(s["aguinaldo"]) == D("7500.00")  # dic-25 a abr-26: 150 días / 360
    assert n(s["ir_base"]) == n(s["salary"]) + n(s["vacation_pay"]) - n(s["inss_employee"])  # aguinaldo e indemnización exentos
    p = hr.post(f"/payroll/runs/{r.json()['id']}/post")
    assert p.status_code == 200, p.text
    emp = hr.get(f"/hr/employees/{e['id']}").json()
    assert emp["state"] == "terminated" and emp["termination_reason"] == "dismissal"
    # la renuncia con causa justificada no genera indemnización
    e2 = _emp(hr, "Pedro Ruiz", 12000, "2021-01-01")
    pv = hr.get(f"/payroll/employees/{e2['id']}/settlement-preview?reason=just_cause&date_=2026-04-30").json()
    assert n(pv["severance"]) == 0


def test_hr_permissions(client, admin, hr):
    roles = {r["code"]: r for r in admin.get("/roles").json()}
    assert "payroll.post" in roles["contador"]["permissions"] and "payroll.read" not in roles["cajero"]["permissions"]
    assert "leaves.approve" in roles["gerente_general"]["permissions"]
    r = hr.post("/users", {"email": "auditor.rrhh@systra.local", "full_name": "Auditor RRHH", "password": "Audit123*",
                           "role_id": roles["auditor"]["id"]})
    assert r.status_code == 200, r.text
    tok = login(client, "auditor.rrhh@systra.local", "Audit123*")["access_token"]
    aud = Api(client, tok, hr.company_id)
    runs = aud.get("/payroll/runs")
    assert runs.status_code == 200
    assert aud.post("/payroll/runs", {"year": 2026, "month": 6}).status_code == 403
    assert aud.post("/hr/employees", {"full_name": "X Y Z", "monthly_salary": 1, "hire_date": "2026-01-01"}).status_code == 403


def test_hr_apps_can_be_deactivated(hr):
    assert hr.post("/apps/asistencias/deactivate").status_code == 200
    assert hr.get("/attendance").status_code == 403
    assert hr.post("/apps/asistencias/install").status_code == 200
    assert hr.get("/attendance").status_code == 200


def test_demo_payroll_generated_and_purgeable(admin):
    st = admin.get("/demo/status").json()
    if not st["employees"]:
        assert admin.post("/demo/load").status_code == 200
    runs = admin.get("/payroll/runs").json()
    types = {r["run_type"] for r in runs}
    assert {"monthly", "aguinaldo", "settlement"} <= types
    assert all(r["state"] == "paid" for r in runs)
    emps = admin.get("/hr/employees?state=all").json()
    assert any(e["state"] == "terminated" for e in emps) and len(emps) == 9
    assert admin.get("/reports/balance-sheet?as_of=2026-12-31").json()["balanced"]
    assert admin.get("/leaves?state=pending").json()
    r = admin.post("/demo/purge")
    assert r.status_code == 200, r.text
    st = admin.get("/demo/status").json()
    assert st["employees"] == 0 and st["payroll_runs"] == 0
    assert admin.post("/demo/load").status_code == 200  # las pruebas siguientes usan la empresa demo completa
