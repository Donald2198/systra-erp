import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Banknote, Gauge, Landmark, LineChart, Plus, TrendingUp, Trash2 } from "lucide-react";
import { useState } from "react";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ink, series } from "../lib/chart";
import { compact, fdate, money, num, pct, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useBanks } from "../lib/hooks";
import { Badge, Confirm, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";

const fmtValue = (v: any, f: string) =>
  v === null || v === undefined ? "—" : f === "%" ? pct(v) : f === "x" ? `${Number(v).toFixed(2)}x` : f === "d" ? `${Math.round(v)} días` : money(v);

function health(it: any): "emerald" | "amber" | "slate" {
  if (it.value === null || it.value === undefined) return "slate";
  if (it.good !== undefined) return it.value >= it.good ? "emerald" : "amber";
  if (it.good_max !== undefined) return it.value <= it.good_max ? "emerald" : "amber";
  return "slate";
}

/** Indicadores financieros calculados desde el balance y el estado de resultados. */
export function FinanceAnalysis() {
  const [asOf, setAsOf] = useState(today());
  const [from, setFrom] = useState("");
  const q = useQuery({ queryKey: ["finance-analysis", asOf, from], queryFn: () => api.get<any>("/finance/analysis", { as_of: asOf, date_from: from || undefined }) });
  const presets: [string, () => string][] = [["Últimos 12 meses", () => ""], ["Este año", () => `${asOf.slice(0, 4)}-01-01`], ["Este mes", () => `${asOf.slice(0, 7)}-01`],
    ["Trimestre", () => { const m = Number(asOf.slice(5, 7)); const qm = String(Math.floor((m - 1) / 3) * 3 + 1).padStart(2, "0"); return `${asOf.slice(0, 4)}-${qm}-01`; }]];
  const d = q.data;
  return (
    <div>
      <PageHeader title="Indicadores Financieros" subtitle="Razones financieras calculadas con los saldos contables reales del período seleccionado" icon={<Gauge size={20} />}
        actions={<div className="flex flex-wrap items-center gap-2 text-sm">
          <select className="input w-auto" value={presets.findIndex(([, f]) => f() === from)} onChange={(e) => { const i = Number(e.target.value); if (i >= 0) setFrom(presets[i][1]()); }}>
            {presets.map(([l], i) => <option key={l} value={i}>{l}</option>)}<option value={-1} disabled>Personalizado</option></select>
          <label className="flex items-center gap-1">Desde <input type="date" className="input w-auto" value={from || q.data?.period_from || ""} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="flex items-center gap-1">Corte <input type="date" className="input w-auto" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></label>
        </div>} />
      {q.isLoading || !d ? <Spinner /> : <>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label="Efectivo y bancos" value={money(d.base.cash)} icon={<Banknote size={18} />} />
          <Kpi label="Activo total" value={money(d.base.total_assets)} tone="accent" />
          <Kpi label="Pasivo total" value={money(d.base.total_liabilities)} tone="amber" />
          <Kpi label="Utilidad neta del período" value={money(d.base.net_income)} sub={`${fdate(d.period_from)} al ${fdate(d.as_of)}`} tone="emerald" />
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          {d.groups.map((g: any) => (
            <div key={g.key} className="card p-4">
              <h3 className="mb-3 font-semibold">{g.title}</h3>
              <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                {g.items.map((it: any) => (
                  <li key={it.key} className="flex items-center justify-between gap-3 py-2">
                    <div className="min-w-0"><p className="text-sm font-medium">{it.label}</p><p className="text-xs text-slate-500">{it.help}</p></div>
                    <Badge color={health(it)}>{fmtValue(it.value, it.fmt)}</Badge>
                  </li>))}
              </ul>
            </div>))}
        </div>
        <p className="mt-3 text-xs text-slate-500">Las referencias (verde/ámbar) son orientativas y varían por sector; ajústelas con su contador.</p>
      </>}
    </div>
  );
}

/** Flujo de caja proyectado semanal. */
export function CashForecast() {
  const { can } = useAuth();
  const [start, setStart] = useState(today());
  const [weeks, setWeeks] = useState(13);
  const [sel, setSel] = useState<any>(null);
  const [plan, setPlan] = useState<any>(null);
  const q = useQuery({ queryKey: ["forecast", start, weeks], queryFn: () => api.get<any>("/finance/forecast", { start, weeks }) });
  const items = useQuery({ queryKey: ["cash-plan"], queryFn: () => api.get<any[]>("/finance/plan") });
  const save = useAction((p: any) => (p.id ? api.put(`/finance/plan/${p.id}`, p) : api.post("/finance/plan", p)), { ok: "Partida guardada", invalidate: ["cash-plan", "forecast"], onDone: () => setPlan(null) });
  const del = useAction((id: number) => api.del(`/finance/plan/${id}`), { ok: "Partida eliminada", invalidate: ["cash-plan", "forecast"], onDone: () => setPlan(null) });
  const d = q.data;
  const [c1, c2, c3] = series();
  const t = ink();
  const data = (d?.weeks || []).map((w: any) => ({ label: `S${w.week} ${fdate(w.from).slice(0, 5)}`, entradas: Number(w.collections) + Number(w.plan_in),
    salidas: -(Number(w.payments) + Number(w.plan_out)), saldo: Number(w.closing) }));
  return (
    <div>
      <PageHeader title="Flujo de caja proyectado" subtitle="Saldo real de cajas y bancos + cobros y pagos por vencimiento + partidas planificadas" icon={<LineChart size={20} />}
        actions={<>
          <input type="date" className="input w-auto" value={start} onChange={(e) => setStart(e.target.value)} />
          <select className="input w-auto" value={weeks} onChange={(e) => setWeeks(Number(e.target.value))}>{[4, 8, 13, 26, 52].map((w) => <option key={w} value={w}>{w} semanas</option>)}</select>
          {can("finance.write") && <button className="btn-primary" onClick={() => setPlan({ date: today(), description: "", direction: "out", amount: "", recurrence: "none", category: "otros", active: true })}><Plus size={15} /> Partida planificada</button>}
        </>} />
      {q.isLoading || !d ? <Spinner /> : <>
        {d.shortfall && <div className="card mb-4 flex items-center gap-2 border-l-4 border-l-rose-500 p-3 text-sm"><AlertTriangle size={16} className="text-rose-500" />
          Déficit proyectado: el saldo llega a {money(d.min_balance)} en la semana {d.min_week}. Considere usar su línea de crédito o reprogramar pagos.</div>}
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label="Saldo inicial" value={money(d.opening)} />
          <Kpi label="Entradas esperadas" value={money(Number(d.totals.collections) + Number(d.totals.plan_in))} tone="emerald" />
          <Kpi label="Salidas esperadas" value={money(Number(d.totals.payments) + Number(d.totals.plan_out))} tone="rose" />
          <Kpi label={`Saldo al ${fdate(d.end)}`} value={money(d.closing)} tone={Number(d.closing) < 0 ? "rose" : "accent"} />
        </div>
        <div className="card mb-4 p-4"><div className="h-72"><ResponsiveContainer>
          <ComposedChart data={data} margin={{ left: 8, right: 8 }}>
            <CartesianGrid vertical={false} stroke={t.grid} />
            <XAxis dataKey="label" tick={{ fill: t.text, fontSize: 10 }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={(v) => compact(v).replace("C$ ", "")} tick={{ fill: t.text, fontSize: 11 }} axisLine={false} tickLine={false} width={56} />
            <Tooltip formatter={(v: any) => money(v)} contentStyle={{ borderRadius: 10, fontSize: 12 }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <ReferenceLine y={0} stroke={t.text} />
            <Bar dataKey="entradas" name="Entradas" fill={c3} radius={[4, 4, 0, 0]} maxBarSize={20} />
            <Bar dataKey="salidas" name="Salidas" fill={c2} radius={[0, 0, 4, 4]} maxBarSize={20} />
            <Line dataKey="saldo" name="Saldo proyectado" stroke={c1} strokeWidth={2} dot={{ r: 3 }} />
          </ComposedChart></ResponsiveContainer></div></div>
        <DataTable rows={d.weeks} searchable={false} pageSize={60} onRowClick={setSel} columns={[
          { key: "week", label: "Semana", render: (w) => `${w.week}: ${fdate(w.from)} – ${fdate(w.to)}` },
          { key: "opening", label: "Saldo inicial", align: "right", render: (w) => num(w.opening) },
          { key: "collections", label: "Cobros CxC", align: "right", render: (w) => num(w.collections) },
          { key: "plan_in", label: "Otras entradas", align: "right", render: (w) => num(w.plan_in) },
          { key: "payments", label: "Pagos CxP", align: "right", render: (w) => num(w.payments) },
          { key: "plan_out", label: "Otras salidas", align: "right", render: (w) => num(w.plan_out) },
          { key: "closing", label: "Saldo final", align: "right", render: (w) => <span className={Number(w.closing) < 0 ? "font-semibold text-rose-600" : "font-semibold"}>{num(w.closing)}</span> },
        ]} />
        <h3 className="mb-2 mt-6 font-semibold">Partidas planificadas</h3>
        <DataTable rows={items.data || []} onRowClick={(p) => can("finance.write") && setPlan({ ...p, amount: String(p.amount) })} columns={[
          { key: "date", label: "Fecha", render: (p) => fdate(p.date) }, { key: "description", label: "Descripción" }, { key: "category", label: "Categoría" },
          { key: "direction", label: "Tipo", render: (p) => (p.direction === "in" ? <Badge color="emerald">Entrada</Badge> : <Badge color="rose">Salida</Badge>) },
          { key: "recurrence", label: "Repetición", render: (p) => (p.recurrence === "monthly" ? "Mensual" : "Única") },
          { key: "amount", label: "Monto C$", align: "right", render: (p) => num(p.amount) },
          { key: "active", label: "Activa", render: (p) => (p.active ? "Sí" : "No") }]} />
      </>}
      <Modal open={!!sel} onClose={() => setSel(null)} title={sel ? `Semana ${sel.week}: ${fdate(sel.from)} – ${fdate(sel.to)}` : ""} size="lg">
        {sel && (sel.details.length ? <table className="min-w-full text-sm"><tbody>{sel.details.map((x: any, i: number) => (
          <tr key={i} className="border-b border-slate-100 dark:border-slate-800"><td className="py-1.5 pr-2">{fdate(x.date)}</td>
            <td className="pr-2">{x.label}{x.overdue && <Badge color="amber">vencido</Badge>}</td>
            <td className="pr-2 text-xs text-slate-500">{({ collections: "Cobro", payments: "Pago", plan_in: "Entrada plan.", plan_out: "Salida plan." } as any)[x.type]}</td>
            <td className={`text-right tabular-nums ${x.type === "payments" || x.type === "plan_out" ? "text-rose-600" : "text-emerald-600"}`}>{num(x.amount)}</td></tr>))}</tbody></table>
          : <p className="text-sm text-slate-500">Sin movimientos esperados en esta semana.</p>)}
      </Modal>
      <Modal open={!!plan} onClose={() => setPlan(null)} title={plan?.id ? "Editar partida" : "Nueva partida planificada"}
        footer={<>{plan?.id && <button className="btn-danger mr-auto" onClick={() => del.mutate(plan.id)}><Trash2 size={14} /> Eliminar</button>}
          <button className="btn-secondary" onClick={() => setPlan(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate({ ...plan, amount: Number(plan.amount) })}>Guardar</button></>}>
        {plan && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Descripción" className="sm:col-span-2"><input className="input" value={plan.description} onChange={(e) => setPlan({ ...plan, description: e.target.value })} /></Field>
          <Field label="Fecha"><input type="date" className="input" value={plan.date} onChange={(e) => setPlan({ ...plan, date: e.target.value })} /></Field>
          <Field label="Monto (C$)"><input className="input" value={plan.amount} onChange={(e) => setPlan({ ...plan, amount: e.target.value })} /></Field>
          <Field label="Tipo"><select className="input" value={plan.direction} onChange={(e) => setPlan({ ...plan, direction: e.target.value })}><option value="in">Entrada</option><option value="out">Salida</option></select></Field>
          <Field label="Repetición"><select className="input" value={plan.recurrence} onChange={(e) => setPlan({ ...plan, recurrence: e.target.value })}><option value="none">Única</option><option value="monthly">Mensual (mismo día)</option></select></Field>
          <Field label="Categoría"><input className="input" value={plan.category} onChange={(e) => setPlan({ ...plan, category: e.target.value })} /></Field>
          <label className="flex items-center gap-2 self-end text-sm"><input type="checkbox" checked={plan.active} onChange={(e) => setPlan({ ...plan, active: e.target.checked })} /> Activa</label>
        </div>}
      </Modal>
    </div>
  );
}

/** Líneas de crédito, préstamos o inversiones. */
export function Instruments({ group }: { group: "credit" | "investment" }) {
  const { can } = useAuth();
  const kinds = group === "credit" ? ["credit_line", "loan"] : ["investment"];
  const q = useQuery({ queryKey: ["instruments"], queryFn: () => api.get<any>("/finance/instruments") });
  const accounts = useAccounts();
  const banks = useBanks();
  const [edit, setEdit] = useState<any>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [mv, setMv] = useState<any>(null);
  const [closeOne, setCloseOne] = useState(false);
  const det = useQuery({ queryKey: ["instrument", sel], queryFn: () => api.get<any>(`/finance/instruments/${sel}`), enabled: !!sel });
  const save = useAction((i: any) => (i.id ? api.put(`/finance/instruments/${i.id}`, i) : api.post("/finance/instruments", i)),
    { ok: "Instrumento guardado", invalidate: ["instruments", "instrument"], onDone: (r) => { setEdit(null); setSel(r.id); } });
  const addMv = useAction((m: any) => api.post(`/finance/instruments/${sel}/movements`, m), { ok: "Movimiento contabilizado", invalidate: ["instruments", "instrument", "entries", "banks"], onDone: () => setMv(null) });
  const toggle = useAction(() => api.post(`/finance/instruments/${sel}/close`), { ok: "Estado actualizado", invalidate: ["instruments", "instrument"], onDone: () => setCloseOne(false) });
  const rows = (q.data?.items || []).filter((i: any) => kinds.includes(i.kind));
  const tot = q.data?.totals_nio;
  const d = det.data;
  const title = group === "credit" ? "Créditos y préstamos" : "Inversiones";
  const accFilter = (cls: string) => (accounts.data || []).filter((a) => !a.is_group && a.account_class === cls);
  return (
    <div>
      <PageHeader title={title} subtitle={group === "credit" ? "Líneas de crédito y préstamos bancarios: cupo, desembolsos, abonos e intereses contabilizados" : "Depósitos a plazo e inversiones: aportes, rendimientos y vencimientos contabilizados"}
        icon={group === "credit" ? <Landmark size={20} /> : <TrendingUp size={20} />}
        actions={can("finance.write") && <button className="btn-primary" onClick={() => setEdit({ kind: kinds[0], name: "", currency_code: "NIO", limit_amount: "", rate: "", start_date: today() })}><Plus size={15} /> Nuevo</button>} />
      {tot && <div className="mb-4 grid gap-3 sm:grid-cols-3">
        {group === "credit" ? <><Kpi label="Deuda bancaria vigente (C$)" value={money(tot.debt)} tone="amber" /><Kpi label="Crédito disponible (C$)" value={money(tot.credit_available)} tone="emerald" /></>
          : <Kpi label="Inversiones vigentes (C$)" value={money(tot.investments)} tone="emerald" />}
        <Kpi label="Instrumentos" value={rows.length} />
      </div>}
      {q.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(r) => setSel(r.id)} columns={[
        { key: "name", label: "Nombre", render: (r) => <span><span className="font-medium">{r.name}</span><span className="block text-xs text-slate-500">{r.institution} {r.reference && `· ${r.reference}`}</span></span> },
        { key: "kind_label", label: "Tipo" },
        { key: "rate", label: "Tasa", align: "right", render: (r) => `${Number(r.rate)}%` },
        ...(group === "credit" ? [{ key: "limit_amount", label: "Cupo / monto", align: "right" as const, render: (r: any) => money(r.limit_amount, r.currency_code) },
          { key: "usage_pct", label: "Uso", render: (r: any) => r.usage_pct === null ? "—" : <div className="flex items-center gap-2"><div className="h-2 w-20 rounded-full bg-slate-100 dark:bg-slate-800"><div className="h-2 rounded-full bg-brand-500" style={{ width: `${Math.min(r.usage_pct, 100)}%` }} /></div><span className="text-xs">{pct(r.usage_pct)}</span></div> }] : []),
        { key: "balance", label: group === "credit" ? "Saldo adeudado" : "Capital invertido", align: "right", render: (r) => <b>{money(r.balance, r.currency_code)}</b> },
        { key: "maturity_date", label: "Vence", render: (r) => r.maturity_date ? <span>{fdate(r.maturity_date)}{r.days_to_maturity !== null && r.days_to_maturity <= 30 && r.state === "active" && <Badge color="amber">{r.days_to_maturity < 0 ? "vencido" : `${r.days_to_maturity} d`}</Badge>}</span> : "—" },
        { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> }]} />}
      <Modal open={!!sel} onClose={() => setSel(null)} title={d?.name || "Instrumento"} size="lg"
        footer={d && can("finance.write") && <>
          <button className="btn-secondary mr-auto" onClick={() => setCloseOne(true)}>{d.state === "active" ? "Cerrar instrumento" : "Reactivar"}</button>
          <button className="btn-secondary" onClick={() => { setEdit({ ...d, limit_amount: String(d.limit_amount), rate: String(d.rate) }); }}>Editar</button>
          {d.state === "active" && <button className="btn-primary" onClick={() => setMv({ kind: Object.keys(d.move_kinds)[0], date: today(), amount: "", bank_account_id: null })}><Plus size={15} /> Registrar movimiento</button>}</>}>
        {!d ? <Spinner /> : <>
          <div className="mb-4 grid gap-3 sm:grid-cols-3">
            <Kpi label={d.kind === "investment" ? "Capital" : "Saldo adeudado"} value={money(d.balance, d.currency_code)} />
            {d.kind === "credit_line" ? <Kpi label="Disponible" value={money(d.available, d.currency_code)} tone="emerald" /> : <Kpi label="Interés mensual estimado" value={money(d.monthly_interest_estimate, d.currency_code)} tone="amber" />}
            <Kpi label={d.kind === "investment" ? "Rendimientos cobrados" : "Intereses pagados"} value={money(d.interest_total, d.currency_code)} tone="accent" />
          </div>
          <p className="mb-3 text-xs text-slate-500">Cuenta contable: {d.account_code} {d.account_name} · Inicio {fdate(d.start_date)}{d.maturity_date && ` · Vence ${fdate(d.maturity_date)}`}</p>
          <DataTable rows={d.movements} searchable={false} dense columns={[
            { key: "date", label: "Fecha", render: (m) => fdate(m.date) }, { key: "kind_label", label: "Movimiento" }, { key: "description", label: "Descripción" },
            { key: "amount", label: "Monto", align: "right", render: (m) => money(m.amount, d.currency_code) },
            { key: "entry_id", label: "Asiento", render: (m) => m.entry_id && <a className="text-brand-600 hover:underline" href={`/asientos/${m.entry_id}`}>Ver</a> }]} />
        </>}
      </Modal>
      <Modal open={!!mv} onClose={() => setMv(null)} title="Registrar movimiento" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setMv(null)}>Cancelar</button><button className="btn-primary" disabled={addMv.isPending} onClick={() => addMv.mutate({ ...mv, amount: Number(mv.amount) })}>Contabilizar</button></>}>
        {mv && d && <div className="space-y-3">
          <Field label="Movimiento"><select className="input" value={mv.kind} onChange={(e) => setMv({ ...mv, kind: e.target.value })}>{Object.entries(d.move_kinds).map(([k, v]: any) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Fecha"><input type="date" className="input" value={mv.date} onChange={(e) => setMv({ ...mv, date: e.target.value })} /></Field>
          <Field label={`Monto (${d.currency_code})`}><input className="input" value={mv.amount} onChange={(e) => setMv({ ...mv, amount: e.target.value })} /></Field>
          <Field label="Caja o banco"><select className="input" value={mv.bank_account_id || ""} onChange={(e) => setMv({ ...mv, bank_account_id: Number(e.target.value) })}><option value="">Seleccionar…</option>{(banks.data || []).filter((b: any) => b.currency_code === d.currency_code).map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Descripción (opcional)"><input className="input" value={mv.description || ""} onChange={(e) => setMv({ ...mv, description: e.target.value })} /></Field>
          <p className="text-xs text-slate-500">Se genera y contabiliza el asiento automáticamente contra la caja o banco elegido.</p>
        </div>}
      </Modal>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar instrumento" : "Nuevo instrumento"}
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate({ ...edit, limit_amount: Number(edit.limit_amount || 0), rate: Number(edit.rate || 0), maturity_date: edit.maturity_date || null, account_id: edit.account_id || null, interest_account_id: edit.interest_account_id || null })}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Tipo"><select className="input" disabled={!!edit.id} value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value, account_id: null, interest_account_id: null })}>{kinds.map((k) => <option key={k} value={k}>{q.data?.kinds?.[k]}</option>)}</select></Field>
          <Field label="Nombre"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Institución"><input className="input" value={edit.institution || ""} onChange={(e) => setEdit({ ...edit, institution: e.target.value })} /></Field>
          <Field label="N.º contrato / certificado"><input className="input" value={edit.reference || ""} onChange={(e) => setEdit({ ...edit, reference: e.target.value })} /></Field>
          <Field label="Moneda"><select className="input" value={edit.currency_code} onChange={(e) => setEdit({ ...edit, currency_code: e.target.value })}><option value="NIO">Córdobas (NIO)</option><option value="USD">Dólares (USD)</option></select></Field>
          <Field label={edit.kind === "credit_line" ? "Cupo autorizado" : "Monto pactado"}><input className="input" value={edit.limit_amount} onChange={(e) => setEdit({ ...edit, limit_amount: e.target.value })} /></Field>
          <Field label="Tasa nominal anual (%)"><input className="input" value={edit.rate} onChange={(e) => setEdit({ ...edit, rate: e.target.value })} /></Field>
          <Field label="Fecha de inicio"><input type="date" className="input" value={edit.start_date} onChange={(e) => setEdit({ ...edit, start_date: e.target.value })} /></Field>
          <Field label="Vencimiento"><input type="date" className="input" value={edit.maturity_date || ""} onChange={(e) => setEdit({ ...edit, maturity_date: e.target.value })} /></Field>
          <Field label="Cuenta del instrumento" hint={`Por defecto ${q.data?.defaults?.[edit.kind]?.[0]}`}><SearchSelect items={accFilter(edit.kind === "investment" ? "asset" : "liability")} value={edit.account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, account_id: v })} /></Field>
          <Field label={edit.kind === "investment" ? "Cuenta de rendimientos" : "Cuenta de gasto por intereses"} hint={`Por defecto ${q.data?.defaults?.[edit.kind]?.[1]}`}><SearchSelect items={accFilter(edit.kind === "investment" ? "income" : "expense")} value={edit.interest_account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, interest_account_id: v })} /></Field>
          <Field label="Notas" className="sm:col-span-2"><input className="input" value={edit.notes || ""} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Confirm open={closeOne} title={d?.state === "active" ? "Cerrar instrumento" : "Reactivar instrumento"} text={d?.state === "active" ? "Solo se puede cerrar con saldo en cero. Ya no admitirá movimientos." : "El instrumento volverá a admitir movimientos."}
        onClose={() => setCloseOne(false)} onConfirm={() => toggle.mutate(undefined)} />
    </div>
  );
}
