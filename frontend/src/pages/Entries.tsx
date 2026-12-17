import { useQuery } from "@tanstack/react-query";
import { BookOpen, CheckCircle2, Plus, RotateCcw, Save, Trash2, Undo2, Ban } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useCompany, useCostCenters, useJournals, usePartners } from "../lib/hooks";
import Attachments from "../components/Attachments";
import { Confirm, DataTable, Field, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";

const ORIGINS: Record<string, string> = { manual: "Manual", invoice: "Factura", payment: "Pago/cobro", depreciation: "Depreciación", fx_revaluation: "Diferencial cambiario",
  closing: "Cierre", opening: "Apertura", bank: "Banco", reversal: "Reversión", import: "Importado", asset_disposal: "Baja de activo" };

export function EntriesList() {
  const nav = useNavigate();
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const journals = useJournals();
  const [f, setF] = useState({ state: sp.get("state") || "", journal_id: "", origin: "", date_from: "", date_to: "", q: "" });
  const q = useQuery({ queryKey: ["entries", f], queryFn: () => api.get<any>("/entries", { ...f, limit: 1000 }) });
  return (
    <div>
      <PageHeader title="Asientos contables" subtitle="Registro de partida doble — manuales y automáticos" icon={<BookOpen size={20} />}
        actions={can("entries.write") && <Link to="/asientos/nuevo" className="btn-primary"><Plus size={15} /> Nuevo asiento</Link>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3 lg:grid-cols-6">
        <input className="input" placeholder="Número, descripción, referencia" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select className="input" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })}><option value="">Todos los estados</option><option value="draft">Borrador</option><option value="posted">Contabilizado</option><option value="cancelled">Anulado</option></select>
        <select className="input" value={f.journal_id} onChange={(e) => setF({ ...f, journal_id: e.target.value })}><option value="">Todos los diarios</option>{journals.data?.map((j) => <option key={j.id} value={j.id}>{j.code} · {j.name}</option>)}</select>
        <select className="input" value={f.origin} onChange={(e) => setF({ ...f, origin: e.target.value })}><option value="">Todo origen</option>{Object.entries(ORIGINS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} title="Desde" />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} title="Hasta" />
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data?.items || []} searchable={false} onRowClick={(r) => nav(`/asientos/${r.id}`)} pageSize={50}
          toolbar={<span className="text-sm text-slate-500">{q.data?.total} asientos{q.data?.total > 1000 ? " (mostrando 1,000; use filtros)" : ""}</span>}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number || "(borrador)"}</span> },
            { key: "journal", label: "Diario" },
            { key: "description", label: "Descripción", className: "max-w-md truncate" },
            { key: "origin", label: "Origen", render: (r) => ORIGINS[r.origin] || r.origin },
            { key: "total_debit", label: "Monto C$", align: "right", render: (r) => num(r.total_debit) },
            { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> },
          ]} />
      )}
    </div>
  );
}

type Line = { account_id: number | null; partner_id: number | null; cost_center_id: number | null; description: string; debit: string; credit: string };
const blank = (): Line => ({ account_id: null, partner_id: null, cost_center_id: null, description: "", debit: "", credit: "" });

