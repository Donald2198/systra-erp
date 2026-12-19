import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Bell, Building2, Check, ChevronDown, ClipboardList, LayoutGrid, LogOut, Menu, MessageSquare, Moon, Search, Settings, Sun, UserRound, X,
} from "lucide-react";
import { ReactNode, useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { menusFor, useApps, ui, type MenuGroup, type MenuItem } from "../lib/apps";
import { requestLeave } from "../lib/unsaved";
import { useAuth } from "../lib/auth";
import { fdatetime } from "../lib/format";
import { useCompany } from "../lib/hooks";
import AppIcon from "./AppIcon";
import type React from "react";
import CommandPalette from "./CommandPalette";

function useOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    document.addEventListener("mousedown", h);
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [open, close]);
  return ref;
}

function Pop({ button, children, width = "w-80", align = "right" }: { button: (toggle: () => void, open: boolean) => ReactNode; children: (close: () => void) => ReactNode; width?: string; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const ref = useOutside(open, close);
  const loc = useLocation();
  useEffect(close, [loc.pathname]);
  return (
    <div className="relative" ref={ref}>
      {button(() => setOpen(!open), open)}
      {open && <div className={`pop-in absolute ${align === "right" ? "right-0" : "left-0"} z-50 mt-2 ${width} max-w-[92vw] card overflow-hidden shadow-2xl`}>{children(close)}</div>}
    </div>
  );
}

const Count = ({ n, tone = "bg-rose-500" }: { n?: number; tone?: string }) =>
  n ? <span className={`absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full ${tone} px-1 text-[10px] font-semibold text-white ring-2 ring-white dark:ring-slate-900`}>{n > 99 ? "99+" : n}</span> : null;

const IconBtn = ({ onClick, label, children, active }: { onClick: () => void; label: string; children: ReactNode; active?: boolean }) => (
  <button onClick={onClick} title={label} aria-label={label}
          className={`relative flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-900/5 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-white/10 dark:hover:text-white ${active ? "bg-slate-900/5 dark:bg-white/10" : ""}`}>
    {children}
  </button>
);

export function useTheme() {
  const [dark, setDark] = useState(document.documentElement.classList.contains("dark"));
  const toggle = () => {
    const d = !dark;
    document.documentElement.classList.toggle("dark", d);
    localStorage.setItem("systra.theme", d ? "dark" : "light");
    setDark(d);
  };
  return { dark, toggle };
}

/** Enlace interno que respeta la protección de cambios sin guardar. */
function useGuardedNav() {
  const nav = useNavigate();
  return (to: string, after?: () => void) => (e: React.MouseEvent) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    requestLeave(() => { nav(to); after?.(); });
  };
}

function AppMenus({ menus, onPick }: { menus: (MenuItem | MenuGroup)[]; onPick?: () => void }) {
  const { can } = useAuth();
  const go = useGuardedNav();
  const ok = (i: MenuItem) => !i.perm || can(i.perm);
  return (
    <>
      {menus.map((m) => {
        if (!("items" in m)) {
          if (!ok(m)) return null;
          return <NavLink key={m.path} to={m.path} onClick={go(m.path, onPick)}
                          className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-1.5 text-sm transition ${isActive ? "bg-brand-600/10 font-semibold text-brand-700 dark:bg-white/10 dark:text-white" : "text-slate-600 hover:bg-slate-900/5 dark:text-slate-300 dark:hover:bg-white/10"}`}>{m.label}</NavLink>;
        }
        const items = m.items.filter(ok);
        if (!items.length) return null;
        return <MenuDropdown key={m.label} group={{ ...m, items }} onPick={onPick} />;
      })}
    </>
  );
}

function MenuDropdown({ group, onPick }: { group: MenuGroup; onPick?: () => void }) {
  const loc = useLocation();
  const go = useGuardedNav();
  const active = group.items.some((i) => loc.pathname === i.path);
  return (
    <Pop width="w-64" align="left" button={(t, open) => (
      <button onClick={t} className={`flex items-center gap-1 whitespace-nowrap rounded-lg px-3 py-1.5 text-sm transition ${active || open ? "bg-brand-600/10 font-semibold text-brand-700 dark:bg-white/10 dark:text-white" : "text-slate-600 hover:bg-slate-900/5 dark:text-slate-300 dark:hover:bg-white/10"}`}>
        {group.label}<ChevronDown size={14} className={`transition ${open ? "rotate-180" : ""}`} />
      </button>
    )}>
      {(close) => (
        <div className="max-h-[70vh] overflow-y-auto p-1.5">
          {group.items.map((i) => (
            <NavLink key={i.path} to={i.path} onClick={go(i.path, () => { close(); onPick?.(); })}
                     className={({ isActive }) => `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-brand-50 font-medium text-brand-700 dark:bg-brand-900/40 dark:text-brand-200" : "hover:bg-slate-50 dark:hover:bg-slate-800"}`}>{i.label}</NavLink>
          ))}
        </div>
      )}
    </Pop>
  );
}

