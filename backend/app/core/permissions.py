"""Catálogo de permisos y roles predefinidos (editables desde Administración > Roles)."""

PERMISSIONS: dict[str, str] = {
    "dashboard.read": "Ver panel principal",
    "accounts.read": "Ver catálogo de cuentas",
    "accounts.write": "Crear/editar cuentas contables",
    "entries.read": "Ver asientos contables",
    "entries.write": "Crear/editar asientos en borrador",
    "entries.post": "Contabilizar (asentar) asientos",
    "entries.reverse": "Revertir/anular asientos contabilizados",
    "reports.read": "Ver reportes financieros",
    "partners.read": "Ver clientes, proveedores y empleados",
    "partners.write": "Crear/editar terceros",
    "invoices.read": "Ver facturas de venta y compra",
    "invoices.write": "Crear/editar facturas en borrador",
    "invoices.post": "Validar/anular facturas",
    "payments.read": "Ver cobros y pagos",
    "payments.write": "Registrar cobros y pagos",
    "bank.read": "Ver cajas y bancos",
    "bank.write": "Configurar cajas/bancos e importar estados de cuenta",
    "bank.reconcile": "Conciliar cuentas bancarias",
    "assets.read": "Ver activos fijos",
    "assets.write": "Registrar activos fijos",
    "assets.depreciate": "Generar depreciaciones",
    "budgets.read": "Ver presupuestos",
    "budgets.write": "Crear/editar presupuestos",
    "costcenters.write": "Administrar centros de costos",
    "taxes.read": "Ver impuestos",
    "taxes.write": "Configurar impuestos y retenciones",
    "currency.write": "Registrar tipos de cambio y diferencial cambiario",
    "periods.manage": "Cerrar períodos y ejercicios",
    "periods.reopen": "Reabrir períodos cerrados",
    "attachments.write": "Adjuntar/eliminar documentos",
    "data.import": "Importar datos desde Excel",
    "data.export": "Exportar datos a Excel",
    "audit.read": "Ver bitácora de auditoría",
    "users.manage": "Administrar usuarios y roles",
    "settings.manage": "Configurar empresa, sucursales y respaldos",
    "demo.manage": "Cargar/eliminar datos de demostración",
    "apps.manage": "Instalar, activar, desactivar y configurar aplicaciones",
    "hr.read": "Ver empleados, asistencias y ausencias",
    "hr.write": "Crear/editar empleados y departamentos",
    "attendance.write": "Registrar asistencias y marcaciones",
    "leaves.request": "Solicitar vacaciones y permisos",
    "leaves.approve": "Aprobar o rechazar vacaciones y permisos",
    "payroll.read": "Ver planillas, colillas y salarios",
    "payroll.write": "Elaborar y calcular planillas",
    "payroll.post": "Contabilizar, pagar y anular planillas",
    "finance.read": "Ver análisis financiero, flujo proyectado, créditos e inversiones",
    "finance.write": "Registrar créditos, inversiones y partidas del flujo proyectado",
    "vault.read": "Ver cajas de resguardo (bóvedas) y arqueos",
    "vault.write": "Registrar ingresos y retiros de bóveda",
    "vault.count": "Realizar arqueos de bóveda",
    "vault.approve": "Aprobar arqueos y contabilizar faltantes/sobrantes",
    "documents.read": "Ver el gestor documental",
    "documents.write": "Crear carpetas, subir documentos y versiones, solicitar firmas",
    # Operaciones (ventas, compras, inventarios, producción, logística)
    "products.read": "Ver productos, existencias, kardex y lotes",
    "products.write": "Crear/editar productos, bodegas y códigos de barras",
    "stock.write": "Registrar ajustes, traslados e inventario inicial",
    "sales.read": "Ver cotizaciones y pedidos de venta",
    "sales.write": "Crear/editar cotizaciones",
    "sales.confirm": "Confirmar, despachar y facturar pedidos de venta",
    "sales.credit_override": "Autorizar pedidos que exceden el límite de crédito",
    "crm.read": "Ver oportunidades del CRM",
    "crm.write": "Gestionar oportunidades del CRM",
    "pos.use": "Vender en el punto de venta y abrir/cerrar caja",
    "pos.credit": "Autorizar ventas a crédito en el punto de venta",
    "pos.discount": "Autorizar descuentos mayores al límite del punto de venta",
    "returns.write": "Registrar devoluciones de ventas y compras (y autorizarlas en el punto de venta)",
    "purchases.read": "Ver órdenes de compra",
    "purchases.write": "Crear órdenes de compra, recibir y facturar",
    "purchases.approve": "Aprobar o rechazar órdenes de compra",
    "logistics.read": "Ver despachos, rutas y flota",
    "logistics.write": "Planificar rutas y confirmar entregas",
    "production.read": "Ver listas de materiales y órdenes de producción",
    "production.write": "Gestionar listas de materiales y producir",
}

