import { useQuery } from "@tanstack/react-query";
import { CalendarClock, FileText, Plus, Target } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { compact, fdate, money } from "../../lib/format";
import { useAction, usePartners } from "../../lib/hooks";
import { Field, Kpi, Modal, PageHeader, SearchSelect, Spinner } from "../../components/ui";

const STAGES = [["new", "Nuevo"], ["qualified", "Calificado"], ["proposal", "Propuesta"], ["negotiation", "Negociación"], ["won", "Ganado"], ["lost", "Perdido"]];

export default function Crm() {
  const { can } = useAuth();
  const nav = useNavigate();
  const [mine, setMine] = useState(false);
  const leads = useQuery({ queryKey: ["leads", mine], queryFn: () => api.get<any[]>("/crm/leads", { mine: mine || undefined }) });
  const pipe = useQuery({ queryKey: ["pipeline"], queryFn: () => api.get<any>("/crm/pipeline") });
  const partners = usePartners();
  const [edit, setEdit] = useState<any>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const [lost, setLost] = useState<any>(null);
  const inv = ["leads", "pipeline"];
  const save = useAction((l: any) => (l.id ? api.put(`/crm/leads/${l.id}`, l) : api.post("/crm/leads", l)), { ok: "Oportunidad guardada", invalidate: inv, onDone: () => setEdit(null) });
  const move = useAction(({ id, stage, lost_reason }: any) => api.post(`/crm/leads/${id}/stage`, { stage, lost_reason }), { invalidate: inv, onDone: () => setLost(null) });
  const quote = useAction((id: number) => api.post(`/crm/leads/${id}/quotation`), { ok: (r) => `Cotización ${r.number} creada`, invalidate: inv, onDone: (r) => nav(`/ventas/pedido/${r.sale_order_id}`) });
  const drop = (stage: string) => {
    if (drag == null) return;
    if (stage === "lost") setLost({ id: drag, stage, lost_reason: "" });
    else move.mutate({ id: drag, stage });
    setDrag(null);
  };
  const p = pipe.data;
  return (
    <div>
      <PageHeader title="CRM · Embudo de ventas" subtitle="Arrastre las oportunidades entre etapas; genere la cotización cuando el cliente esté listo" icon={<Target size={20} />}
        actions={<>
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Solo mías</label>
          {can("crm.write") && <button className="btn-primary" onClick={() => setEdit({ name: "", stage: "new", expected_revenue: "0" })}><Plus size={15} /> Nueva oportunidad</button>}
        </>} />
      {p && <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Kpi label="Embudo abierto" value={money(p.open_amount)} /><Kpi label="Ponderado por probabilidad" value={money(p.weighted)} tone="emerald" />
        <Kpi label="Tasa de cierre" value={p.win_rate !== null ? `${p.win_rate}%` : "—"} tone="amber" />
      </div>}
      {leads.isLoading ? <Spinner /> : <div className="flex gap-3 overflow-x-auto pb-3">
        {STAGES.map(([code, label]) => {
          const items = (leads.data || []).filter((l) => l.stage === code);
          const st = p?.stages.find((s: any) => s.stage === code);
          return <div key={code} className="w-72 shrink-0 rounded-xl bg-slate-100/70 p-2 dark:bg-slate-900" onDragOver={(e) => e.preventDefault()} onDrop={() => drop(code)}>
            <div className="mb-2 flex items-baseline justify-between px-1"><h3 className="text-sm font-semibold">{label} <span className="text-slate-400">({items.length})</span></h3><span className="text-xs text-slate-500">{compact(st?.amount || 0)}</span></div>
            <div className="space-y-2">{items.map((l) => <div key={l.id} draggable={can("crm.write")} onDragStart={() => setDrag(l.id)} onClick={() => setEdit({ ...l })}
              className="card cursor-pointer p-3 text-sm hover:ring-2 hover:ring-brand-300">
              <p className="font-medium">{l.name}</p>
              <p className="text-xs text-slate-500">{l.partner_name || l.contact_name || "Sin contacto"}</p>
              <div className="mt-1 flex items-center justify-between text-xs"><span className="font-semibold tabular-nums">{money(l.expected_revenue)}</span><span className="text-slate-500">{l.probability}%</span></div>
              {l.next_activity_date && <p className={`mt-1 flex items-center gap-1 text-xs ${l.overdue ? "text-rose-600" : "text-slate-500"}`}><CalendarClock size={12} /> {fdate(l.next_activity_date)} · {l.next_activity}</p>}
              {l.sale_order_id && <p className="mt-1 text-xs text-emerald-700">Con cotización</p>}
              {l.stage === "lost" && l.lost_reason && <p className="mt-1 text-xs text-rose-600">{l.lost_reason}</p>}
            </div>)}</div>
          </div>;
        })}
      </div>}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? edit.name : "Nueva oportunidad"} size="lg"
        footer={edit && <>
          {edit.id && !edit.sale_order_id && can("sales.write") && <button className="btn-accent mr-auto" onClick={() => quote.mutate(edit.id)}><FileText size={15} /> Crear cotización</button>}
          {edit.sale_order_id && <button className="btn-secondary mr-auto" onClick={() => nav(`/ventas/pedido/${edit.sale_order_id}`)}>Ver cotización</button>}
          <button className="btn-secondary" onClick={() => setEdit(null)}>Cerrar</button>
          {can("crm.write") && <button className="btn-primary" onClick={() => save.mutate({ ...edit, expected_revenue: Number(edit.expected_revenue || 0), partner_id: edit.partner_id || null,
            expected_close: edit.expected_close || null, next_activity_date: edit.next_activity_date || null, probability: edit.probability === "" ? null : edit.probability })}>Guardar</button>}
        </>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Oportunidad" className="sm:col-span-2"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Cliente existente"><SearchSelect items={partners.data || []} value={edit.partner_id} label={(x) => x.name} onChange={(v) => setEdit({ ...edit, partner_id: v })} /></Field>
          <Field label="O nombre del prospecto"><input className="input" value={edit.contact_name || ""} onChange={(e) => setEdit({ ...edit, contact_name: e.target.value })} /></Field>
          <Field label="Correo"><input className="input" value={edit.email || ""} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
          <Field label="Teléfono"><input className="input" value={edit.phone || ""} onChange={(e) => setEdit({ ...edit, phone: e.target.value })} /></Field>
          <Field label="Etapa"><select className="input" value={edit.stage} onChange={(e) => setEdit({ ...edit, stage: e.target.value, probability: null })}>{STAGES.map(([c, l]) => <option key={c} value={c}>{l}</option>)}</select></Field>
          <Field label="Ingreso esperado C$"><input className="input text-right" value={edit.expected_revenue} onChange={(e) => setEdit({ ...edit, expected_revenue: e.target.value })} /></Field>
          <Field label="Probabilidad %" hint="Vacío = la de la etapa"><input className="input text-right" value={edit.probability ?? ""} onChange={(e) => setEdit({ ...edit, probability: e.target.value === "" ? "" : Number(e.target.value) })} /></Field>
          <Field label="Cierre esperado"><input type="date" className="input" value={edit.expected_close || ""} onChange={(e) => setEdit({ ...edit, expected_close: e.target.value })} /></Field>
          <Field label="Próxima actividad"><input className="input" value={edit.next_activity || ""} onChange={(e) => setEdit({ ...edit, next_activity: e.target.value })} /></Field>
          <Field label="Fecha de la actividad"><input type="date" className="input" value={edit.next_activity_date || ""} onChange={(e) => setEdit({ ...edit, next_activity_date: e.target.value })} /></Field>
          <Field label="Origen"><input className="input" value={edit.source || ""} onChange={(e) => setEdit({ ...edit, source: e.target.value })} /></Field>
          {edit.stage === "lost" && <Field label="Motivo de pérdida"><input className="input" value={edit.lost_reason || ""} onChange={(e) => setEdit({ ...edit, lost_reason: e.target.value })} /></Field>}
          <Field label="Notas" className="sm:col-span-2"><textarea className="input" rows={3} value={edit.notes || ""} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!lost} onClose={() => setLost(null)} title="Oportunidad perdida" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setLost(null)}>Cancelar</button><button className="btn-danger" onClick={() => move.mutate(lost)}>Marcar perdida</button></>}>
        {lost && <Field label="Motivo"><input className="input" autoFocus value={lost.lost_reason} onChange={(e) => setLost({ ...lost, lost_reason: e.target.value })} /></Field>}
      </Modal>
    </div>
  );
}
