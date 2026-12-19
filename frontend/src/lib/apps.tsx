import { useQuery } from "@tanstack/react-query";
import {
  Archive, BarChart3, Barcode, BookOpenCheck, Boxes, Building, CalendarCheck2, CalendarDays, Contact, Factory, FileText,
  Fingerprint, HandCoins, Landmark, LayoutGrid, LineChart, LucideIcon, MessagesSquare, PackageSearch, PiggyBank, Receipt,
  Settings2, ShieldCheck, ShoppingBag, ShoppingCart, Store, Target, Truck, UserRoundCog, Users, Vault, Wallet,
} from "lucide-react";
import { api } from "./api";
import { useAuth } from "./auth";

/** app: la opción solo aparece si esa aplicación (integrada) está activa y accesible. */
export type MenuItem = { label: string; path: string; perm?: string; app?: string };
export type MenuGroup = { label: string; items: MenuItem[]; app?: string };
export type AppUi = {
  icon: LucideIcon;
  from: string; // degradado del icono
  to: string;
  home?: string; // ruta inicial del entorno de trabajo
  menus?: (MenuItem | MenuGroup)[];
  owns?: string[]; // rutas adicionales que pertenecen a la app (detalle de documentos, etc.)
};

// Tesorería integrada en Contabilidad (v0.7): mismas pantallas, ahora bajo Contabilidad > Tesorería
const TREASURY: MenuItem[] = [
  { label: "Tablero de tesorería", path: "/tesoreria", perm: "bank.read" },
  { label: "Cajas y bancos", path: "/bancos", perm: "bank.read" },
  { label: "Conciliación bancaria", path: "/conciliacion", perm: "bank.read" },
  { label: "Cobros", path: "/cobros", perm: "payments.read" },
  { label: "Pagos", path: "/pagos", perm: "payments.read" },
  { label: "Cuentas por cobrar", path: "/cxc", perm: "reports.read" },
  { label: "Cuentas por pagar", path: "/cxp", perm: "reports.read" },
  { label: "Transferencias, ingresos y egresos", path: "/tesoreria/movimientos", perm: "bank.read" },
  { label: "Recibos y comprobantes", path: "/tesoreria/recibos", perm: "payments.read" },
  { label: "Notas de crédito", path: "/tesoreria/notas-credito", perm: "invoices.read" },
  { label: "Notas de débito", path: "/tesoreria/notas-debito", perm: "invoices.read" },
  { label: "Reportes de tesorería", path: "/tesoreria/reportes", perm: "bank.read" },
  { label: "Caja de resguardo", path: "/boveda", perm: "vault.read", app: "caja_resguardo" },
];
const BILLING_CUSTOMERS: MenuItem[] = [
  { label: "Facturas de venta", path: "/ventas", perm: "invoices.read" },
  { label: "Notas de crédito y débito a clientes", path: "/ventas/notas", perm: "invoices.read" },
  { label: "Cobros", path: "/cobros", perm: "payments.read" },
  { label: "Cuentas por cobrar", path: "/cxc", perm: "reports.read" },
];
const BILLING_SUPPLIERS: MenuItem[] = [
  { label: "Facturas de proveedores", path: "/compras", perm: "invoices.read" },
  { label: "Notas de crédito y débito de proveedores", path: "/compras/notas", perm: "invoices.read" },
  { label: "Pagos", path: "/pagos", perm: "payments.read" },
  { label: "Cuentas por pagar", path: "/cxp", perm: "reports.read" },
];

