"""Datos de demostración: empresa ficticia con 2 años de operaciones registradas a través de los mismos
servicios que usa el sistema (facturas, pagos, nómina, depreciaciones, cierres). Todo queda marcado
is_demo=True y puede eliminarse sin afectar catálogo, impuestos, diarios ni configuración."""
import calendar
import random
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..core.money import ZERO, D, money
from ..core.security import hash_password
from ..models import (Dashboard, Message, Notification, Attachment, BankAccount, BankStatement, BankStatementLine, Branch, Budget, BudgetLine, Company, CostCenter,
                      DepreciationLine, ExchangeRate, FiscalYear, FixedAsset, Invoice, InvoiceLine, Journal, JournalEntry, JournalLine,
                      Partner, Payment, PaymentAllocation, Period, Role, User, UserCompany)
from . import assets as asset_svc
from . import banking, closing, income_tax, invoicing, ledger, reports
from . import payroll as payroll_svc
from ..models.hr import Attendance, Department, Employee, Leave, PayrollRun, Payslip
from .setup import OFFICIAL_RATE_USD, account_by_code, create_company

DEMO_DOMAIN = "demo.systra.local"
from ..core.config import get_settings  # noqa: E402

DEMO_PASSWORD = "Demo1234*"  # valor por defecto; configurable con SYSTRA_DEMO_PASSWORD
CUSTOMERS = [
    ("Supermercados La Económica, S.A. (DEMO)", True, 30), ("Ferretería El Constructor (DEMO)", False, 15),
    ("Farmacias Salud Total, S.A. (DEMO)", True, 30), ("Hotel Brisas del Lago (DEMO)", True, 30),
    ("Restaurante El Fogón (DEMO)", False, 0), ("Colegio San Ignacio (DEMO)", False, 30),
    ("Distribuidora Norteña, S.A. (DEMO)", True, 45), ("Clínica Médica Integral (DEMO)", False, 15),
    ("Comercial Pacífico Sur (DEMO)", False, 30), ("Panadería Doña Rosa (DEMO)", False, 0),
]
FOREIGN_CUSTOMERS = [("Central American Imports LLC (DEMO)", "US"), ("Comercializadora Tica, S.A. (DEMO)", "CR")]
SUPPLIERS = [  # nombre, tipo, días crédito, retenciones
    ("Importadora de Abarrotes Centroamericana (DEMO)", "merch", 30, ["RET-IR-2"]),
    ("Productos Lácteos del Norte (DEMO)", "merch", 15, ["RET-IR-2"]),
    ("Empaques y Plásticos Nicas (DEMO)", "merch", 30, ["RET-IR-2", "RET-IMI-1"]),
    ("Inmobiliaria Los Robles (DEMO)", "rent", 0, ["RET-IR-2"]),
    ("Empresa Distribuidora de Energía (DEMO)", "energy", 0, []),
    ("Telecomunicaciones Nicaragua Net (DEMO)", "internet", 0, []),
    ("Seguridad Integral Guardianes (DEMO)", "security", 15, ["RET-IR-2"]),
    ("Estación de Servicio La Rotonda (DEMO)", "fuel", 0, []),
    ("Lic. Mario Pérez - Asesoría Legal (DEMO)", "legal", 0, ["RET-IR-10"]),
    ("AutoNica Vehículos y Equipos (DEMO)", "assets", 30, ["RET-IR-2"]),
]
EMPLOYEES = [  # nombre, cargo, salario, departamento/centro costo, fecha de ingreso
    ("Ana Lucía Morales (DEMO)", "Gerente General", 65000, "ADM", date(2016, 2, 1)),
    ("Carlos Javier Ruiz (DEMO)", "Contador", 38000, "ADM", date(2019, 5, 6)),
    ("María José Castillo (DEMO)", "Auxiliar Contable", 20000, "ADM", date(2023, 3, 1)),
    ("José Daniel Herrera (DEMO)", "Jefe de Bodega", 24000, "OPE", date(2020, 8, 17)),
    ("Luis Alberto Gómez (DEMO)", "Conductor", 15000, "OPE", date(2022, 1, 10)),
    ("Karla Vanessa López (DEMO)", "Ejecutiva de Ventas", 22000, "VEN", date(2021, 9, 1)),
    ("Pedro Antonio Silva (DEMO)", "Vendedor", 18000, "VEN", date(2024, 6, 3)),
    ("Sofía Isabel Rivas (DEMO)", "Cajera Sucursal León", 16000, "LEO", date(2024, 11, 4)),
    ("Roberto Carlos Méndez (DEMO)", "Bodeguero", 14000, "OPE", date(2021, 3, 1)),
]
ROLE_USERS = [("gerente_general", "gerente"), ("gerente_financiero", "finanzas"), ("contador", "contador"),
              ("auxiliar_contable", "auxiliar"), ("contralor", "contralor"), ("auditor", "auditor"), ("cajero", "cajero"),
              ("consulta", "consulta")]


def _ir_laboral_mensual(salary: Decimal) -> Decimal:
    """Tabla progresiva IR rentas del trabajo (art. 23 LCT) sobre salario neto de INSS, anualizado."""
    annual = (salary - salary * Decimal("0.07")) * 12
    brackets = [(Decimal(100000), 0, 0), (Decimal(200000), Decimal("0.15"), 0), (Decimal(350000), Decimal("0.20"), Decimal(15000)),
                (Decimal(500000), Decimal("0.25"), Decimal(45000)), (Decimal(10**12), Decimal("0.30"), Decimal(82500))]
    lower = Decimal(0)
    for top, rate, base in brackets:
        if annual <= top:
            return money((base + (annual - lower) * rate) / 12) if rate else ZERO
        lower = top
    return ZERO