export function EntryForm() {
  const { id } = useParams();
  const isNew = id === "nuevo";
  const nav = useNavigate();
  const { can } = useAuth();
  const accounts = useAccounts();
  const postable = useMemo(() => (accounts.data || []).filter((a) => !a.is_group && a.active), [accounts.data]);
  const partners = usePartners();
  const cc = useCostCenters();
  const journals = useJournals();
  const company = useCompany();
  const q = useQuery({ queryKey: ["entry", id], queryFn: () => api.get<any>(`/entries/${id}`), enabled: !isNew });
  const [h, setH] = useState({ journal_id: 0, date: today(), description: "", reference: "", branch_id: localStorage.getItem("systra.branch") || "" });
  const [lines, setLines] = useState<Line[]>([blank(), blank()]);
  const [confirm, setConfirm] = useState<"" | "reverse" | "cancel" | "delete">("");
  const [reason, setReason] = useState("");
  useEffect(() => {
    if (q.data) {
      setH({ journal_id: q.data.journal_id, date: q.data.date, description: q.data.description, reference: q.data.reference || "", branch_id: q.data.branch_id || "" });
      setLines(q.data.lines.map((l: any) => ({ account_id: l.account_id, partner_id: l.partner_id, cost_center_id: l.cost_center_id, description: l.description || "",
        debit: Number(l.debit) ? String(l.debit) : "", credit: Number(l.credit) ? String(l.credit) : "" })));
    } else if (isNew && journals.data && !h.journal_id) setH((x) => ({ ...x, journal_id: journals.data.find((j: any) => j.code === "DIA")?.id || journals.data[0]?.id }));
  }, [q.data, journals.data]);
  const editable = isNew || (q.data?.state === "draft" && q.data?.origin === "manual");
  const td = lines.reduce((s, l) => s + Number(l.debit || 0), 0);
  const tc = lines.reduce((s, l) => s + Number(l.credit || 0), 0);
  const diff = Math.round((td - tc) * 100) / 100;
  const body = (post: boolean) => ({ ...h, branch_id: h.branch_id || null, post, lines: lines.filter((l) => l.account_id && (Number(l.debit) || Number(l.credit)))
    .map((l) => ({ ...l, debit: Number(l.debit || 0), credit: Number(l.credit || 0) })) });
  const save = useAction((post: boolean) => (isNew ? api.post("/entries", body(post)) : api.put(`/entries/${id}`, body(post))),
    { ok: (r) => (r.state === "posted" ? `Asiento ${r.number} contabilizado` : "Borrador guardado"), invalidate: ["entries", "dashboard"], onDone: (r) => nav(`/asientos/${r.id}`, { replace: true }) });
  const post = useAction(() => api.post(`/entries/${id}/post`), { ok: (r) => `Asiento ${r.number} contabilizado`, invalidate: ["entries", "dashboard"], onDone: () => q.refetch() });
  const reverse = useAction(() => api.post(`/entries/${id}/reverse`, { reason }), { ok: (r) => `Reversión ${r.number} creada`, invalidate: ["entries"], onDone: (r) => { setConfirm(""); nav(`/asientos/${r.id}`); } });
  const cancel = useAction(() => api.post(`/entries/${id}/cancel`), { ok: "Asiento anulado", invalidate: ["entries"], onDone: () => { setConfirm(""); q.refetch(); } });
  const del = useAction(() => api.del(`/entries/${id}`), { ok: "Borrador eliminado", invalidate: ["entries"], onDone: () => nav("/asientos") });
  if (!isNew && q.isLoading) return <Spinner />;
  const e = q.data;
  const setL = (i: number, patch: Partial<Line>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  return (
    <div>
      <PageHeader title={isNew ? "Nuevo asiento contable" : `Asiento ${e?.number || "(borrador)"}`} icon={<BookOpen size={20} />}
        subtitle={e ? `${ORIGINS[e.origin] || e.origin}${e.reversal_of_id ? " · reversión" : ""}${e.reversed_entry_id ? " · revertido" : ""}` : "Registre movimientos con partida doble; el sistema valida que el debe y el haber cuadren"}
        actions={<>
          {e && <StateBadge state={e.state} />}
          {editable && can("entries.write") && <button className="btn-secondary" disabled={save.isPending} onClick={() => save.mutate(false)}><Save size={15} /> Guardar borrador</button>}
          {editable && can("entries.post") && <button className="btn-primary" disabled={save.isPending || diff !== 0 || td === 0} onClick={() => save.mutate(true)}><CheckCircle2 size={15} /> Contabilizar</button>}
          {!editable && e?.state === "draft" && can("entries.post") && <button className="btn-primary" onClick={() => post.mutate(undefined)}><CheckCircle2 size={15} /> Contabilizar</button>}
          {e?.state === "posted" && !e.reversed_entry_id && can("entries.reverse") && !["invoice", "payment"].includes(e.origin) && <button className="btn-secondary" onClick={() => setConfirm("reverse")}><Undo2 size={15} /> Revertir</button>}
          {e?.state === "draft" && can("entries.write") && <button className="btn-secondary" onClick={() => setConfirm("cancel")}><Ban size={15} /> Anular</button>}
          {e && e.state !== "posted" && can("entries.write") && <button className="btn-ghost text-rose-600" onClick={() => setConfirm("delete")}><Trash2 size={15} /></button>}
        </>} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <Field label="Diario"><select className="input" disabled={!editable} value={h.journal_id} onChange={(ev) => setH({ ...h, journal_id: Number(ev.target.value) })}>{journals.data?.map((j: any) => <option key={j.id} value={j.id}>{j.code} · {j.name}</option>)}</select></Field>
        <Field label="Fecha"><input type="date" className="input" disabled={!editable} value={h.date} onChange={(ev) => setH({ ...h, date: ev.target.value })} /></Field>
        <Field label="Descripción" className="lg:col-span-2"><input className="input" disabled={!editable} value={h.description} onChange={(ev) => setH({ ...h, description: ev.target.value })} /></Field>
        <Field label="Referencia"><input className="input" disabled={!editable} value={h.reference} onChange={(ev) => setH({ ...h, reference: ev.target.value })} /></Field>
        {(company.data?.branches?.length || 0) > 1 && <Field label="Sucursal"><select className="input" disabled={!editable} value={h.branch_id} onChange={(ev) => setH({ ...h, branch_id: ev.target.value })}><option value="">—</option>{company.data.branches.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
      </div>
      <div className="card overflow-x-auto">
        <table className="min-w-full">
          <thead><tr><th className="th w-[30%]">Cuenta</th><th className="th">Tercero</th><th className="th">Centro de costo</th><th className="th">Descripción</th><th className="th text-right">Debe</th><th className="th text-right">Haber</th>{editable && <th className="th" />}</tr></thead>
          <tbody>
            {lines.map((l, i) => editable ? (
              <tr key={i}>
                <td className="td min-w-[260px]"><SearchSelect items={postable} value={l.account_id} onChange={(v) => setL(i, { account_id: v })} label={accLabel} placeholder="Cuenta…" /></td>
                <td className="td min-w-[180px]"><SearchSelect items={partners.data || []} value={l.partner_id} onChange={(v) => setL(i, { partner_id: v })} label={(p) => p.name} placeholder="—" /></td>
                <td className="td"><select className="input" value={l.cost_center_id || ""} onChange={(ev) => setL(i, { cost_center_id: ev.target.value ? Number(ev.target.value) : null })}><option value="">—</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code}</option>)}</select></td>
                <td className="td min-w-[160px]"><input className="input" value={l.description} onChange={(ev) => setL(i, { description: ev.target.value })} /></td>
                <td className="td w-32"><input className="input text-right" inputMode="decimal" value={l.debit} onChange={(ev) => setL(i, { debit: ev.target.value, credit: ev.target.value ? "" : l.credit })} /></td>
                <td className="td w-32"><input className="input text-right" inputMode="decimal" value={l.credit} onChange={(ev) => setL(i, { credit: ev.target.value, debit: ev.target.value ? "" : l.debit })} /></td>
                <td className="td"><button className="btn-ghost btn-sm text-rose-600" onClick={() => setLines(lines.filter((_, j) => j !== i))} disabled={lines.length <= 2}><Trash2 size={13} /></button></td>
              </tr>
            ) : (
              <tr key={i}>
                <td className="td"><span className="font-mono text-xs">{e.lines[i].account_code}</span> {e.lines[i].account_name}</td>
                <td className="td">{e.lines[i].partner_name}</td>
                <td className="td">{cc.data?.find((c: any) => c.id === l.cost_center_id)?.code}</td>
                <td className="td">{l.description}{e.lines[i].currency_code !== "NIO" && <span className="ml-1 text-xs text-slate-500">({e.lines[i].currency_code} {num(e.lines[i].amount_currency)})</span>}</td>
                <td className="td num">{num(l.debit)}</td><td className="td num">{num(l.credit)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="bg-slate-50 font-semibold dark:bg-slate-800/50">
              <td className="td" colSpan={4}>
                {editable && <button className="btn-ghost btn-sm" onClick={() => setLines([...lines, blank()])}><Plus size={13} /> Agregar línea</button>}
                {diff !== 0 && <span className="ml-3 text-sm text-rose-600">Diferencia: {num(diff)} — el asiento no cuadra</span>}
                {diff === 0 && td > 0 && <span className="ml-3 text-sm text-emerald-600">✓ Asiento cuadrado</span>}
              </td>
              <td className="td num">{num(td)}</td><td className="td num">{num(tc)}</td>{editable && <td className="td" />}
            </tr>
          </tfoot>
        </table>
      </div>
      {e && (
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <Attachments model="JournalEntry" id={e.id} />
          <div className="card p-4 text-sm">
            <h4 className="mb-2 font-semibold">Trazabilidad</h4>
            <p>Creado: {new Date(e.created_at).toLocaleString("es-NI")}</p>
            {e.posted_at && <p>Contabilizado: {fdate(e.posted_at)}</p>}
            {e.reversed_entry_id && <p>Revertido por <Link className="text-brand-600 underline" to={`/asientos/${e.reversed_entry_id}`}>asiento #{e.reversed_entry_id}</Link></p>}
            {e.reversal_of_id && <p>Reversión de <Link className="text-brand-600 underline" to={`/asientos/${e.reversal_of_id}`}>asiento #{e.reversal_of_id}</Link></p>}
            {e.origin_model === "Invoice" && <p>Documento: <Link className="text-brand-600 underline" to={`/facturas/${e.origin_id}`}>ver factura</Link></p>}
            {e.currency_code !== "NIO" && <p>Moneda: {e.currency_code} · TC {Number(e.exchange_rate).toFixed(4)}</p>}
          </div>
        </div>
      )}
      <Confirm open={confirm === "reverse"} title="Revertir asiento" text="Se creará un asiento contabilizado con los movimientos invertidos. El original queda como evidencia." onClose={() => setConfirm("")} onConfirm={() => reverse.mutate(undefined)}>
        <input className="input mt-3" placeholder="Motivo de la reversión" value={reason} onChange={(ev) => setReason(ev.target.value)} />
      </Confirm>
      <Confirm open={confirm === "cancel"} title="Anular borrador" text="El borrador quedará anulado y no afectará la contabilidad." onClose={() => setConfirm("")} onConfirm={() => cancel.mutate(undefined)} danger />
      <Confirm open={confirm === "delete"} title="Eliminar borrador" text="Se eliminará definitivamente este asiento no contabilizado." onClose={() => setConfirm("")} onConfirm={() => del.mutate(undefined)} danger />
    </div>
  );
}