/** Apariencia y navegación de cada aplicación. El estado (instalada, activa, permisos) viene del servidor: GET /apps */
export const APP_UI: Record<string, AppUi> = {
  contabilidad: {
    icon: BookOpenCheck, from: "#2547ea", to: "#5b7cfa", home: "/asientos", owns: ["/asientos/", "/tesoreria/"],
    menus: [
      { label: "Asientos contables", path: "/asientos", perm: "entries.read" },
      { label: "Catálogo de cuentas", path: "/catalogo", perm: "accounts.read" },
      { label: "Tesorería", app: "tesoreria", items: TREASURY },
      { label: "Reportes", items: [
        { label: "Libro diario", path: "/reportes/diario", perm: "reports.read" },
        { label: "Libro mayor", path: "/reportes/mayor", perm: "reports.read" },
        { label: "Balanza de comprobación", path: "/reportes/balanza", perm: "reports.read" },
        { label: "Balance general", path: "/reportes/balance", perm: "reports.read" },
        { label: "Estado de resultados", path: "/reportes/resultados", perm: "reports.read" },
        { label: "Flujo de efectivo", path: "/reportes/flujo", perm: "reports.read" },
        { label: "Resumen fiscal", path: "/reportes/impuestos", perm: "reports.read" },
      ] },
      { label: "Configuración", items: [
        { label: "Impuestos y retenciones", path: "/impuestos", perm: "taxes.read" },
        { label: "IR: anticipos y anual", path: "/ir", perm: "reports.read" },
        { label: "Declaración DGI (DMI / VET)", path: "/dgi", perm: "reports.read" },
        { label: "Datos fiscales DGI", path: "/dgi/configuracion", perm: "taxes.read" },
        { label: "Monedas y tipo de cambio", path: "/monedas", perm: "entries.read" },
        { label: "Períodos y cierres", path: "/periodos", perm: "entries.read" },
        { label: "Centros de costo", path: "/centros-costo", perm: "accounts.read" },
      ] },
    ],
  },
  facturacion: {
    icon: Receipt, from: "#0d9488", to: "#2dd4bf", home: "/ventas", owns: ["/facturas/", "/devoluciones/"],
    menus: [
      { label: "Clientes", items: BILLING_CUSTOMERS },
      { label: "Proveedores", items: BILLING_SUPPLIERS },
      { label: "Devoluciones", items: [
        { label: "Devoluciones de ventas", path: "/ventas/devoluciones", perm: "invoices.read" },
        { label: "Devoluciones de compras", path: "/compras/devoluciones", perm: "invoices.read" },
      ] },
    ],
  },
  tesoreria: {
    icon: Landmark, from: "#0369a1", to: "#38bdf8", home: "/tesoreria", owns: ["/tesoreria/"],
    menus: TREASURY.map((i) => ({ ...i })),
  },
  contactos: {
    icon: Contact, from: "#c2410c", to: "#fb923c", home: "/contactos", owns: ["/contactos/"],
    menus: [
      { label: "Contactos", path: "/contactos", perm: "partners.read" },
      { label: "Clientes", path: "/clientes", perm: "partners.read" },
      { label: "Proveedores", path: "/proveedores", perm: "partners.read" },
    ],
  },
  activos: { icon: Building, from: "#4338ca", to: "#818cf8", home: "/activos", menus: [{ label: "Activos fijos", path: "/activos", perm: "assets.read" }] },
  presupuestos: {
    icon: PiggyBank, from: "#be185d", to: "#f472b6", home: "/presupuestos",
    menus: [
      { label: "Presupuestos", path: "/presupuestos", perm: "budgets.read" },
      { label: "Centros de costo", path: "/centros-costo", perm: "accounts.read" },
    ],
  },
  tableros: {
    icon: BarChart3, from: "#7c3aed", to: "#a78bfa", home: "/tableros", owns: ["/tableros/"],
    menus: [
      { label: "Mis tableros", path: "/tableros", perm: "dashboard.read" },
      { label: "Panel financiero", path: "/tablero", perm: "dashboard.read" },
    ],
  },
  calendario: { icon: CalendarDays, from: "#dc2626", to: "#f87171", home: "/calendario", menus: [{ label: "Calendario", path: "/calendario" }] },
  conversaciones: { icon: MessagesSquare, from: "#059669", to: "#34d399", home: "/conversaciones", menus: [{ label: "Mensajes", path: "/conversaciones" }] },
  auditoria: { icon: ShieldCheck, from: "#334155", to: "#64748b", home: "/auditoria", menus: [{ label: "Bitácora", path: "/auditoria", perm: "audit.read" }] },
  aplicaciones: { icon: LayoutGrid, from: "#1e2e89", to: "#3b65f5", home: "/aplicaciones", menus: [{ label: "Administrar aplicaciones", path: "/aplicaciones", perm: "apps.manage" }] },
  ajustes: {
    icon: Settings2, from: "#475569", to: "#94a3b8", home: "/empresa",
    menus: [
      { label: "Empresa y sistema", path: "/empresa", perm: "settings.manage" },
      { label: "Usuarios y roles", path: "/usuarios", perm: "users.manage" },
      { label: "Importar / exportar", path: "/importar", perm: "data.export" },
    ],
  },
  empleados: {
    icon: Users, from: "#0e7490", to: "#22d3ee", home: "/empleados",
    menus: [
      { label: "Empleados", path: "/empleados", perm: "hr.read" },
      { label: "Departamentos", path: "/departamentos", perm: "hr.read" },
      { label: "Feriados", path: "/feriados", perm: "hr.read" },
      { label: "Vacaciones y permisos", app: "vacaciones", items: [
        { label: "Solicitudes", path: "/vacaciones" },
        { label: "Pendientes de aprobación", path: "/vacaciones/pendientes", perm: "leaves.approve" },
        { label: "Aprobadas", path: "/vacaciones/aprobadas" },
        { label: "Historial", path: "/vacaciones/historial" },
        { label: "Saldos de vacaciones", path: "/vacaciones/saldos", perm: "hr.read" },
        { label: "Control de permisos", path: "/vacaciones/permisos", perm: "hr.read" },
      ] },
    ],
  },
  nomina: {
    icon: Wallet, from: "#166534", to: "#22c55e", home: "/nomina", owns: ["/nomina/"],
    menus: [
      { label: "Planillas", path: "/nomina", perm: "payroll.read" },
      { label: "Empleados", path: "/empleados", perm: "hr.read" },
      { label: "Reportes INSS y VET", path: "/nomina-reportes", perm: "payroll.read" },
      { label: "Feriados", path: "/feriados", perm: "hr.read" },
      { label: "Configuración", path: "/nomina-config", perm: "payroll.read" },
    ],
  },
  asistencias: { icon: Fingerprint, from: "#3f6212", to: "#84cc16", home: "/asistencias", menus: [{ label: "Marcaciones", path: "/asistencias", perm: "hr.read" }] },
  vacaciones: { icon: CalendarCheck2, from: "#0891b2", to: "#67e8f9", home: "/vacaciones", owns: ["/vacaciones/"],
    menus: [{ label: "Solicitudes", path: "/vacaciones" }, { label: "Pendientes", path: "/vacaciones/pendientes", perm: "leaves.approve" },
      { label: "Aprobadas", path: "/vacaciones/aprobadas" }, { label: "Historial", path: "/vacaciones/historial" },
      { label: "Saldos", path: "/vacaciones/saldos", perm: "hr.read" }, { label: "Control de permisos", path: "/vacaciones/permisos", perm: "hr.read" }] },
  finanzas: {
    icon: LineChart, from: "#1d4ed8", to: "#60a5fa", home: "/finanzas/analisis",
    menus: [
      { label: "Indicadores Financieros", path: "/finanzas/analisis", perm: "finance.read" },
      { label: "Flujo de caja proyectado", path: "/finanzas/flujo", perm: "finance.read" },
      { label: "Créditos y préstamos", path: "/finanzas/creditos", perm: "finance.read" },
      { label: "Inversiones", path: "/finanzas/inversiones", perm: "finance.read" },
    ],
  },
  ventas: {
    icon: HandCoins, from: "#15803d", to: "#4ade80", home: "/ventas/cotizaciones", owns: ["/ventas/pedido/", "/pos/", "/facturas/", "/devoluciones/"],
    menus: [
      { label: "Cotizaciones", path: "/ventas/cotizaciones", perm: "sales.read" },
      { label: "Pedidos", path: "/ventas/pedidos", perm: "sales.read" },
      { label: "Productos", path: "/inventario/productos", perm: "products.read" },
      { label: "Punto de venta", app: "pos", items: [
        { label: "Sesiones de caja", path: "/pos", perm: "pos.use" },
        { label: "Historial de ventas", path: "/pos/historial", perm: "pos.use" },
      ] },
      { label: "Facturación", app: "facturacion", items: [
        ...BILLING_CUSTOMERS,
        ...BILLING_SUPPLIERS.map((i) => ({ ...i, label: i.label === "Pagos" ? "Pagos a proveedores" : i.label })),
      ] },
      { label: "Devoluciones", path: "/ventas/devoluciones", perm: "invoices.read", app: "facturacion" },
      { label: "Análisis y comisiones", path: "/ventas/analisis", perm: "sales.read" },
    ],
  },
  compras: {
    icon: ShoppingCart, from: "#b45309", to: "#fbbf24", home: "/compras/ordenes", owns: ["/compras/orden/"],
    menus: [
      { label: "Órdenes de compra", path: "/compras/ordenes", perm: "purchases.read" },
      { label: "Sugerencias de compra", path: "/compras/reabastecer", perm: "purchases.read" },
      { label: "Control de compras", path: "/compras/aprobaciones", perm: "purchases.read", app: "control_compras" },
      { label: "Productos", path: "/inventario/productos", perm: "products.read" },
      { label: "Facturas de proveedores", path: "/compras", perm: "invoices.read", app: "facturacion" },
      { label: "Devoluciones de compras", path: "/compras/devoluciones", perm: "invoices.read", app: "facturacion" },
    ],
  },
  inventarios: {
    icon: Boxes, from: "#9a3412", to: "#f97316", home: "/inventario/existencias",
    menus: [
      { label: "Existencias", path: "/inventario/existencias", perm: "products.read" },
      { label: "Productos", path: "/inventario/productos", perm: "products.read" },
      { label: "Operaciones", items: [
        { label: "Recepciones y despachos", path: "/inventario/despachos", perm: "products.read" },
        { label: "Movimientos (kardex)", path: "/inventario/movimientos", perm: "products.read" },
      ] },
      { label: "Bodegas", path: "/inventario/bodegas", perm: "products.read" },
    ],
  },
  pos: { icon: Store, from: "#0f766e", to: "#5eead4", home: "/pos", owns: ["/pos/"], menus: [{ label: "Sesiones de caja", path: "/pos", perm: "pos.use" }, { label: "Historial de ventas", path: "/pos/historial", perm: "pos.use" }] },
  crm: { icon: Target, from: "#a21caf", to: "#e879f9", home: "/crm", menus: [{ label: "Embudo", path: "/crm", perm: "crm.read" }, { label: "Cotizaciones", path: "/ventas/cotizaciones", perm: "sales.read" }] },
  codigo_barras: { icon: Barcode, from: "#18181b", to: "#52525b", home: "/codigo-barras", menus: [{ label: "Lector y conteo", path: "/codigo-barras", perm: "products.read" }] },
  lotes: { icon: PackageSearch, from: "#854d0e", to: "#eab308", home: "/lotes", menus: [{ label: "Lotes y vencimientos", path: "/lotes", perm: "products.read" }] },
  control_compras: { icon: ShoppingBag, from: "#92400e", to: "#f59e0b", home: "/compras/aprobaciones", menus: [{ label: "Aprobaciones y políticas", path: "/compras/aprobaciones", perm: "purchases.read" }, { label: "Órdenes de compra", path: "/compras/ordenes", perm: "purchases.read" }] },
  caja_resguardo: { icon: Vault, from: "#1e3a8a", to: "#6366f1", home: "/boveda", menus: [{ label: "Bóvedas y arqueos", path: "/boveda", perm: "vault.read" }] },
  logistica: { icon: Truck, from: "#7c2d12", to: "#ea580c", home: "/logistica", menus: [{ label: "Despachos y rutas", path: "/logistica", perm: "logistics.read" }, { label: "Recepciones y despachos", path: "/inventario/despachos", perm: "products.read" }] },
  produccion: { icon: Factory, from: "#57534e", to: "#a8a29e", home: "/produccion", menus: [{ label: "Producción", path: "/produccion", perm: "production.read" }, { label: "Existencias", path: "/inventario/existencias", perm: "products.read" }] },
  documentos: { icon: FileText, from: "#2563eb", to: "#93c5fd", home: "/documentos", menus: [{ label: "Documentos", path: "/documentos", perm: "documents.read" }] },
};

