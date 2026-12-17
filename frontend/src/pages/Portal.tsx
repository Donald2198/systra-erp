import { Info, Search, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import AppIcon from "../components/AppIcon";
import { DemoBanner } from "../components/Shell";
import TopBar from "../components/TopBar";
import { Modal, Spinner } from "../components/ui";
import { AppInfo, rememberApp, ui, useApps } from "../lib/apps";
import { useAuth } from "../lib/auth";

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Buenos días" : h < 18 ? "Buenas tardes" : "Buenas noches";
}

function Tile({ app, onOpen, index, launching, soon }: { app: AppInfo; onOpen: () => void; index: number; launching: boolean; soon?: boolean }) {
  return (
    <button onClick={onOpen} style={{ animationDelay: `${Math.min(index, 30) * 22}ms` }}
            className={`tile-in group relative flex w-full flex-col items-center gap-2.5 rounded-2xl p-3 outline-none transition duration-200 focus-visible:ring-2 focus-visible:ring-brand-500 ${launching ? "launch" : ""} ${soon ? "" : "hover:-translate-y-1"}`}>
      <span className={`transition duration-200 ${soon ? "" : "group-hover:scale-[1.06] group-active:scale-95"}`}><AppIcon code={app.code} size={68} muted={soon} /></span>
      <span className={`line-clamp-2 text-center text-[13px] font-medium leading-tight ${soon ? "text-slate-400 dark:text-slate-500" : "text-slate-700 dark:text-slate-200"}`}>{app.label}</span>
      {soon && <span className="absolute right-2 top-1 rounded-full bg-slate-200/80 px-1.5 py-px text-[9px] font-semibold uppercase tracking-wide text-slate-500 dark:bg-slate-800 dark:text-slate-400">Pronto</span>}
    </button>
  );
}

export default function Portal() {
  const { me, company, can } = useAuth();
  const { enabled, coming, all, isLoading } = useApps();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [launching, setLaunching] = useState<string | null>(null);
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [showSoon, setShowSoon] = useState(localStorage.getItem("systra.soon") !== "0");

  const t = norm(q.trim());
  const match = (a: AppInfo) => !t || norm(`${a.label} ${a.name} ${a.description} ${a.category_name}`).includes(t);
  const apps = useMemo(() => enabled.filter(match), [enabled, t]); // eslint-disable-line
  const soon = useMemo(() => coming.filter(match), [coming, t]); // eslint-disable-line
  const inactive = all.filter((a) => a.status === "available" && a.state !== "active").length;

  const open = (a: AppInfo) => {
    rememberApp(a.code);
    setLaunching(a.code);
    setTimeout(() => nav(ui(a.code).home || "/"), 230);
  };

  return (
    <div className="portal-bg relative min-h-screen overflow-hidden">
      <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
        <div className="absolute -left-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-brand-500/15 blur-3xl dark:bg-brand-600/20" />
        <div className="absolute -right-32 top-1/3 h-[28rem] w-[28rem] rounded-full bg-accent-400/15 blur-3xl dark:bg-accent-500/10" />
        <svg className="absolute inset-0 h-full w-full opacity-[0.35] dark:opacity-[0.12]"><defs><pattern id="dots" width="26" height="26" patternUnits="userSpaceOnUse"><circle cx="1.2" cy="1.2" r="1.2" className="fill-slate-300 dark:fill-slate-600" /></pattern></defs><rect width="100%" height="100%" fill="url(#dots)" /></svg>
      </div>
      <div className="relative">
        <TopBar />
        <DemoBanner />
        <main className={`mx-auto max-w-5xl px-4 pb-16 pt-8 transition duration-200 sm:pt-12 ${launching ? "scale-[1.02] opacity-0" : ""}`}>
          <div className="page-in text-center">
            <p className="text-sm text-slate-500 dark:text-slate-400">{greeting()}, {me?.full_name?.split(" ")[0]}</p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">{company?.name}</h1>
            <label className="mx-auto mt-6 flex max-w-md items-center gap-2.5 rounded-2xl border border-slate-200 bg-white/80 px-4 shadow-sm backdrop-blur transition focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-500/10 dark:border-white/10 dark:bg-white/5">
              <Search size={17} className="text-slate-400" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar aplicación" aria-label="Buscar aplicación"
                     className="h-11 flex-1 bg-transparent text-sm outline-none"
                     onKeyDown={(e) => { if (e.key === "Enter" && apps[0]) open(apps[0]); }} />
            </label>
          </div>

          {isLoading ? <Spinner /> : (
            <>
              <section className="mt-10 grid grid-cols-3 gap-x-2 gap-y-4 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6">
                {apps.map((a, i) => <Tile key={a.code} app={a} index={i} launching={launching === a.code} onOpen={() => open(a)} />)}
              </section>
              {!apps.length && !soon.length && <p className="mt-10 text-center text-sm text-slate-500">{t ? `Ninguna aplicación coincide con «${q}».` : "Su rol no tiene aplicaciones asignadas en esta empresa."}</p>}

              {soon.length > 0 && (
                <section className="mt-12">
                  <div className="mb-3 flex items-center gap-3">
                    <span className="h-px flex-1 bg-slate-200 dark:bg-white/10" />
                    <button onClick={() => { localStorage.setItem("systra.soon", showSoon ? "0" : "1"); setShowSoon(!showSoon); }}
                            className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-widest text-slate-400 hover:text-slate-600">
                      <Sparkles size={13} /> Próximos módulos ({soon.length}) · {showSoon ? "ocultar" : "mostrar"}
                    </button>
                    <span className="h-px flex-1 bg-slate-200 dark:bg-white/10" />
                  </div>
                  {showSoon && <div className="grid grid-cols-3 gap-x-2 gap-y-4 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6">
                    {soon.map((a, i) => <Tile key={a.code} app={a} index={apps.length + i} launching={false} soon onOpen={() => setInfo(a)} />)}
                  </div>}
                </section>
              )}
              {inactive > 0 && can("apps.manage") && (
                <p className="mt-10 text-center text-xs text-slate-400">
                  {inactive} aplicación(es) disponibles no están activas. <button onClick={() => nav("/aplicaciones")} className="font-medium text-brand-600 hover:underline">Administrar aplicaciones</button>
                </p>
              )}
            </>
          )}
        </main>
      </div>

      <Modal open={!!info} onClose={() => setInfo(null)} title={info?.label || ""}>
        {info && (
          <div className="flex gap-4">
            <AppIcon code={info.code} size={56} />
            <div className="text-sm">
              <p>{info.description}</p>
              <p className="mt-3 flex items-start gap-2 rounded-lg bg-amber-50 p-3 text-amber-800 dark:bg-amber-900/30 dark:text-amber-200">
                <Info size={16} className="mt-0.5 shrink-0" /> Este módulo está en el plan de desarrollo de SyStra y todavía no se puede instalar. No contiene funciones activas.
              </p>
              <p className="mt-2 text-xs text-slate-500">Categoría: {info.category_name}</p>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
