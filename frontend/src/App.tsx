import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import IncomeTax from "./pages/IncomeTax";
import InvoicePrint from "./pages/InvoicePrint";
import Shell from "./components/Shell";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import Accounts from "./pages/Accounts";
import { Audit, CompanySettings, Currency, ImportExport, Periods, Taxes, Users } from "./pages/Admin";
import Aging from "./pages/Aging";
import Assets from "./pages/Assets";
import { BanksPage, Reconciliation } from "./pages/Banks";
import { Budgets, CostCenters } from "./pages/Budgets";
import Dashboard from "./pages/Dashboard";
import { EntriesList, EntryForm } from "./pages/Entries";
import { InvoiceForm, InvoiceList } from "./pages/Invoices";
import Login from "./pages/Login";
import Partners from "./pages/Partners";
import Portal from "./pages/Portal";
import AppsAdmin from "./pages/AppsAdmin";
import Conversations from "./pages/Conversations";
import CalendarPage from "./pages/Calendar";
import { CashForecast, FinanceAnalysis, Instruments } from "./pages/Finance";
import VaultPage from "./pages/Vault";
import DocumentsPage from "./pages/Documents";
import { DgiMonthly, DgiSettings } from "./pages/Dgi";
import { Moves, Pickings, Products, Stock, Warehouses } from "./pages/ops/Inventory";
import { OrderForm, OrderList, OrderPrint, Reorder, SalesReports } from "./pages/ops/Orders";
import Crm from "./pages/ops/Crm";
import { PosHistory, PosScreen, PosSessions } from "./pages/ops/Pos";
import Contacts, { ContactDossier } from "./pages/Contacts";
import { ReturnsList, ReturnView } from "./pages/Returns";
import { Receipts, ReceiptPrint, TreasuryDashboard, TreasuryMoves, TreasuryReports } from "./pages/Treasury";
import { BarcodeLabels, BarcodePage, Logistics, Lots, Production, PurchaseControl } from "./pages/ops/Operations";
import Profile from "./pages/Profile";
import { DashboardsList, DashboardView } from "./pages/Dashboards";
import { Outlet } from "react-router-dom";
import Payments from "./pages/Payments";
import { AttendancePage, DepartmentsPage, EmployeesPage, HolidaysPage, LeavesPage, PayrollReportsPage, PayrollRunView, PayrollRuns, PayrollSettings, PayslipPrint } from "./pages/HR";
import { BalanceSheet, CashFlow, GeneralLedger, IncomeStatement, JournalBook, TaxSummary, TrialBalance } from "./pages/Reports";

/** Vuelve a montar el formulario al pasar de una factura a otra o a una nota nueva (evita mezclar datos). */
function InvoiceFormKeyed() {
  const loc = useLocation();
  return <InvoiceForm key={loc.pathname + loc.search} />;
}