export const FALLBACK_UI: AppUi = { icon: Archive, from: "#475569", to: "#94a3b8" };
export const ui = (code: string) => APP_UI[code] || FALLBACK_UI;

/** Rutas de sistema que no pertenecen a una app */
export const SYSTEM_PAGES: Record<string, { label: string; icon: LucideIcon }> = {
  "/perfil": { label: "Mi perfil", icon: UserRoundCog },
};

export type AppInfo = {
  code: string; name: string; label: string; description: string; category: string; category_name: string;
  status: "available" | "coming"; state: "active" | "inactive" | "not_installed" | "coming"; core: boolean;
  depends: string[]; dependents: string[]; perms: string[]; accessible: boolean; sequence: number; settings: Record<string, any>;
  parent?: string | null; hosted_by?: string | null; children?: string[]; via_children?: boolean;
};

/** Menús de una aplicación con las opciones de sus aplicaciones integradas (solo si están activas para el usuario). */
export function menusFor(code: string, isOn: (c: string) => boolean): (MenuItem | MenuGroup)[] {
  const ok = (x: { app?: string }) => !x.app || isOn(x.app);
  return (APP_UI[code]?.menus || []).filter(ok).map((m) => ("items" in m ? { ...m, items: m.items.filter(ok) } : m))
    .filter((m) => !("items" in m) || m.items.length > 0);
}