function CompanyBranch() {
  const { me, company, switchCompany, branchId, branchLocked, setBranch } = useAuth();
  const c = useCompany();
  const branches: any[] = c.data?.branches?.filter((b: any) => b.active !== false) || [];
  const branch = branches.find((b) => String(b.id) === branchId);
  return (
    <Pop width="w-80" align="left" button={(t, open) => (
      <button onClick={t} className={`flex max-w-[52vw] items-center gap-2 rounded-lg px-2.5 py-1.5 text-left transition hover:bg-slate-900/5 dark:hover:bg-white/10 sm:max-w-[15rem] 2xl:max-w-xs ${open ? "bg-slate-900/5 dark:bg-white/10" : ""}`}>
        <Building2 size={17} className="shrink-0 text-brand-600 dark:text-brand-300" />
        <span className="min-w-0 leading-tight">
          <span className="block truncate text-[13px] font-semibold">{company?.name}</span>
          <span className="block truncate text-[11px] text-slate-500">{branch ? branch.name : "Todas las sucursales"}</span>
        </span>
        <ChevronDown size={14} className="shrink-0 text-slate-400" />
      </button>
    )}>
      {(close) => (
        <div className="max-h-[70vh] overflow-y-auto p-1.5">
          <p className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-widest text-slate-400">Empresa</p>
          {me?.companies.map((x) => (
            <button key={x.id} onClick={() => { close(); if (x.id !== company?.id) switchCompany(x.id); }}
                    className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
              <span className="min-w-0 flex-1"><span className="block truncate">{x.name}</span><span className="text-[11px] text-slate-500">{x.role}</span></span>
              {x.id === company?.id && <Check size={15} className="text-brand-600" />}
            </button>
          ))}
          <p className="px-3 pb-1 pt-3 text-[10px] font-semibold uppercase tracking-widest text-slate-400">Sucursal de trabajo</p>
          {(branchLocked ? branches.filter((b) => String(b.id) === branchLocked) : [{ id: "", name: "Todas las sucursales" }, ...branches]).map((b) => (
            <button key={b.id} onClick={() => { setBranch(String(b.id)); close(); }}
                    className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
              <span className="flex-1">{b.name}</span>{String(b.id) === branchId && <Check size={15} className="text-brand-600" />}
            </button>
          ))}
          <p className="px-3 pb-2 pt-1 text-[11px] text-slate-400">{branchLocked ? "Su usuario está restringido a esta sucursal. " : ""}La sucursal se propone al crear asientos y facturas, y filtra los reportes por defecto.</p>
        </div>
      )}
    </Pop>
  );
}