class DemoBuilder:
    def __init__(self, db: Session, company: Company, today: date):
        self.db, self.c, self.today = db, company, today
        self.cid = company.id
        self.rnd = random.Random(2026)
        self.acc = lambda code: account_by_code(db, self.cid, code).id

    # ---------------------------------------------------------- maestros
    def masters(self):
        db, cid = self.db, self.cid
        leon = db.scalar(select(Branch).where(Branch.company_id == cid, Branch.code == "LEO"))
        if not leon:
            leon = Branch(company_id=cid, code="LEO", name="Sucursal León", address="León, Nicaragua (DEMO)")
            db.add(leon)
        self.leon = leon
        self.cc = {}
        for code, name in (("ADM", "Administración"), ("OPE", "Operaciones y bodega"), ("VEN", "Ventas Managua"), ("LEO", "Sucursal León")):
            cc = CostCenter(company_id=cid, code=code, name=name, is_demo=True)
            db.add(cc)
            self.cc[code] = cc
        db.flush()
        banks = [("Caja chica Managua", "cash", None, None, "NIO", "11101000"), ("Caja general C$", "cash", None, None, "NIO", "11102001"),
                 ("Caja general US$", "cash", None, None, "USD", "11102002"), ("BAC Cta. C$ 001-234567", "bank", "BAC", "001234567", "NIO", "11104004"),
                 ("Avanz Cta. US$ 778-99001", "bank", "Avanz", "77899001", "USD", "11104002"),
                 ("Banpro Cta. C$ 100-200300 (POS León)", "bank", "Banpro", "100200300", "NIO", "11104007")]
        self.banks = {}
        for name, kind, bank, num, cur, code in banks:
            jtype = "cash" if kind == "cash" else "bank"
            j = db.scalar(select(Journal).where(Journal.company_id == cid, Journal.journal_type == jtype))
            b = BankAccount(company_id=cid, name=name, kind=kind, bank_name=bank, account_number=num, currency_code=cur,
                            account_id=self.acc(code), journal_id=j.id, branch_id=leon.id if "León" in name else None, is_demo=True)
            db.add(b)
            self.banks[code] = b
        self.customers, self.foreign, self.suppliers, self.employees = [], [], {}, []
        n = 1
        for name, agent, days in CUSTOMERS:
            p = Partner(company_id=cid, code=f"C{n:04d}", name=name, ruc=f"J03100000{n:05d}", is_customer=True, is_withholding_agent=agent,
                        payment_terms_days=days, credit_limit=Decimal(500000), city=self.rnd.choice(["Managua", "León", "Masaya", "Granada"]),
                        email=f"compras{n}@cliente-demo.ni", phone=f"2255-{1000 + n}", is_demo=True)
            db.add(p)
            self.customers.append(p)
            n += 1
        for name, country in FOREIGN_CUSTOMERS:
            p = Partner(company_id=cid, code=f"C{n:04d}", name=name, ruc=f"EXT-{n:04d}", is_customer=True, country=country,
                        payment_terms_days=30, email=f"purchasing{n}@foreign-demo.com", is_demo=True)
            db.add(p)
            self.foreign.append(p)
            n += 1
        for i, (name, kind, days, wh) in enumerate(SUPPLIERS, 1):
            p = Partner(company_id=cid, code=f"P{i:04d}", name=name, ruc=f"J03100001{i:05d}" if "Lic." not in name else f"001-150380-000{i}X",
                        person_type="natural" if "Lic." in name else "juridica", is_supplier=True, payment_terms_days=days,
                        email=f"facturacion{i}@proveedor-demo.ni", is_demo=True, notes=f"Retenciones habituales: {', '.join(wh) or 'ninguna'}")
            db.add(p)
            self.suppliers.setdefault(kind, []).append((p, wh))
        depts = {}
        for code, name, group in (("ADM", "Administración y finanzas", "611"), ("OPE", "Operaciones y bodega", "621"),
                                  ("VEN", "Ventas Managua", "631"), ("LEO", "Sucursal León", "631")):
            depts[code] = Department(company_id=cid, code=code, name=f"{name} (DEMO)", expense_group=group, cost_center_id=self.cc[code].id,
                                     is_demo=True)
            db.add(depts[code])
        db.flush()
        self.hr_employees = {}
        for i, (name, job, sal, cc, hired) in enumerate(EMPLOYEES, 1):
            ident = f"001-0101{80 + i}-00{i:02d}A"
            p = Partner(company_id=cid, code=f"E{i:04d}", name=name, ruc=ident, person_type="natural",
                        is_employee=True, job_title=job, monthly_salary=Decimal(sal), notes=f"Centro de costo {cc}", is_demo=True)
            db.add(p)
            db.flush()
            e = Employee(company_id=cid, code=f"E{i:04d}", full_name=name, identification=ident, inss_number=f"{18000000 + i * 7919}",
                         job_title=job, department_id=depts[cc].id, branch_id=leon.id if cc == "LEO" else None, hire_date=hired,
                         monthly_salary=Decimal(sal), partner_id=p.id, email=f"empleado{i}@demo.systra.local", phone=f"8888-{1000 + i}",
                         bank_name="BAC", bank_account=f"3601{i:05d}", vacation_opening_date=date(2025, 1, 1),
                         vacation_opening_days=Decimal(self.rnd.randint(4, 15)) if hired < date(2024, 7, 1) else Decimal(0), gender="F" if name.split()[0].endswith("a") else "M", is_demo=True)
            db.add(e)
            self.hr_employees[e.code] = e
            self.employees.append((p, cc))
        db.flush()

    # ---------------------------------------------------------- utilidades
    def day(self, y, m, lo=1, hi=28):
        d = date(y, m, self.rnd.randint(lo, min(hi, calendar.monthrange(y, m)[1])))
        return min(d, self.today)

    def entry(self, d, desc, lines, jtype="general", **kw):
        return ledger.create_and_post(self.db, self.cid, date_=d, description=desc, lines=lines, journal_type=jtype, is_demo=True, **kw)

    def invoice(self, mt, partner, d, lines, cur="NIO", wh=None, branch=None, ref=None):
        inv = invoicing.save_invoice(self.db, self.c, {"move_type": mt, "partner_id": partner.id, "date": d, "currency_code": cur,
                                                        "lines": lines, "withholding_codes": wh or [], "branch_id": branch,
                                                        "supplier_reference": ref}, is_demo=True)
        return invoicing.post_invoice(self.db, self.c, inv)

    def pay(self, inv, d, bank_code, amount=None):
        if d > self.today or inv.amount_residual <= 0:
            return None
        ptype = "inbound" if inv.move_type == "out_invoice" else "outbound"
        return invoicing.register_payment(self.db, self.c, {
            "payment_type": ptype, "partner_id": inv.partner_id, "bank_account_id": self.banks[bank_code].id, "date": d,
            "allocations": [{"invoice_id": inv.id, "amount": amount or inv.amount_residual}], "apply_withholdings": True,
            "method": "transfer" if bank_code.startswith("111040") else "cash"}, is_demo=True)

    # ---------------------------------------------------------- apertura y activos
    def opening(self):
        d = date(2025, 1, 1)
        usd = Decimal(40000)
        lines = [
            {"account_id": self.acc("11104004"), "debit": 2500000, "description": "Saldo inicial BAC C$"},
            {"account_id": self.acc("11104002"), "debit": money(usd * OFFICIAL_RATE_USD), "currency_code": "USD", "amount_currency": usd,
             "description": "Saldo inicial Avanz US$ 40,000"},
            {"account_id": self.acc("11102001"), "debit": 60000, "description": "Saldo inicial caja general"},
            {"account_id": self.acc("11101000"), "debit": 10000, "description": "Fondo de caja chica"},
            {"account_id": self.acc("11303000"), "debit": 1850000, "description": "Inventario inicial de mercadería"},
            {"account_id": self.acc("11506000"), "debit": 90000, "description": "Depósito en garantía local"},
            {"account_id": self.acc("31101000"), "credit": 5000000, "description": "Capital social suscrito y pagado"},
        ]
        total_dr = sum(D(l.get("debit")) for l in lines)
        lines.append({"account_id": self.acc("31103000"), "credit": money(total_dr - 5000000), "description": "Resultados acumulados"})
        self.entry(d, "Asiento de apertura - saldos iniciales (DEMO)", lines, "opening", origin="opening")
        self.entry(date(2025, 2, 3), "Desembolso préstamo bancario BAC 24 meses (DEMO)",
                   [{"account_id": self.acc("11104004"), "debit": 1200000}, {"account_id": self.acc("21301000"), "credit": 1200000}], "bank")
        self.loan_balance = Decimal(1200000)

    def buy_assets(self):
        sup, wh = self.suppliers["assets"][0]
        items = [("VEH-001", "Camión de reparto Hino 4.5 Ton", "Equipo de transporte", date(2025, 3, 10), 1450000, 60, "12105000", "19102000", "62302000", "OPE"),
                 ("COM-001", "Servidor y 6 computadoras", "Equipo de cómputo", date(2025, 2, 20), 240000, 24, "12108000", "19105000", "61305000", "ADM"),
                 ("MOB-001", "Mobiliario de oficina Managua", "Mobiliario", date(2025, 1, 25), 180000, 60, "12106000", "19103000", "61303000", "ADM"),
                 ("MOB-002", "Estantería y mostradores León", "Mobiliario", date(2025, 6, 5), 95000, 60, "12106000", "19103000", "61303000", "LEO"),
                 ("MAQ-001", "Montacargas eléctrico", "Maquinaria", date(2026, 4, 15), 520000, 96, "12107000", "19104000", "62304000", "OPE")]
        self.asset_invoices = []
        for code, name, cat, d, cost, life, a, dep, exp, cc in items:
            inv = self.invoice("in_invoice", sup, d, [{"description": name, "account_id": self.acc(a), "quantity": 1, "unit_price": cost,
                                                     "tax_codes": ["IVA-15-C"], "cost_center_id": self.cc[cc].id}], wh=wh, ref=f"F-{code}")
            fa = FixedAsset(company_id=self.cid, code=code, name=name, category=cat, acquisition_date=d,
                            depreciation_start=date(d.year, d.month, 1), cost=cost, salvage_value=0, useful_life_months=life,
                            asset_account_id=self.acc(a), depreciation_account_id=self.acc(dep), expense_account_id=self.acc(exp),
                            cost_center_id=self.cc[cc].id, supplier_id=sup.id, invoice_id=inv.id, is_demo=True)
            self.db.add(fa)
            self.asset_invoices.append(inv)
            self.bills.append(inv)
        self.db.flush()

    # ---------------------------------------------------------- operaciones mensuales
    def month(self, y, m):
        rnd, acc, last = self.rnd, self.acc, date(y, m, calendar.monthrange(y, m)[1])
        month_end_ok = last < self.today
        # Venta de divisas: el excedente en US$ (cobros de exportaciones) se vende al banco y se acredita a BAC C$
        d_fx = date(y, m, 3)
        if d_fx <= self.today and (y, m) != (2025, 1):
            avanz = self.banks["11104002"]
            usd_bal = banking.book_balance(self.db, avanz, d_fx)
            if usd_bal > Decimal(25000):
                usd = money(usd_bal - Decimal(15000))
                nio_book = money(banking.book_balance(self.db, avanz, d_fx, currency=False) * usd / usd_bal)
                self.entry(d_fx, f"Venta de US$ {usd:,.2f} a BAC (conversión de divisas)",
                           [{"account_id": acc("11104004"), "debit": nio_book},
                            {"account_id": acc("11104002"), "credit": nio_book, "currency_code": "USD", "amount_currency": -usd}], "bank")
        growth = Decimal(1 + (y - 2025) * 0.12 + m * 0.005)
        season = Decimal(1.35) if m in (11, 12) else Decimal(0.9) if m in (2, 9) else Decimal(1)
        goods_sales = ZERO
        # Ventas locales
        for _ in range(rnd.randint(7, 10)):
            cust = rnd.choice(self.customers)
            d = self.day(y, m)
            if d > self.today:
                continue
            leon = rnd.random() < 0.25
            qty = rnd.randint(40, 150)
            price = money(Decimal(rnd.randint(1100, 2400)) * growth * season)
            lines = [{"description": rnd.choice(["Abarrotes surtidos (caja)", "Lácteos y derivados (caja)", "Productos de limpieza (caja)",
                                                 "Bebidas y refrescos (caja)"]), "account_id": acc("41101000"), "quantity": qty,
                      "unit_price": price, "tax_codes": ["IVA-15"], "cost_center_id": self.cc["LEO" if leon else "VEN"].id,
                      "discount_pct": rnd.choice([0, 0, 0, 5])}]
            if rnd.random() < 0.3:
                lines.append({"description": "Servicio de entrega y logística", "account_id": acc("41102000"), "quantity": 1,
                              "unit_price": money(Decimal(rnd.randint(3000, 9000))), "tax_codes": ["IVA-15"], "cost_center_id": self.cc["OPE"].id})
            wh = ["RET-IR-2-V"] if cust.is_withholding_agent else []
            inv = self.invoice("out_invoice", cust, d, lines, wh=wh, branch=self.leon.id if leon else None)
            goods_sales += sum(D(l.subtotal) for l in inv.lines if l.account_id == acc("41101000"))
            self.sales.append(inv)
        # Exportaciones en US$
        if rnd.random() < 0.6:
            cust = rnd.choice(self.foreign)
            d = self.day(y, m)
            if d <= self.today:
                usd = money(Decimal(rnd.randint(4000, 12000)) * growth)
                inv = self.invoice("out_invoice", cust, d, [{"description": "Exportación café oro y derivados (lote)", "account_id": acc("41101000"),
                                                            "quantity": 1, "unit_price": usd, "tax_codes": ["IVA-0"],
                                                            "cost_center_id": self.cc["VEN"].id}], cur="USD")
                goods_sales += money(usd * D(inv.exchange_rate))
                self.sales.append(inv)
        # Compras de mercadería: se reponen según el costo de ventas proyectado del mes,
        # manteniendo un inventario mínimo (el inventario nunca queda negativo).
        if not hasattr(self, "inv_level"):
            self.inv_level = Decimal(1850000)  # inventario inicial del asiento de apertura
        expected_cost = money(goods_sales * Decimal("0.62"))
        target = money(expected_cost * Decimal(str(rnd.uniform(0.90, 1.04))))
        floor = Decimal(1100000)
        projected = self.inv_level + target - expected_cost
        if projected < floor:
            target += money(floor - projected)
        n = rnd.randint(2, 4)
        bought = ZERO
        for i in range(n):
            sup, wh = rnd.choice(self.suppliers["merch"])
            d = self.day(y, m, 1, 25)
            if d > self.today:
                d = self.today
            amt = money(target / n * Decimal(str(rnd.uniform(0.85, 1.15)))) if i < n - 1 else money(target - bought)
            if amt <= 0:
                continue
            inv = self.invoice("in_invoice", sup, d, [{"description": "Compra de mercadería para reventa", "account_id": acc("11303000"),
                                                       "quantity": 1, "unit_price": amt, "tax_codes": ["IVA-15-C"]}], wh=wh,
                               ref=f"FP-{y}{m:02d}{rnd.randint(100, 999)}")
            self.bills.append(inv)
            bought += amt
            self.inv_level += D(inv.amount_untaxed)
        # Gastos recurrentes
        recurring = [("rent", "62226000", 52000, ["IVA-15-C"], "OPE", "Alquiler bodega y oficinas"),
                     ("energy", "62225000", rnd.randint(18000, 26000), ["IVA-15-C"], "OPE", "Energía eléctrica"),
                     ("internet", "61213000", 4800, ["IVA-15-C"], "ADM", "Internet dedicado"),
                     ("security", "61206000", 28000, ["IVA-15-C"], "ADM", "Servicio de seguridad"),
                     ("fuel", "62214000", rnd.randint(14000, 22000), ["IVA-15-C"], "OPE", "Combustible flota")]
        if m % 3 == 0:
            recurring.append(("legal", "61207000", 15000, [], "ADM", "Honorarios asesoría legal trimestral"))
        for kind, code, amt, taxes, cc, desc in recurring:
            sup, wh = self.suppliers[kind][0]
            d = self.day(y, m, 3, 12)
            if d > self.today:
                continue
            inv = self.invoice("in_invoice", sup, d, [{"description": f"{desc} {m:02d}/{y}", "account_id": acc(code), "quantity": 1,
                                                       "unit_price": amt, "tax_codes": taxes, "cost_center_id": self.cc[cc].id}], wh=wh,
                               ref=f"{kind.upper()[:3]}-{y}{m:02d}")
            inv.expense_category = "gasto"
            self.bills.append(inv)
        # Cobros de facturas (la mayoría se cobra; algunas quedan vencidas)
        for inv in list(self.sales):
            if inv.amount_residual <= 0:
                continue
            due = inv.due_date
            pay_d = due + timedelta(days=rnd.randint(-5, 12))
            if pay_d.year == y and pay_d.month == m and rnd.random() < 0.9:
                bank = "11104002" if inv.currency_code == "USD" else rnd.choice(["11104004"] * 7 + ["11102001", "11104007", "11104007"])
                self.pay(inv, max(pay_d, inv.date), bank)
            elif pay_d < date(y, m, 1) and rnd.random() < 0.5:
                bank = "11104002" if inv.currency_code == "USD" else "11104004"
                self.pay(inv, self.day(y, m), bank)
        # Pagos a proveedores
        for inv in list(self.bills):
            if inv.amount_residual <= 0:
                continue
            pay_d = inv.due_date + timedelta(days=rnd.randint(-3, 3)) if inv.due_date > inv.date else inv.date + timedelta(days=rnd.randint(0, 5))
            if (pay_d.year, pay_d.month) <= (y, m):
                bank = "11102001" if inv.partner.name.startswith("Estación") else "11104004"
                if bank == "11102001" and banking.book_balance(self.db, self.banks[bank], last) < D(inv.amount_residual) + 20000:
                    bank = "11104004"  # sin efectivo suficiente en caja: se paga por transferencia
                self.pay(inv, min(max(pay_d, inv.date, date(y, m, 1)), last), bank)
        if not month_end_ok:
            return
        # Depósito de efectivo de caja general y traslado del POS León a la cuenta principal BAC
        for code, keep in (("11102001", Decimal(60000)), ("11104007", Decimal(100000))):
            bal = banking.book_balance(self.db, self.banks[code], last)
            if bal > keep:
                amt = money(bal - keep)
                self.entry(last, f"Traslado de fondos a BAC desde {self.banks[code].name}",
                           [{"account_id": acc("11104004"), "debit": amt}, {"account_id": acc(code), "credit": amt}], "bank")
        # Costo de ventas (sistema periódico simplificado)
        cost = expected_cost
        self.inv_level -= cost
        if cost:
            self.entry(last, f"Costo de ventas del mes {m:02d}/{y}", [{"account_id": acc("51101000"), "debit": cost, "cost_center_id": self.cc["VEN"].id},
                                                                       {"account_id": acc("11303000"), "credit": cost}], origin="manual")
        self.payroll(y, m, last)
        # Impuesto municipal 1% sobre ingresos del mes
        sales_month = sum(money(D(i.amount_untaxed) * D(i.exchange_rate)) for i in self.sales if i.date.year == y and i.date.month == m)
        imi = money(sales_month * Decimal("0.01"))
        if imi:
            self.entry(last, f"IMI 1% sobre ingresos {m:02d}/{y}", [{"account_id": acc("62235000"), "debit": imi, "cost_center_id": self.cc["ADM"].id},
                                                                     {"account_id": acc("21506000"), "credit": imi}])
        # Comisiones bancarias
        fee = Decimal(450 + rnd.randint(0, 300))
        self.entry(last, f"Comisiones bancarias {m:02d}/{y}", [{"account_id": acc("64103000"), "debit": fee},
                                                               {"account_id": acc("11104004"), "credit": fee}], "bank")
        # Cuota del préstamo
        if (y, m) >= (2025, 3) and self.loan_balance > 0:
            interest = money(self.loan_balance * Decimal("0.0125"))
            principal = min(money(Decimal(1200000) / 24), self.loan_balance)
            self.loan_balance -= principal
            self.entry(self.day(y, m, 20, 25), f"Cuota préstamo BAC {m:02d}/{y}",
                       [{"account_id": acc("21301000"), "debit": principal}, {"account_id": acc("64101000"), "debit": interest},
                        {"account_id": acc("11104004"), "credit": principal + interest}], "bank")
        # Liquidación mensual de IVA (débito vs crédito fiscal)
        b = reports.balances(self.db, self.cid, date_to=last)
        iva_cr = money(b.get(acc("11401000"), (ZERO, ZERO))[0] - b.get(acc("11401000"), (ZERO, ZERO))[1])
        iva_db = money(b.get(acc("21501000"), (ZERO, ZERO))[1] - b.get(acc("21501000"), (ZERO, ZERO))[0])
        offset = min(iva_cr, iva_db)
        if offset > 0:
            self.entry(last, f"Liquidación IVA {m:02d}/{y}: compensación crédito fiscal",
                       [{"account_id": acc("21501000"), "debit": offset}, {"account_id": acc("11401000"), "credit": offset}])
        asset_svc.run_depreciation(self.db, self.cid, last, is_demo=True)

    def payroll(self, y, m, last):
        """Planilla mensual calculada, contabilizada y pagada con el módulo de Nómina (mismo servicio que usa el usuario)."""
        if (y, m) == (2025, 8):
            self.settlement()
        if last > self.today:
            return
        run = payroll_svc.create_run(self.db, self.c, run_type="monthly", year=y, month=m, is_demo=True)
        for s in run.slips:  # comisiones de ventas y horas extra de bodega para mostrar entradas variables
            if s.expense_group == "631":
                s.commissions = money(Decimal(self.rnd.randint(15, 45)) * 100)
            if s.employee.job_title in ("Jefe de Bodega", "Conductor") and not s.overtime_hours:
                s.overtime_hours = Decimal(self.rnd.choice([0, 4, 6, 8, 12]))
        payroll_svc.post_run(self.db, self.c, run)
        payroll_svc.pay_run(self.db, self.c, run, self.banks["11104004"].id, last)
        if m == 12:
            ag = payroll_svc.create_run(self.db, self.c, run_type="aguinaldo", year=y, month=12, payment_date=date(y, 12, 10), is_demo=True)
            payroll_svc.post_run(self.db, self.c, ag)
            payroll_svc.pay_run(self.db, self.c, ag, self.banks["11104004"].id, date(y, 12, 10))

    def settlement(self):
        """Renuncia de un empleado en agosto 2025: liquidación final con vacaciones, aguinaldo e indemnización."""
        emp = self.hr_employees["E0009"]
        run = payroll_svc.create_run(self.db, self.c, run_type="settlement", year=2025, month=8, employee_id=emp.id,
                                     termination_date=date(2025, 8, 15), termination_reason="resignation", is_demo=True)
        payroll_svc.post_run(self.db, self.c, run)
        payroll_svc.pay_run(self.db, self.c, run, self.banks["11104004"].id, date(2025, 8, 20))

    def hr_leaves(self):
        """Vacaciones gozadas, permisos, subsidio y solicitudes pendientes (antes de calcular las planillas)."""
        y = self.today.year
        leaves = [("E0002", "vacation", date(2025, 4, 14), date(2025, 4, 19), "approved", "Semana Santa"),
                  ("E0004", "vacation", date(2025, 12, 22), date(2026, 1, 3), "approved", "Vacaciones de fin de año"),
                  ("E0006", "paid", date(2025, 6, 9), date(2025, 6, 9), "approved", "Trámite personal"),
                  ("E0005", "sick", date(2025, 10, 6), date(2025, 10, 8), "approved", "Subsidio INSS por enfermedad"),
                  ("E0003", "vacation", self.today + timedelta(days=20), self.today + timedelta(days=26), "pending", "Viaje familiar"),
                  ("E0007", "unpaid", self.today + timedelta(days=8), self.today + timedelta(days=8), "pending", "Asunto personal")]
        for code, lt, d1, d2, st, reason in leaves:
            self.db.add(Leave(company_id=self.cid, employee_id=self.hr_employees[code].id, leave_type=lt, date_from=d1, date_to=d2,
                              days=payroll_svc.count_leave_days(d1, d2), reason=f"{reason} (DEMO)", state=st, is_demo=True))
        self.db.flush()

    def hr_activity(self):
        """Asistencias de las últimas semanas, vacaciones gozadas y solicitudes pendientes."""
        emps = [e for e in self.hr_employees.values() if e.state == "active"]
        start = date(self.today.year, self.today.month, 1)  # mes en curso: aún no se ha pagado
        d = start
        while d <= self.today:
            if d.weekday() < 6:
                for e in emps:
                    late = self.rnd.random() < 0.06
                    absent = self.rnd.random() < 0.02
                    cin = time(8, self.rnd.randint(10, 40)) if late else time(7, self.rnd.randint(45, 59))
                    extra = self.rnd.choice([0, 0, 0, 0, 1, 2]) if e.job_title in ("Jefe de Bodega", "Conductor") else 0
                    cout = time(17 + extra, self.rnd.randint(0, 20)) if d.weekday() < 5 else time(12, 0)
                    worked, ot = (ZERO, ZERO) if absent else payroll_svc.compute_attendance(cin, cout, 8 if d.weekday() < 5 else 4)
                    self.db.add(Attendance(company_id=self.cid, employee_id=e.id, date=d, check_in=None if absent else cin,
                                           check_out=None if absent else cout, worked_hours=worked, overtime_hours=ot,
                                           status="absent" if absent else ("late" if late else "present"), is_demo=True,
                                           notes="Marcación biométrica (DEMO)"))
            d += timedelta(days=1)
        self.db.flush()

    def pay_taxes(self, y, m):
        """Día 15: pago de INSS, INATEC, IR retenido, retenciones, IVA y alcaldía del mes anterior."""
        d = date(y, m, 15)
        if d > self.today:
            return
        prev_end = date(y, m, 1) - timedelta(days=1)
        b = reports.balances(self.db, self.cid, date_to=prev_end)
        lines, total = [], ZERO
        for code, label in (("21601000", "INSS"), ("21602000", "INATEC"), ("21502000", "IR salarios"), ("21503000", "Retenciones IR 2%"),
                            ("21505000", "Retenciones IR 10%"), ("21506000", "Alcaldía (IMI y retenciones)"), ("21501000", "IVA neto por pagar"),
                            ("21508000", "Anticipo IR"), ("21507000", "IR anual")):
            dr, cr = b.get(self.acc(code), (ZERO, ZERO))
            bal = money(cr - dr)
            if bal > 0:
                lines.append({"account_id": self.acc(code), "debit": bal, "description": f"Pago {label}"})
                total += bal
        if lines:
            lines.append({"account_id": self.acc("11104004"), "credit": total, "description": "Pago de impuestos y cargas sociales"})
            self.entry(d, f"Pago de impuestos y cargas sociales de {prev_end:%m/%Y}", lines, "bank")

    # ---------------------------------------------------------- extras
    def budget_2026(self):
        b = Budget(company_id=self.cid, name="Presupuesto operativo 2026", year=2026, state="approved", is_demo=True,
                   notes="Presupuesto de demostración")
        plan = {"41101000": 1250000, "41102000": 35000, "51101000": 760000, "62226000": 52000, "62225000": 23000, "61206000": 28000,
                "62214000": 19000, "61101000": 123000, "62101000": 39000, "63101000": 56000, "64101000": 9000}
        for code, amt in plan.items():
            for mth in range(1, 13):
                f = Decimal(1.3) if mth in (11, 12) and code.startswith(("4", "5")) else Decimal(1)
                b.lines.append(BudgetLine(account_id=self.acc(code), month=mth, amount=money(Decimal(amt) * f)))
        self.db.add(b)

    def bank_statement(self):
        """Estado de cuenta BAC del mes anterior: incluye un cargo que no está en libros y omite partidas en tránsito."""
        bank = self.banks["11104004"]
        first = date(self.today.year, self.today.month, 1)
        start = date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1)
        end = first - timedelta(days=1)
        q = select(JournalLine).where(JournalLine.account_id == bank.account_id, JournalLine.posted.is_(True),
                                      JournalLine.date >= start, JournalLine.date <= end).order_by(JournalLine.date)
        jls = list(self.db.scalars(q))
        opening = banking.book_balance(self.db, bank, start - timedelta(days=1))
        # Simula conciliaciones de meses anteriores ya realizadas
        self.db.execute(update(JournalLine).where(JournalLine.account_id == bank.account_id, JournalLine.date < start)
                        .values(bank_reconciled=True))
        lines = []
        for i, jl in enumerate(jls):
            if i in (len(jls) - 1, len(jls) - 3):  # partidas en tránsito
                continue
            lines.append({"date": jl.date, "description": (jl.description or "Movimiento")[:120], "reference": f"BAC{jl.id:06d}",
                          "amount": money(D(jl.debit) - D(jl.credit))})
        lines.append({"date": end, "description": "Cargo por chequera y manejo de cuenta", "reference": "ND-7781", "amount": Decimal("-380.00")})
        lines.append({"date": end, "description": "Intereses ganados cuenta corriente", "reference": "NC-1203", "amount": Decimal("215.40")})
        st = banking.create_statement(self.db, self.cid, bank, f"Estado BAC {end:%m/%Y}", lines, opening, is_demo=True)
        banking.auto_match(self.db, st)

    def users(self):
        for code, alias in ROLE_USERS:
            email = f"{alias}@{DEMO_DOMAIN}"
            u = self.db.scalar(select(User).where(User.email == email))
            if not u:
                role = self.db.scalar(select(Role).where(Role.code == code))
                u = User(email=email, full_name=f"{role.name} (DEMO)", password_hash=hash_password(get_settings().demo_password))
                self.db.add(u)
                self.db.flush()
            if not self.db.scalar(select(UserCompany).where(UserCompany.user_id == u.id, UserCompany.company_id == self.cid)):
                role = self.db.scalar(select(Role).where(Role.code == code))
                self.db.add(UserCompany(user_id=u.id, company_id=self.cid, role_id=role.id, branch_id=self.leon.id if code == "cajero" else None))

    def run(self):
        self.sales = []
        for y in (2025, 2026, self.today.year):
            ledger.ensure_fiscal_year(self.db, self.cid, y)
        if not self.db.scalar(select(ExchangeRate).where(ExchangeRate.company_id == self.cid, ExchangeRate.date == date(2025, 1, 1))):
            self.db.add(ExchangeRate(company_id=self.cid, currency_code="USD", date=date(2025, 1, 1), rate=OFFICIAL_RATE_USD, source="BCN"))
        income_tax.ensure_accounts(self.db, self.cid)
        self.masters()
        self.hr_leaves()
        self.opening()
        self.bills = []
        self.buy_assets()
        y, m = 2025, 1
        while date(y, m, 1) <= self.today:
            if (y, m) != (2025, 1):
                self.pay_taxes(y, m)
            self.month(y, m)
            if date(y, m, calendar.monthrange(y, m)[1]) < self.today:
                income_tax.post_advance(self.db, self.c, y, m, is_demo=True)
            if (y, m) == (2025, 12):
                income_tax.post_annual(self.db, self.c, 2025, is_demo=True)
                closing.close_fiscal_year(self.db, self.c, self.db.scalar(select(FiscalYear).where(
                    FiscalYear.company_id == self.cid, FiscalYear.year == 2025)))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        self.budget_2026()
        self.hr_activity()
        self.bank_statement()
        self.users()  # idempotente: los usuarios demo se necesitan para custodios, arqueos y firmas
        self.db.flush()
        from . import demo_v05
        demo_v05.build(self)  # Finanzas, Caja de resguardo y Documentos
        # Períodos cerrados hasta dos meses antes de hoy
        limit = date(self.today.year, self.today.month, 1) - timedelta(days=32)
        for p in self.db.scalars(select(Period).where(Period.company_id == self.cid, Period.date_end <= limit, Period.state == "open")):
            closing.close_period(self.db, p)
        # Documentos en borrador para mostrar el flujo de aprobación
        ledger.build_entry(self.db, self.cid, date_=self.today, description="Reclasificación de gastos de representación (borrador DEMO)",
                           lines=[{"account_id": self.acc("61219000"), "debit": 3500}, {"account_id": self.acc("62229000"), "credit": 3500}],
                           is_demo=True)
        invoicing.save_invoice(self.db, self.c, {"move_type": "out_invoice", "partner_id": self.customers[0].id, "date": self.today,
                                                 "lines": [{"description": "Pedido especial (borrador)", "account_id": self.acc("41101000"),
                                                            "quantity": 10, "unit_price": 1500, "tax_codes": ["IVA-15"]}]}, is_demo=True)
        self.users()
        self.db.flush()
        self.conversations()
        from . import calendar as calendar_svc
        calendar_svc.seed_demo(self.db, self.c, self.today)

    def conversations(self):
        """Mensajes internos ficticios entre los usuarios demo (app Conversaciones)."""
        u = {alias: self.db.scalar(select(User).where(User.email == f"{alias}@{DEMO_DOMAIN}")) for _, alias in ROLE_USERS}
        base = datetime.combine(self.today, time(8, 0), tzinfo=timezone.utc)
        script = [("auxiliar", "contador", -26, "Buenos días, ya registré las facturas de compra de la semana. ¿Las puede revisar?"),
                  ("contador", "auxiliar", -25, "Sí, las reviso antes del mediodía. Recuerde adjuntar los soportes escaneados."),
                  ("finanzas", "contador", -6, "Necesito el estado de resultados de noviembre para la junta del viernes."),
                  ("contador", "finanzas", -5, "Ya está cerrado noviembre. Puede sacarlo desde Contabilidad > Reportes."),
                  ("cajero", "contador", -3, "El estado de cuenta BAC trae dos depósitos que no encuentro en libros."),
                  ("contador", "cajero", -2, "Son partidas en tránsito; las dejamos pendientes en la conciliación.")]
        from ..core.widgets import TEMPLATES
        tpl = {t["key"]: t for t in TEMPLATES}
        for owner, key, name in (("gerente", "gerencial", "Tablero gerencial (DEMO)"), ("contador", "cobranza", "Cobranza y cartera (DEMO)")):
            self.db.add(Dashboard(company_id=self.cid, owner_id=u[owner].id, name=name, description=tpl[key]["description"], shared=True,
                                  widgets=[{"id": f"{key}{i}", "key": k, "size": sz} for i, (k, sz) in enumerate(tpl[key]["widgets"])],
                                  is_demo=True))
        for i, (a, b, hours, body) in enumerate(script):
            ts = base + timedelta(hours=hours, minutes=i)
            self.db.add(Message(company_id=self.cid, sender_id=u[a].id, recipient_id=u[b].id, body=body, is_demo=True,
                                created_at=ts, read_at=ts + timedelta(minutes=20) if i < 4 else None))
        self.db.flush()