# Permisos agregados en v0.5 (RR. HH.): se incorporan una sola vez a los roles del sistema existentes
HR_PERMISSIONS = ["hr.read", "hr.write", "attendance.write", "leaves.request", "leaves.approve", "payroll.read", "payroll.write", "payroll.post"]

# Permisos agregados en v0.5 (Finanzas, Caja de resguardo, Documentos): se incorporan una sola vez a los roles de sistema ya existentes
NEW_IN_V05 = ["finance.read", "finance.write", "vault.read", "vault.write", "vault.count", "vault.approve",
              "documents.read", "documents.write"]

# Permisos agregados en v0.7 (POS, devoluciones): se incorporan una sola vez a los roles de sistema ya existentes
NEW_IN_V07 = ["pos.credit", "pos.discount", "returns.write"]

OPS_PERMISSIONS = [p for p in PERMISSIONS if p.split(".")[0] in
                   ("products", "stock", "sales", "crm", "pos", "purchases", "logistics", "production")]

_READ = [p for p in PERMISSIONS if p.endswith(".read")]
_ALL = list(PERMISSIONS)

DEFAULT_ROLES: dict[str, dict] = {
    "superadmin": {"name": "Superadministrador", "description": "Acceso total al sistema", "permissions": _ALL},
    "gerente_general": {
        "name": "Gerente general",
        "description": "Consulta total, aprobación de documentos y cierres",
        "permissions": _READ + ["entries.post", "invoices.post", "periods.manage", "data.export", "audit.read", "budgets.write",
                          "leaves.request", "leaves.approve", "payroll.post", "vault.approve", "documents.write"],
    },
    "gerente_financiero": {
        "name": "Gerente financiero",
        "description": "Gestión financiera completa, cierres y reapertura de períodos",
        "permissions": [p for p in _ALL if p not in ("users.manage", "demo.manage")],
    },
    "contador": {
        "name": "Contador",
        "description": "Operación contable completa, sin reabrir períodos ni administrar usuarios",
        "permissions": [p for p in _ALL if p not in ("users.manage", "demo.manage", "periods.reopen", "settings.manage", "apps.manage")],
    },
    "auxiliar_contable": {
        "name": "Auxiliar contable",
        "description": "Registra borradores; no contabiliza ni cierra",
        "permissions": _READ + ["entries.write", "partners.write", "invoices.write", "payments.write", "attachments.write", "data.export",
                                "hr.write", "attendance.write", "leaves.request", "payroll.write", "documents.write", "vault.write", "vault.count"],
    },
    "contralor": {
        "name": "Contralor",
        "description": "Supervisión, revisión y reversión de operaciones",
        "permissions": _READ + ["entries.reverse", "audit.read", "data.export", "periods.manage"],
    },
    "auditor": {
        "name": "Auditor",
        "description": "Solo lectura con acceso a bitácora y exportaciones",
        "permissions": _READ + ["audit.read", "data.export"],
    },
    "cajero": {
        "name": "Cajero",
        "description": "Cobros y pagos en caja/banco",
        "permissions": ["dashboard.read", "partners.read", "invoices.read", "payments.read", "payments.write", "bank.read", "attachments.write",
                        "leaves.request", "vault.read", "vault.write", "vault.count", "documents.read"],
    },
    "consulta": {
        "name": "Usuario de consulta",
        "description": "Solo consulta de panel y reportes",
        "permissions": ["dashboard.read", "reports.read", "accounts.read", "documents.read"],
    },
}

# Permisos de operaciones para roles que no son administradores
DEFAULT_ROLES["gerente_general"]["permissions"] += ["sales.confirm", "sales.credit_override", "purchases.approve", "pos.credit",
                                                   "pos.discount", "returns.write"]
DEFAULT_ROLES["auxiliar_contable"]["permissions"] += ["sales.write", "purchases.write", "crm.write", "returns.write"]
DEFAULT_ROLES["cajero"]["permissions"] += ["pos.use", "products.read", "sales.read"]
DEFAULT_ROLES["consulta"]["permissions"] += ["products.read", "sales.read", "purchases.read"]