function Activities() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["activities"], queryFn: () => api.get<any[]>("/activities"), refetchInterval: 120_000 });
  const total = (q.data || []).reduce((s, a) => s + a.count, 0);
  return (
    <Pop width="w-96" button={(t, open) => <IconBtn onClick={t} label="Actividades pendientes" active={open}><ClipboardList size={18} /><Count n={total} tone="bg-amber-500" /></IconBtn>}>
      {(close) => (
        <>
          <p className="border-b border-slate-200 px-4 py-2.5 text-sm font-semibold dark:border-slate-800">Actividades pendientes</p>
          <div className="max-h-[60vh] overflow-y-auto">
            {!q.data?.length && <p className="p-5 text-center text-sm text-slate-400">No tiene tareas pendientes.</p>}
            {q.data?.map((a, i) => (
              <button key={i} onClick={() => { close(); nav(a.link); }} className="flex w-full items-center gap-3 border-b border-slate-100 px-4 py-2.5 text-left last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800">
                <AppIcon code={a.app} size={32} />
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{a.title}</span><span className="text-xs text-slate-500">{a.detail}</span></span>
                <span className={`badge ${a.level === "warning" ? "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"}`}>{a.count}</span>
              </button>
            ))}
          </div>
        </>
      )}
    </Pop>
  );
}

function Messages() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["messages-unread"], queryFn: () => api.get<any>("/messages/unread"), refetchInterval: 30_000 });
  return (
    <Pop width="w-96" button={(t, open) => <IconBtn onClick={t} label="Mensajes" active={open}><MessageSquare size={18} /><Count n={q.data?.total} tone="bg-emerald-600" /></IconBtn>}>
      {(close) => (
        <>
          <div className="flex items-center border-b border-slate-200 px-4 py-2.5 dark:border-slate-800"><p className="flex-1 text-sm font-semibold">Mensajes</p>
            <Link to="/conversaciones" onClick={close} className="text-xs font-medium text-brand-600 hover:underline">Abrir Conversaciones</Link></div>
          <div className="max-h-[60vh] overflow-y-auto">
            {!q.data?.latest?.length && <p className="p-5 text-center text-sm text-slate-400">No hay mensajes sin leer.</p>}
            {q.data?.latest?.map((m: any) => (
              <button key={m.id} onClick={() => { close(); nav(`/conversaciones?con=${m.sender_id}`); }} className="flex w-full gap-3 border-b border-slate-100 px-4 py-2.5 text-left last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-xs font-semibold text-white">{m.sender_name?.[0]}</span>
                <span className="min-w-0"><span className="block text-sm font-medium">{m.sender_name}</span><span className="line-clamp-2 text-xs text-slate-500">{m.body}</span></span>
              </button>
            ))}
          </div>
        </>
      )}
    </Pop>
  );
}

