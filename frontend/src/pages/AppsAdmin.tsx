import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleSlash, Download, LayoutGrid, Lock, Power, Settings2, Sparkles } from "lucide-react";
import { useState } from "react";
import AppIcon from "../components/AppIcon";
import { Confirm, Field, Modal, PageHeader, Spinner, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { AppInfo, useApps } from "../lib/apps";
import { useAction } from "../lib/hooks";

const STATE: Record<string, [string, string]> = {
  active: ["Activa", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
  inactive: ["Desactivada", "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-300"],
  not_installed: ["No instalada", "bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300"],
  coming: ["En desarrollo", "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200"],
};

/** Administrador de aplicaciones de la empresa: instalar, activar, desactivar y configurar módulos. */
export default function AppsAdmin() {
  const { all, isLoading, data } = useApps();
  const qc = useQueryClient();
  const [tab, setTab] = useState("all");
  const [cfg, setCfg] = useState<{ app: AppInfo; label: string; sequence: number } | null>(null);
  const [off, setOff] = useState<AppInfo | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["apps"] }); qc.invalidateQueries({ queryKey: ["activities"] }); };
  const install = useAction((code: string) => api.post(`/apps/${code}/install`), {
    ok: (r) => (r.activated?.length ? `Activadas: ${r.activated.map((c: string) => all.find((a) => a.code === c)?.name || c).join(", ")}` : "La aplicación ya estaba activa"),
    onDone: refresh });
  const deactivate = useAction((code: string) => api.post(`/apps/${code}/deactivate`), { ok: "Aplicación desactivada. Sus datos se conservan.", onDone: () => { setOff(null); refresh(); } });
  const save = useAction((c: { code: string; label: string; sequence: number }) => api.put(`/apps/${c.code}`, { label: c.label, sequence: c.sequence }),
    { ok: "Configuración guardada", onDone: () => { setCfg(null); refresh(); } });

  if (isLoading) return <Spinner />;
  const counts = { active: all.filter((a) => a.state === "active").length, coming: all.filter((a) => a.state === "coming").length };
  const shown = all.filter((a) => tab === "all" || (tab === "installed" ? a.state === "active" || a.state === "inactive" : tab === "available" ? a.state === "not_installed" || a.state === "inactive" : a.state === "coming"));
  const byCat = Object.entries(data?.categories || {}).map(([k, name]) => ({ name, apps: shown.filter((a) => a.category === k) })).filter((g) => g.apps.length);
  const nameOf = (c: string) => all.find((a) => a.code === c)?.name || c;

  return (
    <div>
      <PageHeader icon={<LayoutGrid size={20} />} title="Aplicaciones" subtitle={`${counts.active} activas en esta empresa · ${counts.coming} en desarrollo`} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "all", label: "Todas" }, { key: "installed", label: "Instaladas" }, { key: "available", label: "Disponibles para activar" }, { key: "coming", label: "Próximos módulos" }]} />
      {byCat.map((g) => (
        <section key={g.name} className="mt-5">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-500">{g.name}</h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {g.apps.map((a) => {
              const [label, cls] = STATE[a.state];
              return (
                <div key={a.code} className="card flex flex-col p-4">
                  <div className="flex gap-3">
                    <AppIcon code={a.code} size={48} muted={a.state === "coming" || a.state === "inactive"} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-semibold">{a.label}</p>
                        <span className={`badge ${cls}`}>{label}</span>
                        {a.core && <span className="badge bg-brand-50 text-brand-700 dark:bg-brand-900/40 dark:text-brand-200"><Lock size={10} className="mr-1" />Núcleo</span>}
                      </div>
                      {a.label !== a.name && <p className="text-xs text-slate-400">Nombre original: {a.name}</p>}
                      <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{a.description}</p>
                      {a.depends.length > 0 && <p className="mt-1.5 text-xs text-slate-500">Requiere: {a.depends.map(nameOf).join(", ")}</p>}
                    </div>
                  </div>
                  <div className="mt-auto flex flex-wrap justify-end gap-2 pt-4">
                    {a.state === "coming" && <span className="flex items-center gap-1.5 text-xs text-slate-400"><Sparkles size={13} /> Aún no se puede instalar</span>}
                    {a.state === "not_installed" && <button className="btn-primary btn-sm" disabled={install.isPending} onClick={() => install.mutate(a.code)}><Download size={14} /> Instalar</button>}
                    {a.state === "inactive" && <button className="btn-primary btn-sm" disabled={install.isPending} onClick={() => install.mutate(a.code)}><Power size={14} /> Activar</button>}
                    {(a.state === "active" || a.state === "inactive") && (
                      <button className="btn-secondary btn-sm" onClick={() => setCfg({ app: a, label: a.label, sequence: a.sequence })}><Settings2 size={14} /> Configurar</button>
                    )}
                    {a.state === "active" && !a.core && <button className="btn-secondary btn-sm text-rose-600" onClick={() => setOff(a)}><CircleSlash size={14} /> Desactivar</button>}
                    {a.state === "active" && a.core && <span className="flex items-center gap-1 text-xs text-emerald-600"><CheckCircle2 size={13} /> Siempre activa</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ))}

      <Modal open={!!cfg} onClose={() => setCfg(null)} title={`Configurar ${cfg?.app.name}`} size="sm"
             footer={<><button className="btn-secondary" onClick={() => setCfg(null)}>Cancelar</button>
               <button className="btn-primary" disabled={save.isPending} onClick={() => cfg && save.mutate({ code: cfg.app.code, label: cfg.label, sequence: cfg.sequence })}>Guardar</button></>}>
        {cfg && (
          <div className="grid gap-3">
            <Field label="Nombre visible en el portal" hint="Déjelo vacío para usar el nombre original">
              <input className="input" maxLength={40} value={cfg.label} onChange={(e) => setCfg({ ...cfg, label: e.target.value })} />
            </Field>
            <Field label="Orden en el portal" hint="Número menor = aparece primero">
              <input type="number" className="input" value={cfg.sequence} onChange={(e) => setCfg({ ...cfg, sequence: Number(e.target.value) })} />
            </Field>
            <p className="text-xs text-slate-500">Los cambios aplican a todos los usuarios de esta empresa.</p>
          </div>
        )}
      </Modal>
      <Confirm open={!!off} danger title={`Desactivar ${off?.label}`} onClose={() => setOff(null)} onConfirm={() => off && deactivate.mutate(off.code)}
               text="La aplicación desaparecerá del portal y sus pantallas quedarán bloqueadas para todos los usuarios. Los datos registrados se conservan y vuelven a estar disponibles al activarla.">
        {!!off?.dependents.filter((d) => all.find((x) => x.code === d)?.state === "active").length &&
          <p className="mt-2 text-sm text-amber-700">Antes debe desactivar: {off.dependents.filter((d) => all.find((x) => x.code === d)?.state === "active").map(nameOf).join(", ")}</p>}
      </Confirm>
    </div>
  );
}