export const flatItems = (menus: (MenuItem | MenuGroup)[] = []): MenuItem[] =>
  menus.flatMap((m) => ("items" in m ? m.items : [m]));

export function useApps() {
  const { company } = useAuth();
  const q = useQuery({ queryKey: ["apps", company?.id], queryFn: () => api.get<{ categories: Record<string, string>; apps: AppInfo[] }>("/apps"),
    enabled: !!company, staleTime: 60_000 });
  const all = q.data?.apps || [];
  const enabled = all.filter((a) => a.status === "available" && a.state === "active" && a.accessible);
  const isOn = (code: string) => enabled.some((a) => a.code === code);
  // En el portal no se muestran las aplicaciones integradas en otra (Tesorería, Facturación, POS, Control de compras, Vacaciones)
  const portal = enabled.filter((a) => !a.hosted_by);
  return { ...q, all, enabled, portal, coming: all.filter((a) => a.status === "coming"), isOn };
}

/** Determina a qué aplicación pertenece una ruta. Si varias la comparten (p. ej. Cobros), prefiere la última abierta y,
 *  entre las demás, la aplicación principal que se muestra en el portal. */
export function appForPath(path: string, enabledCodes: string[], hosted: Record<string, string | null | undefined> = {}): string | null {
  const isOn = (c: string) => enabledCodes.includes(c);
  const owners = enabledCodes.filter((c) => {
    const u = APP_UI[c];
    if (!u) return false;
    if (u.home && path === u.home) return true;
    if (flatItems(menusFor(c, isOn)).some((i) => path === i.path)) return true;
    return (u.owns || []).some((p) => path.startsWith(p));
  });
  if (!owners.length) return null;
  const last = sessionStorage.getItem("systra.app");
  if (last && owners.includes(last) && !hosted[last]) return last;
  return owners.find((c) => !hosted[c]) || owners[0];
}

export const rememberApp = (code: string) => sessionStorage.setItem("systra.app", code);