def demo_inbox(db: Session, company: Company, user: User):
    """Mensajes y notificaciones de ejemplo dirigidos a un usuario real (p. ej. el administrador) en la empresa demo."""
    now = datetime.now(timezone.utc)
    senders = {alias: db.scalar(select(User).where(User.email == f"{alias}@{DEMO_DOMAIN}")) for _, alias in ROLE_USERS}
    msgs = [("gerente", -30, "Bienvenido a SyStra. Esta es una empresa ficticia para probar el sistema."),
            ("contador", -4, "Dejé un asiento de reclasificación en borrador para su aprobación."),
            ("finanzas", -1, "¿Podemos revisar el presupuesto 2026 contra lo real esta semana?")]
    for alias, hours, body in msgs:
        if senders.get(alias):
            db.add(Message(company_id=company.id, sender_id=senders[alias].id, recipient_id=user.id, body=body, is_demo=True,
                           created_at=now + timedelta(hours=hours)))
    notes = [("success", "Ejercicio 2025 cerrado", "El resultado se trasladó a resultados acumulados.", "/periodos"),
             ("info", "Estado de cuenta BAC importado", "Quedan movimientos por conciliar.", "/conciliacion"),
             ("warning", "Impuestos sin verificar", "Confirme las tasas con su contador antes de operar.", "/impuestos")]
    db.add(Dashboard(company_id=company.id, owner_id=user.id, name="Mi tesorería (DEMO)", shared=False, is_demo=True,
                     description="Tablero privado de ejemplo: edítelo, agregue o quite widgets.",
                     widgets=[{"id": f"t{i}", "key": k, "size": sz} for i, (k, sz) in enumerate(
                         [("cash", 1), ("receivable", 1), ("payable", 1), ("net_income_ytd", 1), ("banks", 2), ("monthly_result", 2)])]))
    from . import calendar as calendar_svc
    calendar_svc.invite_user_to_demo(db, company.id, user)
    for level, title, body, link in notes:
        db.add(Notification(company_id=company.id, user_id=user.id, level=level, title=title, body=body, link=link, is_demo=True))
    db.flush()