function Protected() {
  const { me, loading, company } = useAuth();
  if (loading) return <Spinner />;
  if (!me) return <Navigate to="/login" />;
  if (!company) return <div className="p-10 text-center">Su usuario no tiene empresas asignadas. Contacte al administrador.</div>;
  return <Outlet />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected />}>
        <Route index element={<Portal />} />
        <Route path="facturas/:id/imprimir" element={<InvoicePrint />} />
        <Route path="nomina/colilla/:id" element={<PayslipPrint />} />
        <Route path="ventas/pedido/:id/imprimir" element={<OrderPrint kind="sale" />} />
        <Route path="compras/orden/:id/imprimir" element={<OrderPrint kind="purchase" />} />
        <Route path="codigo-barras/etiquetas" element={<BarcodeLabels />} />
        <Route path="tesoreria/recibos/:model/:id" element={<ReceiptPrint />} />
        <Route element={<Shell />}>
        <Route path="tablero" element={<Dashboard />} />
        <Route path="tableros" element={<DashboardsList />} />
        <Route path="tableros/:id" element={<DashboardView />} />
        <Route path="conversaciones" element={<Conversations />} />
        <Route path="calendario" element={<CalendarPage />} />
        <Route path="finanzas" element={<FinanceAnalysis />} />
        <Route path="finanzas/analisis" element={<FinanceAnalysis />} />
        <Route path="finanzas/flujo" element={<CashForecast />} />
        <Route path="finanzas/creditos" element={<Instruments group="credit" />} />
        <Route path="finanzas/inversiones" element={<Instruments group="investment" />} />
        <Route path="boveda" element={<VaultPage />} />
        <Route path="documentos" element={<DocumentsPage />} />
        <Route path="dgi" element={<DgiMonthly />} />
        <Route path="dgi/configuracion" element={<DgiSettings />} />
        <Route path="inventario/productos" element={<Products />} />
        <Route path="inventario/existencias" element={<Stock />} />
        <Route path="inventario/movimientos" element={<Moves />} />
        <Route path="inventario/bodegas" element={<Warehouses />} />
        <Route path="inventario/despachos" element={<Pickings />} />
        <Route path="ventas/cotizaciones" element={<OrderList kind="sale" quotations />} />
        <Route path="ventas/pedidos" element={<OrderList kind="sale" quotations={false} />} />
        <Route path="ventas/pedido/:id" element={<OrderForm key="sale" kind="sale" />} />
        <Route path="ventas/analisis" element={<SalesReports />} />
        <Route path="crm" element={<Crm />} />
        <Route path="pos" element={<PosSessions />} />
        <Route path="pos/historial" element={<PosHistory />} />
        <Route path="pos/:id" element={<PosScreen />} />
        <Route path="compras/ordenes" element={<OrderList kind="purchase" />} />
        <Route path="compras/orden/:id" element={<OrderForm key="purchase" kind="purchase" />} />
        <Route path="compras/reabastecer" element={<Reorder />} />
        <Route path="compras/aprobaciones" element={<PurchaseControl />} />
        <Route path="lotes" element={<Lots />} />
        <Route path="codigo-barras" element={<BarcodePage />} />
        <Route path="logistica" element={<Logistics />} />
        <Route path="produccion" element={<Production />} />
        <Route path="aplicaciones" element={<AppsAdmin />} />
        <Route path="perfil" element={<Profile />} />
        <Route path="catalogo" element={<Accounts />} />
        <Route path="asientos" element={<EntriesList />} />
        <Route path="asientos/:id" element={<EntryForm />} />
        <Route path="contactos" element={<Contacts />} />
        <Route path="contactos/:id" element={<ContactDossier />} />
        <Route path="clientes" element={<Partners key="c" role="customer" />} />
        <Route path="proveedores" element={<Partners key="s" role="supplier" />} />
        <Route path="ventas" element={<InvoiceList key="v" kind="sale" types="out_invoice" />} />
        <Route path="compras" element={<InvoiceList key="c" kind="purchase" types="in_invoice" />} />
        <Route path="ventas/notas" element={<InvoiceList key="vn" kind="sale" types="out_refund,out_debit" title="Notas de crédito y débito a clientes" subtitle="Ajustes a facturas de venta: descuentos, errores, devoluciones y cargos adicionales" />} />
        <Route path="compras/notas" element={<InvoiceList key="cn" kind="purchase" types="in_refund,in_debit" title="Notas de crédito y débito de proveedores" subtitle="Notas recibidas de proveedores que ajustan sus facturas" />} />
        <Route path="ventas/devoluciones" element={<ReturnsList key="dv" kind="sale" />} />
        <Route path="compras/devoluciones" element={<ReturnsList key="dc" kind="purchase" />} />
        <Route path="devoluciones/:id" element={<ReturnView />} />
        <Route path="tesoreria" element={<TreasuryDashboard />} />
        <Route path="tesoreria/movimientos" element={<TreasuryMoves />} />
        <Route path="tesoreria/recibos" element={<Receipts />} />
        <Route path="tesoreria/reportes" element={<TreasuryReports />} />
        <Route path="tesoreria/notas-credito" element={<InvoiceList key="tnc" kind="all" types="out_refund,in_refund" title="Notas de crédito" subtitle="Emitidas a clientes y recibidas de proveedores: saldos por aplicar o reembolsar" />} />
        <Route path="tesoreria/notas-debito" element={<InvoiceList key="tnd" kind="all" types="out_debit,in_debit" title="Notas de débito" subtitle="Cargos adicionales a clientes y de proveedores" />} />
        <Route path="facturas/:id" element={<InvoiceFormKeyed />} />
        <Route path="cobros" element={<Payments type="inbound" />} />
        <Route path="pagos" element={<Payments type="outbound" />} />
        <Route path="cxc" element={<Aging kind="receivable" />} />
        <Route path="cxp" element={<Aging kind="payable" />} />
        <Route path="bancos" element={<BanksPage />} />
        <Route path="conciliacion" element={<Reconciliation />} />
        <Route path="activos" element={<Assets />} />
        <Route path="presupuestos" element={<Budgets />} />
        <Route path="centros-costo" element={<CostCenters />} />
        <Route path="reportes/diario" element={<JournalBook />} />
        <Route path="reportes/mayor" element={<GeneralLedger />} />
        <Route path="reportes/balanza" element={<TrialBalance />} />
        <Route path="reportes/balance" element={<BalanceSheet />} />
        <Route path="reportes/resultados" element={<IncomeStatement />} />
        <Route path="reportes/flujo" element={<CashFlow />} />
        <Route path="reportes/impuestos" element={<TaxSummary />} />
        <Route path="impuestos" element={<Taxes />} />
        <Route path="ir" element={<IncomeTax />} />
        <Route path="monedas" element={<Currency />} />
        <Route path="periodos" element={<Periods />} />
        <Route path="usuarios" element={<Users />} />
        <Route path="auditoria" element={<Audit />} />
        <Route path="importar" element={<ImportExport />} />
        <Route path="empresa" element={<CompanySettings />} />
        <Route path="empleados" element={<EmployeesPage />} />
        <Route path="departamentos" element={<DepartmentsPage />} />
        <Route path="nomina" element={<PayrollRuns />} />
        <Route path="nomina/:id" element={<PayrollRunView />} />
        <Route path="nomina-config" element={<PayrollSettings />} />
        <Route path="nomina-reportes" element={<PayrollReportsPage />} />
        <Route path="feriados" element={<HolidaysPage />} />
        <Route path="asistencias" element={<AttendancePage />} />
        <Route path="vacaciones" element={<LeavesPage key="r" view="requests" />} />
        <Route path="vacaciones/pendientes" element={<LeavesPage key="p" view="pending" />} />
        <Route path="vacaciones/aprobadas" element={<LeavesPage key="a" view="approved" />} />
        <Route path="vacaciones/historial" element={<LeavesPage key="h" view="history" />} />
        <Route path="vacaciones/saldos" element={<LeavesPage key="s" view="balances" />} />
        <Route path="vacaciones/permisos" element={<LeavesPage key="pm" view="permissions" />} />
        <Route path="*" element={<Navigate to="/" />} />
        </Route>
      </Route>
    </Routes>
  );
}
