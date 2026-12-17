import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, PiggyBank, Plus, Target } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { monthName, num, pct, today, yearStart } from "../lib/format";
import { accLabel, useAccounts, useAction, useCostCenters } from "../lib/hooks";
import { DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";

export function Budgets() {
  const { can } = useAuth();
  const list = useQuery({ queryKey: ["budgets"], queryFn: () => api.get<any[]>("/budgets") });
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => { if (!sel && list.data?.length) setSel(list.data[0].id); }, [list.data]);
  const d = useQuery({ queryKey: ["budget", sel], queryFn: () => api.get<any>(`/budgets/${sel}`), enabled: !!sel });
  const accounts = useAccounts();
  const pnl = useMemo(() => (accounts.data || []).filter((a) => !a.is_group && ["income", "expense"].includes(a.account_class)), [accounts.data]);
  const cc = useCostCenters();
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((b: any) => {
    const lines = b.rows.flatMap((r: any) => r.months.map((v: string, i: number) => ({ account_id: r.account_id, month: i + 1, amount: Number(v || 0) })).filter((l: any) => l.amount));
    const body = { name: b.name, year: b.year, cost_center_id: b.cost_center_id || null, notes: b.notes, lines };
    return b.id ? api.put(`/budgets/${b.id}`, body) : api.post("/budgets", body);
  }, { ok: "Presupuesto guardado", invalidate: ["budgets", "budget"], onDone: (r) => { setEdit(null); setSel(r.id); } });
  const approve = useAction(() => api.post(`/budgets/${sel}/approve`), { ok: "Presupuesto aprobado", invalidate: ["budgets", "budget"] });
  const openEdit = () => {
    const b = d.data;
    const rows: any = {};
    b.lines.forEach((l: any) => { rows[l.account_id] = rows[l.account_id] || { account_id: l.account_id, months: Array(12).fill("") }; rows[l.account_id].months[l.month - 1] = String(Number(l.amount)); });
    setEdit({ id: b.id, name: b.name, year: b.year, cost_center_id: b.cost_center_id, notes: b.notes, rows: Object.values(rows) });
  };
  const b = d.data;
  return (
    <div>
      <PageHeader title="Presupuestos" subtitle="Presupuesto mensual por cuenta y centro de costo vs. ejecución real" icon={<PiggyBank size={20} />}
        actions={<>
          <select className="input w-auto" value={sel || ""} onChange={(e) => setSel(Number(e.target.value))}>{list.data?.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.year})</option>)}</select>
          {b && b.state === "draft" && can("budgets.write") && <><button className="btn-secondary" onClick={openEdit}>Editar</button><button className="btn-secondary" onClick={() => approve.mutate(undefined)}><CheckCircle2 size={15} /> Aprobar</button></>}
          {can("budgets.write") && <button className="btn-primary" onClick={() => setEdit({ name: "", year: new Date().getFullYear(), rows: [] })}><Plus size={15} /> Nuevo</button>}
        </>} />
      {!list.data?.length && !list.isLoading && <p className="text-sm text-slate-500">No hay presupuestos registrados.</p>}
      {d.isLoading ? <Spinner /> : b && <>
        <div className="mb-4 grid gap-3 sm:grid-cols-4">
          <Kpi label="Estado" value={<StateBadge state={b.state} />} />
          <Kpi label="Presupuestado" value={num(b.totals.budget)} />
          <Kpi label="Ejecutado" value={num(b.totals.actual)} tone="accent" />
          <Kpi label="Ejecución" value={pct(Number(b.totals.budget) ? (Number(b.totals.actual) / Number(b.totals.budget)) * 100 : null)} tone="amber" />
        </div>
        <DataTable rows={b.rows} columns={[
          { key: "code", label: "Cuenta", render: (r) => <span><span className="font-mono text-xs">{r.code}</span> {r.name}</span> },
          { key: "class", label: "Tipo", render: (r) => (r.class === "income" ? "Ingreso" : "Gasto") },
          { key: "budget", label: "Presupuesto", align: "right", render: (r) => num(r.budget) },
          { key: "actual", label: "Real", align: "right", render: (r) => num(r.actual) },
          { key: "variance", label: "Variación", align: "right", render: (r) => <span className={(r.class === "expense" ? Number(r.variance) < 0 : Number(r.variance) > 0) ? "text-rose-600" : "text-emerald-600"}>{num(r.variance)}</span> },
          { key: "execution_pct", label: "% ejecución", render: (r) => (
            <div className="flex items-center gap-2"><div className="h-2 w-24 rounded-full bg-slate-100 dark:bg-slate-800"><div className={`h-2 rounded-full ${r.execution_pct > 100 ? (r.class === "expense" ? "bg-rose-500" : "bg-emerald-500") : "bg-brand-500"}`} style={{ width: `${Math.min(r.execution_pct || 0, 100)}%` }} /></div><span className="text-xs tabular-nums">{pct(r.execution_pct)}</span></div>) },
        ]} />
      </>}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar presupuesto" : "Nuevo presupuesto"} size="xl"
             footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && <>
          <div className="mb-3 grid gap-3 sm:grid-cols-3">
            <Field label="Nombre"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Año"><input type="number" className="input" value={edit.year} onChange={(e) => setEdit({ ...edit, year: Number(e.target.value) })} /></Field>
            <Field label="Centro de costo"><select className="input" value={edit.cost_center_id || ""} onChange={(e) => setEdit({ ...edit, cost_center_id: e.target.value ? Number(e.target.value) : null })}><option value="">Toda la empresa</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          </div>
          <div className="overflow-x-auto"><table className="min-w-full text-xs">
            <thead><tr><th className="th min-w-[240px]">Cuenta</th>{Array.from({ length: 12 }, (_, i) => <th key={i} className="th text-right">{monthName(i + 1)}</th>)}<th className="th" /></tr></thead>
            <tbody>{edit.rows.map((r: any, i: number) => (
              <tr key={i}><td className="td"><SearchSelect items={pnl} value={r.account_id} label={accLabel} onChange={(v) => { const rows = [...edit.rows]; rows[i] = { ...r, account_id: v }; setEdit({ ...edit, rows }); }} /></td>
                {r.months.map((v: string, m: number) => <td key={m} className="td p-1"><input className="input w-24 px-1.5 text-right text-xs" value={v} onChange={(e) => { const rows = [...edit.rows]; const months = [...r.months]; months[m] = e.target.value; rows[i] = { ...r, months }; setEdit({ ...edit, rows }); }} /></td>)}
                <td className="td"><button className="btn-ghost btn-sm" onClick={() => { const rows = [...edit.rows]; rows[i] = { ...r, months: Array(12).fill(r.months[0]) }; setEdit({ ...edit, rows }); }} title="Copiar enero a todos los meses">↔</button></td></tr>
            ))}</tbody></table></div>
          <button className="btn-ghost btn-sm mt-2" onClick={() => setEdit({ ...edit, rows: [...edit.rows, { account_id: null, months: Array(12).fill("") }] })}><Plus size={13} /> Agregar cuenta</button>
        </>}
      </Modal>
    </div>
  );
}