def demo_status(db: Session, cid: int) -> dict:
    from sqlalchemy import func

    count = lambda m: db.scalar(select(func.count()).select_from(m).where(m.company_id == cid, m.is_demo.is_(True)))  # noqa
    return {"entries": count(JournalEntry), "invoices": count(Invoice), "payments": count(Payment), "partners": count(Partner),
            "assets": count(FixedAsset), "bank_accounts": count(BankAccount), "budgets": count(Budget),
            "employees": count(Employee), "payroll_runs": count(PayrollRun)}


def load_demo(db: Session, company: Company, today: date | None = None):
    if demo_status(db, company.id)["entries"]:
        from ..core.errors import BusinessError
        raise BusinessError("La empresa ya tiene datos de demostración; elimínelos antes de volver a cargarlos")
    DemoBuilder(db, company, today or date.today()).run()
    from . import ops_demo
    ops_demo.seed(db, company, today)  # inventarios, compras, ventas, CRM, POS, logística y producción
    return demo_status(db, company.id)


def create_demo_company(db: Session, today: date | None = None) -> Company:
    company, _ = create_company(db, name="Distribuidora Ejemplo, S.A. (DEMO)", legal_name="Distribuidora Ejemplo, Sociedad Anónima — EMPRESA FICTICIA",
                                ruc="J0000000000000-DEMO", address="Km 5 Carretera a Masaya, Managua (ficticia)", phone="2255-0000",
                                email="info@demo.systra.local", is_demo=True, years=(2025, 2026))
    load_demo(db, company, today)
    return company