function Notifications() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api.get<any>("/notifications"), refetchInterval: 60_000 });
  const read = useMutation({ mutationFn: (ids?: number[]) => api.post("/notifications/read", ids ? { ids } : {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  const dot: Record<string, string> = { warning: "bg-amber-500", success: "bg-emerald-500", info: "bg-brand-500" };
  return (
    <Pop width="w-96" button={(t, open) => <IconBtn onClick={t} label="Notificaciones" active={open}><Bell size={18} /><Count n={q.data?.unread} /></IconBtn>}>
      {(close) => (
        <>
          <div className="flex items-center border-b border-slate-200 px-4 py-2.5 dark:border-slate-800"><p className="flex-1 text-sm font-semibold">Notificaciones</p>
            {!!q.data?.unread && <button onClick={() => read.mutate(undefined)} className="text-xs font-medium text-brand-600 hover:underline">Marcar todo como leído</button>}</div>
          <div className="max-h-[60vh] overflow-y-auto">
            {!q.data?.items?.length && <p className="p-5 text-center text-sm text-slate-400">Sin notificaciones.</p>}
            {q.data?.items?.map((n: any) => (
              <button key={n.id} onClick={() => { close(); if (!n.is_read) read.mutate([n.id]); if (n.link) nav(n.link); }}
                      className={`flex w-full gap-3 border-b border-slate-100 px-4 py-2.5 text-left last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800 ${n.is_read ? "opacity-60" : ""}`}>
                <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${dot[n.level] || dot.info}`} />
                <span className="min-w-0"><span className="block text-sm font-medium">{n.title}</span>{n.body && <span className="block text-xs text-slate-500">{n.body}</span>}
                  <span className="text-[11px] text-slate-400">{fdatetime(n.created_at)}</span></span>
              </button>
            ))}
          </div>
        </>
      )}
    </Pop>
  );
}

function UserMenu() {
  const { me, company, logout } = useAuth();
  const { dark, toggle } = useTheme();
  return (
    <Pop width="w-64" button={(t) => (
      <button onClick={t} className="flex items-center gap-2 rounded-lg py-1 pl-1 pr-2 transition hover:bg-slate-900/5 dark:hover:bg-white/10" aria-label="Perfil">
        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-brand-600 to-accent-500 text-xs font-semibold text-white">{me?.full_name?.[0] || "U"}</span>
        <span className="hidden max-w-[10rem] text-left leading-tight 2xl:block"><span className="block truncate text-xs font-medium">{me?.full_name}</span><span className="block text-[10px] text-slate-500">{company?.role}</span></span>
      </button>
    )}>
      {(close) => (
        <div className="p-1.5">
          <div className="px-3 py-2"><p className="text-sm font-semibold">{me?.full_name}</p><p className="truncate text-xs text-slate-500">{me?.email}</p></div>
          <Link to="/perfil" onClick={close} className="flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-800"><UserRound size={15} /> Mi perfil</Link>
          <button onClick={toggle} className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-800">{dark ? <Sun size={15} /> : <Moon size={15} />} Modo {dark ? "claro" : "oscuro"}</button>
          <div className="my-1 border-t border-slate-100 dark:border-slate-800" />
          <button onClick={logout} className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"><LogOut size={15} /> Cerrar sesión</button>
        </div>
      )}
    </Pop>
  );
}

export default function TopBar({ appCode, title }: { appCode?: string | null; title?: string }) {
  const { isOn, all } = useApps();
  const [palette, setPalette] = useState(false);
  const [mobile, setMobile] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setMobile(false), [loc.pathname]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(true); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const app = appCode ? all.find((a) => a.code === appCode) : null;
  const menus = appCode ? menusFor(appCode, isOn) : [];
  const settingsOn = isOn("ajustes");
  const inApp = !!(appCode || title);
  const home = appCode ? ui(appCode).home || "/" : "/";
  // Flecha de retroceso: vuelve a la pantalla anterior dentro del sistema; si no la hay (enlace directo, recarga),
  // vuelve a la pantalla principal del módulo y, desde ella, al portal.
  const back = () => requestLeave(() => {
    const idx = (window.history.state && window.history.state.idx) || 0;
    if (idx > 0) nav(-1);
    else nav(loc.pathname === home ? "/" : home);
  });
  const toPortal = (e: React.MouseEvent) => { e.preventDefault(); requestLeave(() => nav("/")); };
  // Dentro de una app la barra lleva menús: el buscador y el perfil se compactan para no amontonarse
  const wide = inApp ? "hidden 2xl:inline" : "hidden lg:inline";

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/75 backdrop-blur-xl dark:border-white/10 dark:bg-slate-950/70 print:hidden">
      <div className="flex h-14 items-center gap-1.5 px-2 sm:px-4">
        {inApp ? (
          <>
            <button onClick={back} title="Regresar a la pantalla anterior" aria-label="Regresar"
                    className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-900/5 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-white/10">
              <ArrowLeft size={19} />
            </button>
            <Link to="/" onClick={toPortal} title="Portal de aplicaciones" aria-label="Portal de aplicaciones"
                  className="group flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 transition hover:bg-brand-600 hover:text-white dark:text-slate-300">
              <LayoutGrid size={18} className="transition group-hover:scale-110" />
            </Link>
            <span className="mx-1 hidden h-6 w-px bg-slate-200 dark:bg-white/10 sm:block" />
          </>
        ) : (
          <Link to="/" className="mr-1 flex items-center gap-2 px-1">
            <img src="/logo.svg" className="h-8 w-8" alt="" />
            <span className="hidden leading-none sm:block"><span className="block text-[15px] font-semibold tracking-tight">SyStra <span className="text-accent-600 dark:text-accent-400">ERP</span></span>
              <span className="text-[9px] uppercase tracking-[0.25em] text-slate-400">Solutions</span></span>
          </Link>
        )}
        {app && (
          <Link to={home} onClick={(e) => { e.preventDefault(); requestLeave(() => nav(home)); }} className="pr-2" title={`Inicio de ${app.label}`}>
            <span className="whitespace-nowrap text-[15px] font-semibold">{app.label}</span>
          </Link>
        )}
        {!app && title && <span className="pr-2 text-[15px] font-semibold">{title}</span>}
        {menus.length > 0 && <nav className="hidden items-center gap-0.5 lg:flex"><AppMenus menus={menus} /></nav>}
        <button className={`flex h-9 w-9 items-center justify-center rounded-lg hover:bg-slate-900/5 dark:hover:bg-white/10 ${menus.length ? "lg:hidden" : "md:hidden"}`}
                onClick={() => setMobile(!mobile)} aria-label="Menú">
          {mobile ? <X size={19} /> : <Menu size={19} />}
        </button>
        <div className="ml-auto flex items-center gap-0.5 sm:gap-1">
          <div className="hidden md:block"><CompanyBranch /></div>
          <button onClick={() => setPalette(true)} title="Buscar aplicación (Ctrl K)" className="ml-1 hidden items-center gap-2 whitespace-nowrap rounded-lg border border-slate-200 bg-white/70 px-2.5 py-1.5 text-sm text-slate-400 transition hover:border-brand-300 hover:text-slate-600 dark:border-white/10 dark:bg-white/5 sm:flex">
            <Search size={15} /><span className={wide}>Buscar aplicación…</span><kbd className={`${wide} rounded border border-slate-200 px-1 text-[10px] dark:border-white/10`}>Ctrl K</kbd>
          </button>
          <span className="sm:hidden"><IconBtn onClick={() => setPalette(true)} label="Buscar"><Search size={18} /></IconBtn></span>
          <Activities />
          {isOn("conversaciones") && <Messages />}
          <Notifications />
          {settingsOn && <Link to="/empresa" onClick={(e) => { e.preventDefault(); requestLeave(() => nav("/empresa")); }} title="Configuración" aria-label="Configuración" className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 transition hover:bg-slate-900/5 dark:text-slate-300 dark:hover:bg-white/10"><Settings size={18} /></Link>}
          <UserMenu />
        </div>
      </div>
      {mobile && (
        <div className="pop-in flex max-h-[75vh] flex-col gap-1 overflow-y-auto border-t border-slate-200 p-2 dark:border-white/10 lg:hidden">
          <div className="md:hidden"><CompanyBranch /></div>
          <MobileMenus menus={menus} />
        </div>
      )}
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
    </header>
  );
}

function MobileMenus({ menus }: { menus: (MenuItem | MenuGroup)[] }) {
  const { can } = useAuth();
  const go = useGuardedNav();
  return (
    <div className="grid gap-0.5">
      {menus.flatMap((m) => ("items" in m ? [{ head: m.label }, ...m.items] : [m])).map((i: any, k) =>
        i.head ? <p key={k} className="px-3 pt-2 text-[10px] font-semibold uppercase tracking-widest text-slate-400">{i.head}</p>
          : (!i.perm || can(i.perm)) && <NavLink key={k} to={i.path} onClick={go(i.path)} className={({ isActive }) => `rounded-md px-3 py-2 text-sm ${isActive ? "bg-brand-50 font-medium text-brand-700 dark:bg-white/10 dark:text-white" : ""}`}>{i.label}</NavLink>)}
    </div>
  );
}