export function CostCenters() {
  const { can } = useAuth();
  const cc = useCostCenters();
  const [f, setF] = useState({ date_from: yearStart(), date_to: today() });
  const rep = useQuery({ queryKey: ["cc-report", f], queryFn: () => api.get<any>("/reports/cost-centers", f) });
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((c: any) => (c.id ? api.put(`/cost-centers/${c.id}`, c) : api.post("/cost-centers", c)), { ok: "Centro de costo guardado", invalidate: ["cost-centers", "cc-report"], onDone: () => setEdit(null) });
  return (
    <div>
      <PageHeader title="Centros de costos" subtitle="Resultado por área, sucursal o proyecto (asigne centros de costo en líneas de asientos y facturas)" icon={<Target size={20} />}
        actions={can("costcenters.write") && <button className="btn-primary" onClick={() => setEdit({ active: true })}><Plus size={15} /> Nuevo centro</button>} />
      <div className="mb-3 flex gap-2"><input type="date" className="input w-auto" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} /><input type="date" className="input w-auto" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} /></div>
      <DataTable rows={(cc.data || []).map((c: any) => ({ ...c, ...(rep.data?.rows.find((r: any) => r.id === c.id) || {}) }))} onRowClick={(c) => can("costcenters.write") && setEdit(c)} columns={[
        { key: "code", label: "Código" }, { key: "name", label: "Nombre" },
        { key: "income", label: "Ingresos", align: "right", render: (r) => num(r.income) }, { key: "cost", label: "Costo de ventas", align: "right", render: (r) => num(r.cost) },
        { key: "expenses", label: "Gastos", align: "right", render: (r) => num(r.expenses) },
        { key: "result", label: "Resultado", align: "right", render: (r) => <b className={Number(r.result) < 0 ? "text-rose-600" : ""}>{num(r.result)}</b> },
        { key: "active", label: "Estado", render: (r) => (r.active ? "Activo" : "Inactivo") }]} />
      <Modal open={!!edit} onClose={() => setEdit(null)} title="Centro de costo" size="sm" footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && <div className="space-y-3">
          <Field label="Código"><input className="input" value={edit.code || ""} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Nombre"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activo</label>
        </div>}
      </Modal>
    </div>
  );
}
