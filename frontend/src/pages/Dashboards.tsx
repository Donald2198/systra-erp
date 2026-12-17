import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, ArrowRight, BarChart3, Copy, GripVertical, LayoutDashboard, Pencil, Plus, Save, Share2, Trash2, Users, X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { WidgetBody, WidgetMeta } from "../components/Widgets";
import { Confirm, Empty, Field, Modal, PageHeader, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { fdatetime, today } from "../lib/format";
import { useAction } from "../lib/hooks";
import { useAuth } from "../lib/auth";

type W = { id: string; key: string; size: number };
type Dash = { id: number; owner_id: number; name: string; description?: string; shared: boolean; widgets: W[]; owner_name: string; can_edit: boolean; is_demo: boolean; updated_at: string };

const useCatalog = () => useQuery({ queryKey: ["widget-catalog"], queryFn: () => api.get<{ widgets: WidgetMeta[]; templates: any[] }>("/dashboards/widgets"), staleTime: 300_000 });
const SPAN: Record<number, string> = { 1: "", 2: "sm:col-span-2", 3: "sm:col-span-2 xl:col-span-3", 4: "sm:col-span-2 xl:col-span-4" };
const SIZE_LABEL: Record<number, string> = { 1: "Pequeño", 2: "Mediano", 3: "Grande", 4: "Ancho completo" };

function NewDashboard({ open, onClose }: { open: boolean; onClose: () => void }) {
  const cat = useCatalog();
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", description: "", shared: false, template: "gerencial" });
  useEffect(() => { if (open) setF({ name: "", description: "", shared: false, template: "gerencial" }); }, [open]);
  const allowed = new Set((cat.data?.widgets || []).filter((w) => w.allowed).map((w) => w.key));
  const create = useAction(() => {
    const t = cat.data?.templates.find((x) => x.key === f.template);
    return api.post("/dashboards", { name: f.name, description: f.description || t?.description, shared: f.shared,
      widgets: (t?.widgets || []).filter((w: any) => allowed.has(w.key)) });
  }, { ok: "Tablero creado", invalidate: ["dashboards"], onDone: (r) => { onClose(); nav(`/tableros/${r.id}`); } });
  return (
    <Modal open={open} onClose={onClose} title="Nuevo tablero"
           footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={!f.name.trim() || create.isPending} onClick={() => create.mutate(undefined)}>Crear tablero</button></>}>
      <div className="grid gap-3">
        <Field label="Nombre"><input autoFocus className="input" maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ej. Indicadores de gerencia" /></Field>
        <p className="label mb-0">Empezar desde</p>
        <div className="grid gap-2 sm:grid-cols-2">
          {cat.data?.templates.map((t) => (
            <button key={t.key} onClick={() => setF({ ...f, template: t.key })}
                    className={`rounded-xl border p-3 text-left transition ${f.template === t.key ? "border-brand-500 bg-brand-50 ring-2 ring-brand-500/20 dark:bg-brand-900/30" : "border-slate-200 hover:border-slate-300 dark:border-slate-700"}`}>
              <p className="text-sm font-semibold">{t.name}</p><p className="text-xs text-slate-500">{t.description}</p>
              {t.widgets.length > 0 && <p className="mt-1 text-[11px] text-slate-400">{t.widgets.length} widgets</p>}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.shared} onChange={(e) => setF({ ...f, shared: e.target.checked })} /> Compartir con los usuarios de la empresa</label>
        <p className="text-xs text-slate-500">Los datos se calculan en vivo desde la contabilidad. Cada usuario solo ve los indicadores que su rol permite.</p>
      </div>
    </Modal>
  );
}

export function DashboardsList() {
  const q = useQuery({ queryKey: ["dashboards"], queryFn: () => api.get<Dash[]>("/dashboards") });
  const cat = useCatalog();
  const [newOpen, setNewOpen] = useState(false);
  const names = Object.fromEntries((cat.data?.widgets || []).map((w) => [w.key, w.name]));
  const { me } = useAuth();
  const mine = (q.data || []).filter((d) => d.owner_id === me?.id);
  const shared = (q.data || []).filter((d) => d.owner_id !== me?.id);
  const Card = ({ d }: { d: Dash }) => (
    <Link to={`/tableros/${d.id}`} className="card group flex flex-col p-4 transition hover:-translate-y-0.5 hover:shadow-md">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-300"><LayoutDashboard size={19} /></span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold group-hover:text-brand-700 dark:group-hover:text-brand-300">{d.name}</p>
          <p className="text-xs text-slate-500">{d.owner_name} · {d.widgets.length} widgets{d.shared && " · compartido"}</p>
        </div>
        {d.shared && <Share2 size={15} className="text-slate-400" />}
      </div>
      {d.description && <p className="mt-2 line-clamp-2 text-sm text-slate-600 dark:text-slate-400">{d.description}</p>}
      <div className="mt-3 flex flex-wrap gap-1">
        {d.widgets.slice(0, 5).map((w) => <span key={w.id} className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">{names[w.key] || w.key}</span>)}
        {d.widgets.length > 5 && <span className="px-1 text-[11px] text-slate-400">+{d.widgets.length - 5}</span>}
      </div>
    </Link>
  );
  return (
    <div>
      <PageHeader icon={<LayoutDashboard size={20} />} title="Tableros" subtitle="Cree sus propios tableros con indicadores y gráficos en vivo"
        actions={<button className="btn-primary" onClick={() => setNewOpen(true)}><Plus size={15} /> Nuevo tablero</button>} />
      {q.isLoading ? <Spinner /> : (
        <>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-500">Mis tableros</h2>
          {!mine.length ? <div className="card p-6 text-center text-sm text-slate-500">Aún no tiene tableros. <button className="font-medium text-brand-600 hover:underline" onClick={() => setNewOpen(true)}>Cree el primero</button>.</div>
            : <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{mine.map((d) => <Card key={d.id} d={d} />)}</div>}
          {shared.length > 0 && <>
            <h2 className="mb-2 mt-6 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-widest text-slate-500"><Users size={13} /> Compartidos conmigo</h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{shared.map((d) => <Card key={d.id} d={d} />)}</div>
          </>}
          <p className="mt-6 text-xs text-slate-500">¿Busca el panel fijo? <Link to="/tablero" className="font-medium text-brand-600 hover:underline">Abrir Panel financiero</Link></p>
        </>
      )}
      <NewDashboard open={newOpen} onClose={() => setNewOpen(false)} />
    </div>
  );
}

export function DashboardView() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [asOf, setAsOf] = useState(today());
  const d = useQuery({ queryKey: ["dashboard-def", id], queryFn: () => api.get<Dash>(`/dashboards/${id}`) });
  const data = useQuery({ queryKey: ["dashboard-data", asOf], queryFn: () => api.get<any>("/dashboards/data", { as_of: asOf }) });
  const cat = useCatalog();
  const meta = useMemo(() => Object.fromEntries((cat.data?.widgets || []).map((w) => [w.key, w])), [cat.data]);
  const [edit, setEdit] = useState<null | { name: string; description: string; shared: boolean; widgets: W[] }>(null);
  const [adding, setAdding] = useState(false);
  const [del, setDel] = useState(false);
  const [drag, setDrag] = useState<number | null>(null);

  const save = useAction(() => api.put(`/dashboards/${id}`, edit), { ok: "Tablero guardado", invalidate: ["dashboards"],
    onDone: (r) => { qc.setQueryData(["dashboard-def", id], r); setEdit(null); } });
  const dup = useAction(() => api.post(`/dashboards/${id}/duplicate`), { ok: "Copia creada en Mis tableros", invalidate: ["dashboards"], onDone: (r) => nav(`/tableros/${r.id}`) });
  const remove = useAction(() => api.del(`/dashboards/${id}`), { ok: "Tablero eliminado", invalidate: ["dashboards"], onDone: () => nav("/tableros") });

  if (d.isLoading || cat.isLoading) return <Spinner />;
  if (d.error || !d.data) return <div className="card p-6 text-sm">No se encontró el tablero. <Link to="/tableros" className="text-brand-600">Volver</Link></div>;
  const dash = d.data;
  const widgets = edit ? edit.widgets : dash.widgets;
  const setW = (ws: W[]) => edit && setEdit({ ...edit, widgets: ws });
  const move = (i: number, j: number) => { if (j < 0 || j >= widgets.length) return; const ws = [...widgets]; const [x] = ws.splice(i, 1); ws.splice(j, 0, x); setW(ws); };
  const add = (m: WidgetMeta) => { setW([...widgets, { id: Math.random().toString(36).slice(2, 12), key: m.key, size: m.kind === "kpi" ? 1 : m.sizes[0] }]); setAdding(false); };
  const groups = Object.entries((cat.data?.widgets || []).reduce((g: Record<string, WidgetMeta[]>, w) => ((g[w.category] ||= []).push(w), g), {}));

  return (
    <div>
      {edit ? (
        <div className="card mb-4 grid gap-3 p-4 md:grid-cols-[1fr_1.4fr_auto] md:items-end">
          <Field label="Nombre del tablero"><input className="input" maxLength={80} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Descripción"><input className="input" maxLength={300} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
          <label className="flex items-center gap-2 pb-2 text-sm"><input type="checkbox" checked={edit.shared} onChange={(e) => setEdit({ ...edit, shared: e.target.checked })} /> Compartir con la empresa</label>
          <div className="flex flex-wrap gap-2 md:col-span-3">
            <button className="btn-secondary" onClick={() => setAdding(true)}><Plus size={15} /> Agregar widget</button>
            <span className="flex-1" />
            <button className="btn-ghost text-rose-600" onClick={() => setDel(true)}><Trash2 size={15} /> Eliminar tablero</button>
            <button className="btn-secondary" onClick={() => setEdit(null)}><X size={15} /> Cancelar</button>
            <button className="btn-primary" disabled={!edit.name.trim() || save.isPending} onClick={() => save.mutate(undefined)}><Save size={15} /> Guardar</button>
          </div>
        </div>
      ) : (
        <PageHeader icon={<LayoutDashboard size={20} />} title={dash.name}
          subtitle={`${dash.description || "Tablero personalizado"} · ${dash.owner_name}${dash.shared ? " · compartido" : ""}`}
          actions={<div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-sm text-slate-500">Al <input type="date" className="input w-auto" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></label>
            <button className="btn-secondary" onClick={() => dup.mutate(undefined)} title="Crear una copia propia"><Copy size={15} /> Duplicar</button>
            {dash.can_edit && <button className="btn-primary" onClick={() => setEdit({ name: dash.name, description: dash.description || "", shared: dash.shared, widgets: dash.widgets })}><Pencil size={15} /> Editar</button>}
          </div>} />
      )}

      {!widgets.length && <div className="card p-10 text-center"><BarChart3 className="mx-auto mb-2 text-slate-300" size={36} />
        <p className="font-medium">Este tablero no tiene widgets</p>
        {dash.can_edit && <button className="btn-primary mt-4" onClick={() => { if (!edit) setEdit({ name: dash.name, description: dash.description || "", shared: dash.shared, widgets: [] }); setAdding(true); }}><Plus size={15} /> Agregar widget</button>}
      </div>}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {widgets.map((w, i) => {
          const m = meta[w.key];
          if (!m) return null;
          return (
            <div key={w.id} className={`card flex min-h-[132px] flex-col p-4 ${SPAN[w.size] || ""} ${edit ? "outline-dashed outline-2 outline-offset-2 outline-brand-300" : ""} ${drag === i ? "opacity-40" : ""}`}
                 draggable={!!edit} onDragStart={() => setDrag(i)} onDragEnd={() => setDrag(null)}
                 onDragOver={(e) => edit && e.preventDefault()} onDrop={() => { if (drag !== null && drag !== i) move(drag, i); setDrag(null); }}>
              <div className="mb-2 flex items-start gap-2">
                {edit && <GripVertical size={16} className="mt-0.5 shrink-0 cursor-grab text-slate-400" />}
                <h3 className={`flex-1 ${m.kind === "kpi" ? "text-xs font-medium uppercase tracking-wide text-slate-500" : "font-semibold"}`}>{m.name}</h3>
                {edit && (
                  <div className="flex shrink-0 items-center gap-0.5">
                    <button className="btn-ghost btn-sm px-1" title="Mover antes" onClick={() => move(i, i - 1)}><ArrowLeft size={14} /></button>
                    <button className="btn-ghost btn-sm px-1" title="Mover después" onClick={() => move(i, i + 1)}><ArrowRight size={14} /></button>
                    {m.sizes.length > 1 && <select className="rounded border border-slate-200 bg-transparent px-1 py-0.5 text-xs dark:border-slate-700" value={w.size}
                            onChange={(e) => setW(widgets.map((x) => x.id === w.id ? { ...x, size: Number(e.target.value) } : x))}>
                      {m.sizes.map((s) => <option key={s} value={s}>{SIZE_LABEL[s]}</option>)}</select>}
                    <button className="btn-ghost btn-sm px-1 text-rose-600" title="Quitar" onClick={() => setW(widgets.filter((x) => x.id !== w.id))}><X size={14} /></button>
                  </div>
                )}
              </div>
              <div className="flex-1">{data.isLoading ? <Spinner label="" /> : <WidgetBody meta={m} value={data.data?.values?.[w.key]} />}</div>
            </div>
          );
        })}
      </div>
      {!edit && widgets.length > 0 && <p className="mt-4 text-xs text-slate-400">Calculado en vivo al {asOf}. Última edición del tablero: {fdatetime(dash.updated_at)}.</p>}

      <Modal open={adding} onClose={() => setAdding(false)} title="Agregar widget" size="lg">
        {!groups.length && <Empty />}
        {groups.map(([g, ws]) => (
          <div key={g} className="mb-4">
            <p className="mb-2 text-xs font-semibold uppercase tracking-widest text-slate-500">{g}</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {ws.map((m) => (
                <button key={m.key} disabled={!m.allowed} onClick={() => add(m)}
                        className="flex items-center gap-3 rounded-lg border border-slate-200 p-3 text-left transition hover:border-brand-400 hover:bg-brand-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:hover:bg-brand-900/20">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500 dark:bg-slate-800">{m.kind === "kpi" ? "#" : <BarChart3 size={15} />}</span>
                  <span className="min-w-0"><span className="block text-sm font-medium">{m.name}</span>
                    <span className="text-xs text-slate-500">{m.kind === "kpi" ? "Indicador" : m.kind === "chart" ? "Gráfico" : "Lista"}{!m.allowed && " · su rol no tiene acceso"}
                      {widgets.some((x) => x.key === m.key) && " · ya está en el tablero"}</span></span>
                </button>
              ))}
            </div>
          </div>
        ))}
      </Modal>
      <Confirm open={del} danger title="Eliminar tablero" text={`Se eliminará «${dash.name}». Esta acción no se puede deshacer.`} onClose={() => setDel(false)} onConfirm={() => remove.mutate(undefined)} />
    </div>
  );
}
