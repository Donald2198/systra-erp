import { LayoutGrid, Lock } from "lucide-react";
import { useEffect } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { appForPath, flatItems, menusFor, rememberApp, SYSTEM_PAGES, useApps } from "../lib/apps";
import { LeaveGuard } from "../lib/unsaved";
import { useAuth } from "../lib/auth";
import { Spinner } from "./ui";
import TopBar from "./TopBar";
import { CalendarAlerts } from "../pages/Calendar";

export function DemoBanner() {
  const { company } = useAuth();
  if (!company?.is_demo) return null;
  return <div className="bg-amber-50/90 px-4 py-1 text-center text-xs text-amber-800 dark:bg-amber-900/30 dark:text-amber-200 print:hidden">
    Está trabajando en una <b>empresa ficticia de demostración</b>. Los datos DEMO pueden eliminarse desde Ajustes.</div>;
}

/** Entorno de trabajo de una aplicación: barra superior con los menús propios de la app y botón de regreso al portal. */
export default function Shell() {
  const loc = useLocation();
  const { enabled, isLoading, isOn } = useApps();
  const code = appForPath(loc.pathname, enabled.map((a) => a.code), Object.fromEntries(enabled.map((a) => [a.code, a.hosted_by])));
  const system = SYSTEM_PAGES[loc.pathname];
  const { can } = useAuth();
  // permiso requerido por la pantalla según el menú de su aplicación
  const item = code ? flatItems(menusFor(code, isOn)).find((i) => i.path === loc.pathname) : undefined;
  const allowed = !item?.perm || can(item.perm);
  useEffect(() => { if (code) rememberApp(code); }, [code]);

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      <TopBar appCode={code} title={system?.label} />
      <DemoBanner />
      {isOn("calendario") && <CalendarAlerts />}
      <LeaveGuard />
      <main key={code || loc.pathname} className="page-in mx-auto max-w-[1600px] p-3 sm:p-6">
        {isLoading ? <Spinner /> : (code || system) && allowed ? <Outlet /> : (
          <div className="mx-auto mt-16 max-w-md card p-8 text-center">
            <Lock className="mx-auto mb-3 text-slate-400" />
            <p className="font-semibold">Esta pantalla no está disponible</p>
            <p className="mt-1 text-sm text-slate-500">La aplicación a la que pertenece no está activa en esta empresa o su rol no tiene acceso.</p>
            <Link to="/" className="btn-primary mt-5"><LayoutGrid size={15} /> Ir al portal</Link>
          </div>
        )}
      </main>
    </div>
  );
}
