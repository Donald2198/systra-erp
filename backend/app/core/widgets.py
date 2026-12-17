"""Catálogo de widgets para los tableros personalizables (app Tableros e indicadores).

Cada widget se calcula en vivo desde la contabilidad (services.reports.dashboard). `perm`: permiso necesario para verlo.
kind: kpi (indicador), chart (gráfico), list (lista con barras). sizes: anchos permitidos en columnas (de 4).
"""

WIDGETS: list[dict] = [
    # Indicadores
    dict(key="cash", name="Efectivo y bancos", kind="kpi", category="Liquidez", perm="bank.read", fmt="money", sizes=[1, 2]),
    dict(key="current_ratio", name="Liquidez corriente", kind="kpi", category="Liquidez", perm="reports.read", fmt="ratio", sizes=[1, 2]),
    dict(key="working_capital", name="Capital de trabajo", kind="kpi", category="Liquidez", perm="reports.read", fmt="money", sizes=[1, 2]),
    dict(key="revenue_ytd", name="Ventas netas del año", kind="kpi", category="Resultados", perm="reports.read", fmt="money", sizes=[1, 2]),
    dict(key="gross_profit_ytd", name="Utilidad bruta del año", kind="kpi", category="Resultados", perm="reports.read", fmt="money", sizes=[1, 2]),
    dict(key="net_income_ytd", name="Resultado neto del año", kind="kpi", category="Resultados", perm="reports.read", fmt="money", sizes=[1, 2]),
    dict(key="gross_margin", name="Margen bruto", kind="kpi", category="Resultados", perm="reports.read", fmt="pct", sizes=[1, 2]),
    dict(key="net_margin", name="Margen neto", kind="kpi", category="Resultados", perm="reports.read", fmt="pct", sizes=[1, 2]),
    dict(key="receivable", name="Cuentas por cobrar", kind="kpi", category="Cartera", perm="invoices.read", fmt="money", sizes=[1, 2]),
    dict(key="overdue_receivable", name="Cartera vencida", kind="kpi", category="Cartera", perm="invoices.read", fmt="money", sizes=[1, 2]),
    dict(key="payable", name="Cuentas por pagar", kind="kpi", category="Cartera", perm="invoices.read", fmt="money", sizes=[1, 2]),
    dict(key="overdue_payable", name="Pagos vencidos", kind="kpi", category="Cartera", perm="invoices.read", fmt="money", sizes=[1, 2]),
    dict(key="draft_entries", name="Asientos en borrador", kind="kpi", category="Control", perm="entries.read", fmt="count", sizes=[1, 2]),
    # Gráficos y listas
    dict(key="monthly_pnl", name="Ingresos vs. costos y gastos (12 meses)", kind="chart", category="Resultados", perm="reports.read", sizes=[2, 3, 4]),
    dict(key="monthly_result", name="Resultado mensual (12 meses)", kind="chart", category="Resultados", perm="reports.read", sizes=[2, 3, 4]),
    dict(key="expense_mix", name="Gastos del año por grupo", kind="list", category="Resultados", perm="reports.read", sizes=[1, 2]),
    dict(key="banks", name="Saldos de cajas y bancos", kind="list", category="Liquidez", perm="bank.read", sizes=[1, 2]),
    dict(key="aging", name="Antigüedad de saldos (cobrar y pagar)", kind="chart", category="Cartera", perm="invoices.read", sizes=[2, 3, 4]),
    dict(key="top_customers", name="Principales saldos de clientes", kind="list", category="Cartera", perm="invoices.read", sizes=[1, 2]),
    dict(key="top_suppliers", name="Principales saldos con proveedores", kind="list", category="Cartera", perm="invoices.read", sizes=[1, 2]),
]
WIDGET_BY_KEY = {w["key"]: w for w in WIDGETS}

# Plantillas para crear tableros rápidamente
TEMPLATES: list[dict] = [
    dict(key="blank", name="Tablero vacío", description="Empiece desde cero y agregue los widgets que necesite.", widgets=[]),
    dict(key="gerencial", name="Gerencial", description="Ventas, resultado, márgenes, liquidez y tendencia mensual.",
         widgets=[("revenue_ytd", 1), ("net_income_ytd", 1), ("gross_margin", 1), ("current_ratio", 1), ("monthly_pnl", 3), ("expense_mix", 1)]),
    dict(key="tesoreria", name="Tesorería", description="Efectivo, bancos, pagos próximos y cartera.",
         widgets=[("cash", 1), ("working_capital", 1), ("receivable", 1), ("payable", 1), ("banks", 2), ("aging", 2)]),
    dict(key="cobranza", name="Cobranza", description="Cartera, vencidos y principales clientes.",
         widgets=[("receivable", 1), ("overdue_receivable", 1), ("payable", 1), ("overdue_payable", 1), ("aging", 3), ("top_customers", 1)]),
]
