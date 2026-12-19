"""Registro de aplicaciones (módulos) de SyStra ERP.

status:
  available -> construida; puede instalarse, activarse y desactivarse por empresa.
  coming    -> planificada; aparece en el portal como "Próximamente" y NO puede instalarse.
core: no se puede desactivar (otras aplicaciones dependen de ella o es parte del sistema).
perms: el usuario ve la app si su rol tiene AL MENOS uno de estos permisos (lista vacía = todos los usuarios).
parent: aplicación principal que la integra (v0.7). Si la app principal está activa y el usuario tiene acceso, la app
        integrada no aparece como icono propio en el portal: sus pantallas se abren desde el menú de la principal.
        Conserva su estado, permisos, datos y rutas; si la principal se desactiva, vuelve a mostrarse sola.
"""

CATEGORIES = {
    "finanzas": "Finanzas y contabilidad",
    "ventas": "Ventas y clientes",
    "operaciones": "Compras, inventario y operaciones",
    "rrhh": "Recursos humanos",
    "productividad": "Productividad",
    "sistema": "Sistema",
}

APPS: list[dict] = [
    # ---------------------------------------------------------------- finanzas
    dict(code="contabilidad", name="Contabilidad", category="finanzas", status="available", core=True, depends=[],
         perms=["accounts.read", "entries.read", "reports.read"],
         description="Catálogo de cuentas, asientos, libros, estados financieros, impuestos, monedas y cierres."),
    dict(code="finanzas", name="Finanzas", category="finanzas", status="available", core=False, depends=["contabilidad", "tesoreria"],
         perms=["finance.read"],
         description="Indicadores financieros, proyecciones de flujo de caja, líneas de crédito e inversiones."),
    dict(code="tesoreria", name="Tesorería", category="finanzas", status="available", core=False, depends=["contabilidad", "facturacion"],
         parent="contabilidad",
         perms=["bank.read", "payments.read"],
         description="Cajas y bancos, cobros, pagos, transferencias, notas de crédito/débito, recibos y conciliación bancaria."),
    dict(code="facturacion", name="Facturación", category="finanzas", status="available", core=False, depends=["contabilidad", "contactos"],
         parent="ventas",
         perms=["invoices.read"],
         description="Facturas de venta y compra con productos de Inventarios, notas de crédito y débito, retenciones, CxC y CxP."),
    dict(code="activos", name="Activos fijos", category="finanzas", status="available", core=False, depends=["contabilidad"],
         perms=["assets.read"], description="Registro de activos, depreciación mensual automática y bajas."),
    dict(code="presupuestos", name="Presupuestos", category="finanzas", status="available", core=False, depends=["contabilidad"],
         perms=["budgets.read"], description="Presupuestos por cuenta y centro de costo, comparación contra lo real."),
    dict(code="caja_resguardo", name="Caja de resguardo", category="finanzas", status="available", core=False, depends=["tesoreria"],
         perms=["vault.read"],
         description="Control de bóveda, arqueos y fondos en custodia."),
    # ---------------------------------------------------------------- ventas
    dict(code="ventas", name="Ventas", category="ventas", status="available", core=False, depends=["facturacion", "inventarios"], perms=["sales.read"],
         description="Cotizaciones, pedidos, punto de venta, facturación, devoluciones y comisiones."),
    dict(code="pos", name="Punto de venta", category="ventas", status="available", core=False, depends=["ventas"], perms=["pos.use"],
         parent="ventas",
         description="Ventas de mostrador, arqueo de caja y tickets."),
    dict(code="contactos", name="Contactos", category="ventas", status="available", core=False, depends=[],
         perms=["partners.read"], description="Clientes, proveedores y empleados con sus datos fiscales y de crédito."),
    dict(code="crm", name="CRM", category="ventas", status="available", core=False, depends=["contactos"], perms=["crm.read"],
         description="Oportunidades, embudo de ventas y seguimiento de clientes."),
    # ---------------------------------------------------------------- operaciones
    dict(code="compras", name="Compras", category="operaciones", status="available", core=False, depends=["facturacion", "inventarios"], perms=["purchases.read"],
         description="Órdenes de compra, control y aprobaciones, recepción, facturas de proveedores y devoluciones."),
    dict(code="control_compras", name="Control de compras", category="operaciones", status="available", core=False, depends=["compras"], perms=["purchases.approve"],
         parent="compras",
         description="Aprobaciones, límites por comprador y comparación de cotizaciones."),
    dict(code="inventarios", name="Inventarios", category="operaciones", status="available", core=False, depends=["contabilidad"], perms=["products.read"],
         description="Bodegas, kardex, costo promedio y ajustes de inventario."),
    dict(code="codigo_barras", name="Código de barras", category="operaciones", status="available", core=False, depends=["inventarios"], perms=["products.read"],
         description="Lectura y emisión de códigos de barras para productos y operaciones."),
    dict(code="lotes", name="Lotes y vencimientos", category="operaciones", status="available", core=False, depends=["inventarios"], perms=["products.read"],
         description="Trazabilidad por lote y alertas de vencimiento."),
    dict(code="logistica", name="Logística", category="operaciones", status="available", core=False, depends=["inventarios"], perms=["logistics.read"],
         description="Rutas de entrega, despachos y flota."),
    dict(code="produccion", name="Producción", category="operaciones", status="available", core=False, depends=["inventarios"], perms=["production.read"],
         description="Listas de materiales, órdenes de producción y costeo."),
    # ---------------------------------------------------------------- rrhh
    dict(code="empleados", name="Empleados", category="rrhh", status="available", core=False, depends=[], perms=["hr.read"],
         description="Expedientes, departamentos, feriados, vacaciones y permisos."),
    dict(code="nomina", name="Nómina", category="rrhh", status="available", core=False, depends=["empleados", "contabilidad"],
         perms=["payroll.read"],
         description="Planillas con INSS, INATEC e IR salarial, aguinaldo, liquidaciones, colillas, provisiones y asientos automáticos."),
    dict(code="asistencias", name="Asistencias", category="rrhh", status="available", core=False, depends=["empleados"], perms=["hr.read"],
         description="Marcaciones, horarios y horas extra."),
    dict(code="vacaciones", name="Vacaciones y permisos", category="rrhh", status="available", core=False, depends=["empleados"],
         perms=["hr.read", "leaves.request"], parent="empleados",
         description="Solicitudes, aprobaciones y saldos de vacaciones."),
    # ---------------------------------------------------------------- productividad
    dict(code="conversaciones", name="Conversaciones", category="productividad", status="available", core=False, depends=[], perms=[],
         description="Mensajería interna entre los usuarios de la empresa."),
    dict(code="calendario", name="Calendario", category="productividad", status="available", core=False, depends=[], perms=[],
         description="Agenda compartida, reuniones con participantes, recordatorios y salas de Google Meet."),
    dict(code="tableros", name="Tablero", category="productividad", status="available", core=False, depends=["contabilidad"],
         perms=["dashboard.read"], description="Tableros personalizados, gráficos e indicadores en tiempo real calculados desde la contabilidad."),
    dict(code="documentos", name="Documentos", category="productividad", status="available", core=False, depends=[],
         perms=["documents.read"],
         description="Gestor documental con carpetas, versiones y firmas."),
    # ---------------------------------------------------------------- sistema
    dict(code="auditoria", name="Auditoría", category="sistema", status="available", core=False, depends=[], perms=["audit.read"],
         description="Bitácora de cambios, accesos y operaciones sensibles."),
    dict(code="aplicaciones", name="Aplicaciones", category="sistema", status="available", core=True, depends=[], perms=["apps.manage"],
         description="Instalar, activar, desactivar y configurar los módulos de la empresa."),
    dict(code="ajustes", name="Ajustes", category="sistema", status="available", core=True, depends=[],
         perms=["settings.manage", "users.manage", "data.import", "data.export", "demo.manage"],
         description="Empresa, sucursales, usuarios y roles, importación, respaldos y datos de demostración."),
]

for _a in APPS:
    _a.setdefault("parent", None)

APP_BY_CODE = {a["code"]: a for a in APPS}
CHILDREN = {a["code"]: [b["code"] for b in APPS if b["parent"] == a["code"]] for a in APPS}
