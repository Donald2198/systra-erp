import { Navigate, Route, Routes } from "react-router-dom";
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
import { PosScreen, PosSessions } from "./pages/ops/Pos";
import { BarcodeLabels, BarcodePage, Logistics, Lots, Production, PurchaseControl } from "./pages/ops/Operations";
import Profile from "./pages/Profile";
import { DashboardsList, DashboardView } from "./pages/Dashboards";
import { Outlet } from "react-router-dom";
import Payments from "./pages/Payments";
import { AttendancePage, DepartmentsPage, EmployeesPage, HolidaysPage, LeavesPage, PayrollReportsPage, PayrollRunView, PayrollRuns, PayrollSettings, PayslipPrint } from "./pages/HR";
import { BalanceSheet, CashFlow, GeneralLedger, IncomeStatement, JournalBook, TaxSummary, TrialBalance } from "./pages/Reports";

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
        <Route path="clientes" element={<Partners role="customer" />} />
        <Route path="proveedores" element={<Partners role="supplier" />} />
        <Route path="ventas" element={<InvoiceList kind="sale" />} />
        <Route path="compras" element={<InvoiceList kind="purchase" />} />
        <Route path="facturas/:id" element={<InvoiceForm />} />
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
        <Route path="vacaciones" element={<LeavesPage />} />
        <Route path="*" element={<Navigate to="/" />} />
        </Route>
      </Route>
    </Routes>
  );
}
