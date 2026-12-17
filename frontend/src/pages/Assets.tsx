import { useQuery } from "@tanstack/react-query";
import { Boxes, Play, Plus, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useCostCenters } from "../lib/hooks";
import Attachments from "../components/Attachments";
import { DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";

const CATS: Record<string, [string, string, string, number]> = { // activo, dep. acumulada, gasto, vida (meses) de referencia
  "Edificaciones": ["12103000", "19101000", "61301000", 240], "Equipo de transporte": ["12105000", "19102000", "62302000", 60],
  "Mobiliario": ["12106000", "19103000", "61303000", 60], "Maquinaria": ["12107000", "19104000", "62304000", 96],
  "Equipo de cómputo": ["12108000", "19105000", "61305000", 24], "Intangibles / software": ["12204000", "19106000", "61308000", 36],
};

export default function Assets() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["assets"], queryFn: () => api.get<any[]>("/assets") });
  const accounts = useAccounts();
  const cc = useCostCenters();
  const by = (t: string[]) => (accounts.data || []).filter((a) => !a.is_group && t.includes(a.account_type));
  const code2id = useMemo(() => Object.fromEntries((accounts.data || []).map((a) => [a.code, a.id])), [accounts.data]);
  const [edit, setEdit] = useState<any>(null);
  const [view, setView] = useState<number | null>(null);
  const [dep, setDep] = useState(false);
  const [depDate, setDepDate] = useState(today());
  const [disp, setDisp] = useState<any>(null);
  const detail = useQuery({ queryKey: ["asset", view], queryFn: () => api.get<any>(`/assets/${view}`), enabled: !!view });
  const save = useAction((a: any) => (a.id ? api.put(`/assets/${a.id}`, a) : api.post("/assets", a)), { ok: "Activo guardado", invalidate: ["assets"], onDone: () => setEdit(null) });
  const run = useAction(() => api.post("/assets/depreciate", { date: depDate }), { ok: (r) => (r.entries.length ? `${r.entries.length} asientos de depreciación generados por C$ ${num(r.total)}` : "No hay depreciaciones pendientes a esa fecha"), invalidate: ["assets", "asset"], onDone: () => setDep(false) });
  const dispose = useAction(() => api.post(`/assets/${disp.id}/dispose`, disp), { ok: (r) => `Baja registrada (${r.entry})`, invalidate: ["assets", "asset"], onDone: () => setDisp(null) });
  const rows = q.data || [];
  const tot = rows.reduce((s, a) => ({ cost: s.cost + Number(a.cost), acc: s.acc + Number(a.accumulated), book: s.book + Number(a.book_value) }), { cost: 0, acc: 0, book: 0 });
  const setCat = (c: string) => { const x = CATS[c]; setEdit({ ...edit, category: c, ...(x ? { asset_account_id: code2id[x[0]], depreciation_account_id: code2id[x[1]], expense_account_id: code2id[x[2]], useful_life_months: x[3] } : {}) }); };
  return (
    <div>
      <PageHeader title="Activos fijos" subtitle="Registro, depreciación en línea recta y bajas, con asientos automáticos" icon={<Boxes size={20} />}
        actions={<>
          {can("assets.depreciate") && <button className="btn-secondary" onClick={() => setDep(true)}><Play size={15} /> Ejecutar depreciación</button>}
          {can("assets.write") && <button className="btn-primary" onClick={() => setEdit({ acquisition_date: today(), salvage_value: 0, category: "" })}><Plus size={15} /> Nuevo activo</button>}
        </>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3"><Kpi label="Costo histórico" value={money(tot.cost)} /><Kpi label="Depreciación acumulada" value={money(tot.acc)} tone="amber" /><Kpi label="Valor en libros" value={money(tot.book)} tone="emerald" /></div>
      {q.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(a) => setView(a.id)} columns={[
        { key: "code", label: "Código", render: (a) => <span className="font-mono text-xs">{a.code}</span> }, { key: "name", label: "Activo" }, { key: "category", label: "Categoría" },
        { key: "acquisition_date", label: "Adquisición", render: (a) => fdate(a.acquisition_date) }, { key: "useful_life_months", label: "Vida (meses)", align: "right" },
        { key: "cost", label: "Costo", align: "right", render: (a) => num(a.cost) }, { key: "accumulated", label: "Dep. acumulada", align: "right", render: (a) => num(a.accumulated) },
        { key: "book_value", label: "Valor libros", align: "right", render: (a) => num(a.book_value) }, { key: "state", label: "Estado", render: (a) => <StateBadge state={a.state} /> }]} />}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar activo" : "Nuevo activo fijo"} size="lg"
             footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Código"><input className="input" value={edit.code || ""} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Nombre" className="sm:col-span-2"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Categoría" hint="Sugiere cuentas y vida útil (verifique tasas LCT)"><select className="input" value={edit.category} onChange={(e) => setCat(e.target.value)}><option value="">Seleccione…</option>{Object.keys(CATS).map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Fecha de adquisición"><input type="date" className="input" value={edit.acquisition_date} onChange={(e) => setEdit({ ...edit, acquisition_date: e.target.value })} /></Field>
          <Field label="Inicio de depreciación"><input type="date" className="input" value={edit.depreciation_start || ""} onChange={(e) => setEdit({ ...edit, depreciation_start: e.target.value || null })} /></Field>
          <Field label="Costo C$"><input className="input" value={edit.cost || ""} onChange={(e) => setEdit({ ...edit, cost: e.target.value })} /></Field>
          <Field label="Valor residual"><input className="input" value={edit.salvage_value} onChange={(e) => setEdit({ ...edit, salvage_value: e.target.value })} /></Field>
          <Field label="Vida útil (meses)"><input type="number" className="input" value={edit.useful_life_months || ""} onChange={(e) => setEdit({ ...edit, useful_life_months: Number(e.target.value) })} /></Field>
          <Field label="Cuenta del activo"><SearchSelect items={by(["asset_fixed"])} value={edit.asset_account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, asset_account_id: v })} /></Field>
          <Field label="Depreciación acumulada"><SearchSelect items={by(["asset_contra"])} value={edit.depreciation_account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, depreciation_account_id: v })} /></Field>
          <Field label="Gasto por depreciación"><SearchSelect items={by(["expense", "expense_depreciation", "cost_of_revenue"])} value={edit.expense_account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, expense_account_id: v })} /></Field>
          <Field label="Centro de costo"><select className="input" value={edit.cost_center_id || ""} onChange={(e) => setEdit({ ...edit, cost_center_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}</select></Field>
        </div>}
      </Modal>
      <Modal open={dep} onClose={() => setDep(false)} title="Ejecutar depreciación" size="sm"
             footer={<><button className="btn-secondary" onClick={() => setDep(false)}>Cancelar</button><button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate(undefined)}>Generar asientos</button></>}>
        <p className="mb-3 text-sm text-slate-500">Genera un asiento por mes con todas las cuotas pendientes hasta la fecha. Es idempotente: no duplica meses ya contabilizados.</p>
        <Field label="Depreciar hasta"><input type="date" className="input" value={depDate} onChange={(e) => setDepDate(e.target.value)} /></Field>
      </Modal>
      <Modal open={!!view} onClose={() => setView(null)} title={detail.data ? `${detail.data.code} · ${detail.data.name}` : "Activo"} size="lg"
             footer={detail.data?.state !== "disposed" && can("assets.write") ? <button className="btn-danger" onClick={() => setDisp({ id: view, date: today(), proceeds: 0, proceeds_account_id: null })}><XCircle size={15} /> Dar de baja / vender</button> : undefined}>
        {detail.isLoading ? <Spinner /> : detail.data && <>
          <div className="mb-3 grid grid-cols-3 gap-3 text-sm"><div>Costo: <b>{money(detail.data.cost)}</b></div><div>Acumulada: <b>{money(detail.data.accumulated)}</b></div><div>Valor en libros: <b>{money(detail.data.book_value)}</b></div></div>
          <div className="max-h-72 overflow-y-auto rounded-lg border border-slate-200 dark:border-slate-800">
            <table className="min-w-full text-sm"><thead><tr><th className="th">Mes</th><th className="th text-right">Cuota</th><th className="th text-right">Acumulada</th><th className="th text-right">Valor libros</th><th className="th">Estado</th></tr></thead>
              <tbody>{detail.data.schedule.map((r: any) => <tr key={r.date}><td className="td">{fdate(r.date)}</td><td className="td num">{num(r.amount)}</td><td className="td num">{num(r.accumulated)}</td><td className="td num">{num(r.book_value)}</td>
                <td className="td">{r.posted ? <Link to={`/asientos/${r.entry_id}`} className="text-xs text-emerald-600 hover:underline">Contabilizado</Link> : <span className="text-xs text-slate-400">Pendiente</span>}</td></tr>)}</tbody></table>
          </div>
          <div className="mt-3"><Attachments model="FixedAsset" id={detail.data.id} /></div>
        </>}
      </Modal>
      <Modal open={!!disp} onClose={() => setDisp(null)} title="Baja o venta de activo" size="sm"
             footer={<><button className="btn-secondary" onClick={() => setDisp(null)}>Cancelar</button><button className="btn-danger" onClick={() => dispose.mutate(undefined)}>Registrar baja</button></>}>
        {disp && <div className="space-y-3">
          <Field label="Fecha"><input type="date" className="input" value={disp.date} onChange={(e) => setDisp({ ...disp, date: e.target.value })} /></Field>
          <Field label="Precio de venta (0 si es baja)"><input className="input" value={disp.proceeds} onChange={(e) => setDisp({ ...disp, proceeds: e.target.value })} /></Field>
          {Number(disp.proceeds) > 0 && <Field label="Cuenta donde se recibe"><SearchSelect items={by(["asset_cash", "asset_receivable"])} value={disp.proceeds_account_id} label={accLabel} onChange={(v) => setDisp({ ...disp, proceeds_account_id: v })} /></Field>}
          <p className="text-xs text-slate-500">Se deprecia hasta la fecha, se cancelan costo y depreciación acumulada y se registra la ganancia (71103000) o pérdida (64104000).</p>
        </div>}
      </Modal>
    </div>
  );
}
