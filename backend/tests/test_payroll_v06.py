"""v0.6 RR. HH.: feriados nacionales, planilla quincenal, pago de feriados laborados, reporte INSS (SIE) y VET de planilla."""
from datetime import date
from decimal import Decimal as D

import pytest

from conftest import API, Api
from app.services import holidays as hol
from app.services import payroll as svc


def n(v):
    return D(str(v))


@pytest.fixture(scope="module")
def co(client, admin):
    r = client.post(API + "/companies", data={"name": "Planillas Quincenales"}, headers={"Authorization": f"Bearer {admin.token}"})
    assert r.status_code == 200, r.text
    api = Api(client, admin.token, r.json()["company"]["id"])
    d = api.post("/hr/departments", {"code": "ADM", "name": "Administración", "expense_group": "611"})
    api.dept = d.json()["id"]
    e = api.post("/hr/employees", {"full_name": "Ana Rivas", "monthly_salary": 20000, "hire_date": "2024-01-01", "department_id": api.dept,
                                   "identification": "001-010190-0001A", "inss_number": "12345678"})
    assert e.status_code == 200, e.text
    api.emp = e.json()["id"]
    return api


def test_national_holidays_rules():
    h26 = dict(hol.national_holidays(2026))
    h27 = dict(hol.national_holidays(2027))
    assert hol.easter(2027) == date(2027, 3, 28)
    assert h27[date(2027, 3, 25)] == "Jueves Santo" and h27[date(2027, 3, 26)] == "Viernes Santo"
    assert len(h27) == 14 and date(2027, 1, 18) in h27 and date(2027, 11, 8) in h27 and date(2027, 5, 30) in h27
    assert date(2026, 1, 18) not in h26 and date(2026, 2, 2) in h26  # Ley 1272 vigente desde el 20/01/2026
    # los feriados no cuentan como días de vacaciones
    assert svc.count_leave_days(date(2027, 4, 26), date(2027, 5, 2), holidays={date(2027, 5, 1)}) == 5


def test_holidays_api_and_leave_days(co):
    r = co.get("/hr/holidays", params={"year": 2027})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 14 and all(i["scope"] == "national" for i in items)
    r = co.post("/hr/holidays", {"date": "2027-08-01", "name": "Santo Domingo (Managua)", "scope": "local"})
    assert r.status_code == 200, r.text
    assert co.post("/hr/holidays", {"date": "2027-08-01", "name": "Otro"}).status_code == 422
    assert len(co.get("/hr/holidays", params={"year": 2027}).json()["items"]) == 15
    r = co.post("/leaves", {"employee_id": co.emp, "leave_type": "vacation", "date_from": "2027-04-26", "date_to": "2027-05-02"})
    assert r.status_code == 200, r.text
    assert n(r.json()["days"]) == 5  # lunes a sábado menos el 1 de mayo
    co.post(f"/leaves/{r.json()['id']}/cancel")


def test_biweekly_payroll_with_worked_holiday(co):
    # 14 de septiembre de 2026 (feriado, lunes): laboró 8 horas
    r = co.post("/attendance", {"employee_id": co.emp, "date": "2026-09-14", "check_in": "08:00", "check_out": "17:00"})
    assert r.status_code == 200, r.text
    r = co.post("/payroll/runs", {"run_type": "biweekly", "year": 2026, "month": 9, "period": 1})
    assert r.status_code == 200, r.text
    q1 = r.json()
    assert q1["date_from"] == "2026-09-01" and q1["date_to"] == "2026-09-15" and "1.ª quincena" in q1["name"]
    s1 = q1["slips"][0]
    assert n(s1["salary"]) == 10000 and n(s1["days_worked"]) == 15
    assert n(s1["holiday_hours"]) == 8 and n(s1["holiday_pay"]) == D("1333.33")  # 20,000/30/8 x 8 h x 2
    assert n(s1["inss_employee"]) == D("793.33")  # 7% de 11,333.33
    base1 = n(s1["ir_base"])
    assert n(s1["ir"]) == (svc.annual_ir(base1 * 2 * 12, svc.DEFAULTS["ir_brackets"]) / 12 / 2).quantize(D("0.01"))
    # no se mezcla con planilla mensual, y la 2.ª quincena exige la 1.ª contabilizada
    assert co.post("/payroll/runs", {"year": 2026, "month": 9}).status_code == 422
    assert co.post("/payroll/runs", {"run_type": "biweekly", "year": 2026, "month": 9, "period": 2}).status_code == 422
    assert co.post("/payroll/runs", {"run_type": "biweekly", "year": 2026, "month": 9, "period": 1}).status_code == 422
    r = co.post(f"/payroll/runs/{q1['id']}/post")
    assert r.status_code == 200, r.text
    entry = co.get(f"/entries/{r.json()['entry_id']}").json()
    assert n(entry["total_debit"]) == n(entry["total_credit"])
    r = co.post("/payroll/runs", {"run_type": "biweekly", "year": 2026, "month": 9, "period": 2})
    assert r.status_code == 200, r.text
    q2 = r.json()
    s2 = q2["slips"][0]
    assert q2["date_from"] == "2026-09-16" and q2["date_to"] == "2026-09-30" and n(s2["salary"]) == 10000 and n(s2["holiday_pay"]) == 0
    month_ir = svc.annual_ir((base1 + n(s2["ir_base"])) * 12, svc.DEFAULTS["ir_brackets"]) / 12
    assert abs(n(s1["ir"]) + n(s2["ir"]) - month_ir) <= D("0.01")  # la 2.ª quincena liquida el IR del mes
    assert co.post(f"/payroll/runs/{q2['id']}/post").status_code == 200
    co.ir_month = n(s1["ir"]) + n(s2["ir"])
    co.inss_month = n(s1["inss_employee"]) + n(s2["inss_employee"])


def test_inss_report_and_vet(co):
    e2 = co.post("/hr/employees", {"full_name": "Luis Toruño", "monthly_salary": 12000, "hire_date": "2026-10-05", "department_id": co.dept})
    assert e2.status_code == 200
    r = co.get("/payroll/reports/inss", params={"year": 2026, "month": 9})
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["rows"]) == 1 and d["rows"][0]["inss_number"] == "12345678" and n(d["rows"][0]["days"]) == 30
    assert n(d["rows"][0]["inss_employee"]) == co.inss_month and n(d["rows"][0]["weeks"]) == 4
    oct_ = co.get("/payroll/reports/inss", params={"year": 2026, "month": 10}).json()
    assert any(x["type"].startswith("Alta") and x["name"] == "Luis Toruño" for x in oct_["news"])
    assert co.get("/payroll/reports/inss", params={"year": 2026, "month": 9, "format": "xlsx"}).status_code == 200
    v = co.get("/payroll/reports/vet", params={"year": 2026, "month": 9}).json()
    assert len(v["rows"]) == 1 and v["rows"][0]["ruc"] == "0010101900001A" and n(v["rows"][0]["withheld"]) == co.ir_month
    assert any("renglón" in w for w in v["warnings"])
    assert co.get("/payroll/reports/vet", params={"year": 2026, "month": 9, "format": "xlsx"}).status_code == 200
    # la DMI de la DGI incluye las retenciones de planilla
    dmi = co.get("/dgi/monthly", params={"year": 2026, "month": 9}).json()
    sal = [w for w in dmi["withholdings"] if w["code"] == "IR-SALARIOS"]
    assert len(sal) == 1 and n(sal[0]["withheld"]) == co.ir_month
    assert n(dmi["total_dgi"]) >= co.ir_month