def purge_demo(db: Session, company: Company) -> dict:
    """Elimina todas las transacciones y maestros marcados como demostración. Conserva catálogo, diarios, impuestos,
    tipos de cambio, ejercicios y la configuración de la empresa."""
    cid = company.id
    before = demo_status(db, cid)
    from . import ops_demo
    ops_demo.purge(db, cid)  # documentos de operaciones (referencian facturas, pagos y asientos)
    from . import demo_v05
    demo_v05.purge(db, cid)
    demo_entries = select(JournalEntry.id).where(JournalEntry.company_id == cid, JournalEntry.is_demo.is_(True))
    for fy in db.scalars(select(FiscalYear).where(FiscalYear.company_id == cid)):
        if fy.closing_entry_id or fy.opening_entry_id:
            fy.closing_entry_id = fy.opening_entry_id = None
            fy.state = "open"
    db.execute(update(Period).where(Period.company_id == cid).values(state="open"))
    st_ids = select(BankStatement.id).where(BankStatement.company_id == cid, BankStatement.is_demo.is_(True))
    db.execute(delete(BankStatementLine).where(BankStatementLine.statement_id.in_(st_ids)))
    db.execute(delete(BankStatement).where(BankStatement.company_id == cid, BankStatement.is_demo.is_(True)))
    db.execute(update(BankStatementLine).where(BankStatementLine.journal_line_id.in_(
        select(JournalLine.id).where(JournalLine.entry_id.in_(demo_entries)))).values(journal_line_id=None, reconciled=False))
    pay_ids = select(Payment.id).where(Payment.company_id == cid, Payment.is_demo.is_(True))
    db.execute(delete(PaymentAllocation).where(PaymentAllocation.payment_id.in_(pay_ids)))
    db.execute(delete(Payment).where(Payment.company_id == cid, Payment.is_demo.is_(True)))
    asset_ids = select(FixedAsset.id).where(FixedAsset.company_id == cid, FixedAsset.is_demo.is_(True))
    db.execute(delete(DepreciationLine).where(DepreciationLine.asset_id.in_(asset_ids)))
    db.execute(delete(FixedAsset).where(FixedAsset.company_id == cid, FixedAsset.is_demo.is_(True)))
    inv_ids = select(Invoice.id).where(Invoice.company_id == cid, Invoice.is_demo.is_(True))
    db.execute(update(Invoice).where(Invoice.company_id == cid).values(refund_of_id=None))
    db.execute(delete(InvoiceLine).where(InvoiceLine.invoice_id.in_(inv_ids)))
    db.execute(delete(Invoice).where(Invoice.company_id == cid, Invoice.is_demo.is_(True)))
    bud_ids = select(Budget.id).where(Budget.company_id == cid, Budget.is_demo.is_(True))
    db.execute(delete(BudgetLine).where(BudgetLine.budget_id.in_(bud_ids)))
    db.execute(delete(Budget).where(Budget.company_id == cid, Budget.is_demo.is_(True)))
    run_ids = select(PayrollRun.id).where(PayrollRun.company_id == cid, PayrollRun.is_demo.is_(True))
    db.execute(delete(Payslip).where(Payslip.run_id.in_(run_ids)))
    db.execute(delete(PayrollRun).where(PayrollRun.company_id == cid, PayrollRun.is_demo.is_(True)))
    db.execute(delete(Attendance).where(Attendance.company_id == cid, Attendance.is_demo.is_(True)))
    db.execute(delete(Leave).where(Leave.company_id == cid, Leave.is_demo.is_(True)))
    db.execute(delete(Employee).where(Employee.company_id == cid, Employee.is_demo.is_(True)))
    db.execute(delete(Department).where(Department.company_id == cid, Department.is_demo.is_(True)))
    db.execute(update(JournalEntry).where(JournalEntry.company_id == cid).values(reversed_entry_id=None, reversal_of_id=None)
               .where(JournalEntry.is_demo.is_(True)))
    db.execute(delete(JournalLine).where(JournalLine.entry_id.in_(demo_entries)))
    db.execute(delete(JournalEntry).where(JournalEntry.company_id == cid, JournalEntry.is_demo.is_(True)))
    db.execute(delete(BankAccount).where(BankAccount.company_id == cid, BankAccount.is_demo.is_(True)))
    db.execute(delete(Partner).where(Partner.company_id == cid, Partner.is_demo.is_(True)))
    db.execute(delete(CostCenter).where(CostCenter.company_id == cid, CostCenter.is_demo.is_(True)))
    for a in db.scalars(select(Attachment).where(Attachment.company_id == cid, Attachment.is_demo.is_(True))):
        db.delete(a)
    from . import calendar as calendar_svc
    calendar_svc.purge_demo(db, cid)
    db.execute(delete(Message).where(Message.company_id == cid, Message.is_demo.is_(True)))
    db.execute(delete(Dashboard).where(Dashboard.company_id == cid, Dashboard.is_demo.is_(True)))
    db.execute(delete(Notification).where(Notification.company_id == cid, Notification.is_demo.is_(True)))
    demo_users = select(User.id).where(User.email.like(f"%@{DEMO_DOMAIN}"))
    db.execute(delete(UserCompany).where(UserCompany.company_id == cid, UserCompany.user_id.in_(demo_users)))
    if not db.scalar(select(JournalEntry.id).where(JournalEntry.company_id == cid).limit(1)):
        db.execute(update(Journal).where(Journal.company_id == cid).values(next_number=1))
    db.flush()
    return {"deleted": before, "remaining": demo_status(db, cid)}
