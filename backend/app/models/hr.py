"""Recursos humanos: departamentos, empleados, asistencias, ausencias (vacaciones y permisos) y nómina."""
import datetime as _dt
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Integer, Numeric, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from .base import MONEY, CompanyScoped, DemoFlag

HOURS = Numeric(8, 2)

# Grupo de cuentas de gasto del catálogo base: 611 administración, 621 operaciones, 631 ventas
EXPENSE_GROUPS = {"611": "Administración", "621": "Operaciones", "631": "Ventas"}


class Department(Base, CompanyScoped, DemoFlag):
    __tablename__ = "hr_departments"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    expense_group: Mapped[str] = mapped_column(String(3), default="611")  # dónde se registra el gasto de planilla
    cost_center_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centers.id", ondelete="SET NULL"))
    manager_id: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Employee(Base, CompanyScoped, DemoFlag):
    __tablename__ = "hr_employees"
    __table_args__ = (UniqueConstraint("company_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    identification: Mapped[str | None] = mapped_column(String(30))  # cédula
    inss_number: Mapped[str | None] = mapped_column(String(30))
    birth_date: Mapped[_dt.date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(1))
    email: Mapped[str | None] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(String(300))
    job_title: Mapped[str | None] = mapped_column(String(120))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("hr_departments.id", ondelete="SET NULL"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("hr_employees.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Tercero contable asociado (subcuentas de salarios por pagar, adelantos, etc.)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("partners.id", ondelete="SET NULL"))
    contract_type: Mapped[str] = mapped_column(String(15), default="indefinite")  # indefinite/fixed_term/service
    hire_date: Mapped[_dt.date] = mapped_column(Date)
    contract_end: Mapped[_dt.date | None] = mapped_column(Date)
    monthly_salary: Mapped[Decimal] = mapped_column(MONEY, default=0)
    pay_method: Mapped[str] = mapped_column(String(12), default="transfer")  # transfer/cash/check
    bank_name: Mapped[str | None] = mapped_column(String(60))
    bank_account: Mapped[str | None] = mapped_column(String(40))
    vacation_opening_days: Mapped[Decimal] = mapped_column(HOURS, default=0)  # saldo inicial al migrar
    vacation_opening_date: Mapped[_dt.date | None] = mapped_column(Date)  # fecha de ese saldo; acumula desde ahí
    state: Mapped[str] = mapped_column(String(12), default="active")  # active/terminated
    termination_date: Mapped[_dt.date | None] = mapped_column(Date)
    termination_reason: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    department: Mapped[Department | None] = relationship()


class Attendance(Base, CompanyScoped, DemoFlag):
    __tablename__ = "hr_attendances"
    __table_args__ = (UniqueConstraint("employee_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employees.id", ondelete="CASCADE"), index=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    check_in: Mapped[_dt.time | None] = mapped_column(Time)
    check_out: Mapped[_dt.time | None] = mapped_column(Time)
    worked_hours: Mapped[Decimal] = mapped_column(HOURS, default=0)
    overtime_hours: Mapped[Decimal] = mapped_column(HOURS, default=0)
    status: Mapped[str] = mapped_column(String(12), default="present")  # present/absent/late
    notes: Mapped[str | None] = mapped_column(String(300))


class Holiday(Base, CompanyScoped):
    """Feriado: nacional (Código del Trabajo art. 66, Ley 1272), local (fiestas patronales del municipio) o de la empresa.
    No se descuenta de vacaciones y las horas trabajadas en él se pagan como extraordinarias."""

    __tablename__ = "hr_holidays"
    __table_args__ = (UniqueConstraint("company_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[_dt.date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(160))
    scope: Mapped[str] = mapped_column(String(10), default="national")  # national/local/company
    paid: Mapped[bool] = mapped_column(Boolean, default=True)


class Leave(Base, CompanyScoped, DemoFlag):
    """Ausencia: vacaciones, permiso con o sin goce de salario, subsidio INSS, maternidad."""

    __tablename__ = "hr_leaves"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employees.id", ondelete="CASCADE"), index=True)
    leave_type: Mapped[str] = mapped_column(String(20))  # vacation/paid/unpaid/sick/maternity
    date_from: Mapped[_dt.date] = mapped_column(Date)
    date_to: Mapped[_dt.date] = mapped_column(Date)
    days: Mapped[Decimal] = mapped_column(HOURS)
    reason: Mapped[str | None] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(12), default="pending")  # pending/approved/rejected/cancelled
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    employee: Mapped[Employee] = relationship()


class PayrollRun(Base, CompanyScoped, DemoFlag):
    """Planilla: mensual, de aguinaldo o de liquidación final."""

    __tablename__ = "hr_payroll_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    run_type: Mapped[str] = mapped_column(String(12), default="monthly")  # monthly/aguinaldo/settlement
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    # Planilla quincenal: 1 = del 1 al 15, 2 = del 16 al fin de mes (None en mensual, aguinaldo y liquidación)
    period: Mapped[int | None] = mapped_column(Integer)
    date_from: Mapped[_dt.date] = mapped_column(Date)
    date_to: Mapped[_dt.date] = mapped_column(Date)
    payment_date: Mapped[_dt.date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(12), default="draft")  # draft/posted/paid/cancelled
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"))
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", ondelete="SET NULL"))
    payment_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", ondelete="SET NULL"))
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id", ondelete="SET NULL"))
    config_snapshot: Mapped[dict | None] = mapped_column(JSON)  # tasas usadas en el cálculo (trazabilidad)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    slips: Mapped[list["Payslip"]] = relationship(back_populates="run", cascade="all, delete-orphan", order_by="Payslip.id")


class Payslip(Base, DemoFlag):
    """Colilla de pago de un empleado dentro de una planilla."""

    __tablename__ = "hr_payslips"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("hr_payroll_runs.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employees.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    expense_group: Mapped[str] = mapped_column(String(3), default="611")
    cost_center_id: Mapped[int | None] = mapped_column(Integer)
    monthly_salary: Mapped[Decimal] = mapped_column(MONEY, default=0)
    days_worked: Mapped[Decimal] = mapped_column(HOURS, default=30)
    unpaid_days: Mapped[Decimal] = mapped_column(HOURS, default=0)
    # Entradas variables (editables en borrador)
    overtime_hours: Mapped[Decimal] = mapped_column(HOURS, default=0)
    commissions: Mapped[Decimal] = mapped_column(MONEY, default=0)
    bonuses: Mapped[Decimal] = mapped_column(MONEY, default=0)
    other_deductions: Mapped[Decimal] = mapped_column(MONEY, default=0)  # adelantos, préstamos, embargos
    # Resultados del cálculo
    salary: Mapped[Decimal] = mapped_column(MONEY, default=0)
    overtime_pay: Mapped[Decimal] = mapped_column(MONEY, default=0)
    # Horas trabajadas en feriados y su pago (como horas extraordinarias, Código del Trabajo arts. 62 y 66)
    holiday_hours: Mapped[Decimal | None] = mapped_column(HOURS, default=0)
    holiday_pay: Mapped[Decimal | None] = mapped_column(MONEY, default=0)
    vacation_pay: Mapped[Decimal] = mapped_column(MONEY, default=0)
    aguinaldo: Mapped[Decimal] = mapped_column(MONEY, default=0)
    severance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    gross: Mapped[Decimal] = mapped_column(MONEY, default=0)
    inss_base: Mapped[Decimal] = mapped_column(MONEY, default=0)
    inss_employee: Mapped[Decimal] = mapped_column(MONEY, default=0)
    ir_base: Mapped[Decimal] = mapped_column(MONEY, default=0)
    ir: Mapped[Decimal] = mapped_column(MONEY, default=0)
    net: Mapped[Decimal] = mapped_column(MONEY, default=0)
    inss_employer: Mapped[Decimal] = mapped_column(MONEY, default=0)
    inatec: Mapped[Decimal] = mapped_column(MONEY, default=0)
    prov_vacation: Mapped[Decimal] = mapped_column(MONEY, default=0)
    prov_aguinaldo: Mapped[Decimal] = mapped_column(MONEY, default=0)
    prov_severance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    detail: Mapped[dict | None] = mapped_column(JSON)  # explicación del cálculo
    run: Mapped[PayrollRun] = relationship(back_populates="slips")
    employee: Mapped[Employee] = relationship()
