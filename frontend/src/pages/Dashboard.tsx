import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Banknote, Gauge, HandCoins, Landmark, Receipt, Scale, TrendingUp } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, Line, ComposedChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { ink, series } from "../lib/chart";
import { compact, money, monthName, num, pct, today } from "../lib/format";
import { useState } from "react";
import { Kpi, PageHeader, Spinner } from "../components/ui";

const tooltipStyle = () => ({ contentStyle: { borderRadius: 10, border: "1px solid #e2e8f0", fontSize: 12 }, formatter: (v: any) => money(v) });

export default function Dashboard() {
  const [asOf, setAsOf] = useState(today());
  const q = useQuery({ queryKey: ["dashboard", asOf], queryFn: () => api.get<any>("/reports/dashboard", { as_of: asOf }) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <p className="text-rose-600">{(q.error as any).message}</p>;
  const d = q.data;
  const k = d.kpis;
  const [c1, c2, c3] = series();
  const t = ink();
  const monthly = d.monthly.map((m: any) => ({ ...m, label: `${monthName(Number(m.month.slice(5)))} ${m.month.slice(2, 4)}`, income: Number(m.income), expense: Number(m.expense), result: Number(m.result) }));
  const aging = ["current", "d1_30", "d31_60", "d61_90", "d90_plus"].map((b, i) => ({
    name: ["Por vencer", "1-30", "31-60", "61-90", "+90"][i], cxc: Number(d.aging_receivable[b]), cxp: Number(d.aging_payable[b]) }));
  const mix = d.expense_mix.slice(0, 7).map((x: any) => ({ ...x, amount: Number(x.amount) }));
  return (
    <div>
      <PageHeader title="Panel financiero" subtitle={`Indicadores calculados en tiempo real desde la contabilidad`} icon={<Gauge size={20} />}
        actions={<label className="flex items-center gap-2 text-sm text-slate-500">Al <input type="date" className="input w-auto" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></label>} />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Efectivo y bancos" value={compact(k.cash)} sub={money(k.cash)} icon={<Landmark size={18} />} />
        <Kpi label="Ventas netas del año" value={compact(k.revenue_ytd)} sub={`Margen bruto ${pct(k.gross_margin)}`} icon={<TrendingUp size={18} />} tone="accent" />
        <Kpi label="Resultado del año" value={compact(k.net_income_ytd)} sub={`Margen neto ${pct(k.net_margin)} `} icon={<Scale size={18} />} tone={Number(k.net_income_ytd) >= 0 ? "emerald" : "rose"} />
        <Kpi label="Liquidez corriente" value={k.current_ratio ? `${k.current_ratio.toFixed(2)}×` : "—"} sub={`Capital de trabajo ${compact(k.working_capital)}`} icon={<Gauge size={18} />} tone="brand" />
        <Kpi label="Cuentas por cobrar" value={compact(k.receivable)} sub={<span className={Number(k.overdue_receivable) > 0 ? "text-amber-600" : ""}>Vencido {money(k.overdue_receivable)}</span>} icon={<HandCoins size={18} />} tone="amber" />
        <Kpi label="Cuentas por pagar" value={compact(k.payable)} sub={`Vencido ${money(k.overdue_payable)}`} icon={<Receipt size={18} />} tone="rose" />
        <Kpi label="Utilidad bruta del año" value={compact(k.gross_profit_ytd)} icon={<Banknote size={18} />} tone="emerald" />
        <Kpi label="Asientos en borrador" value={String(k.draft_entries ?? 0)} sub={<Link className="text-brand-600 hover:underline" to="/asientos?state=draft">Revisar</Link>} icon={<AlertTriangle size={18} />} tone="amber" />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <h3 className="mb-1 font-semibold">Ingresos vs. costos y gastos — últimos 12 meses</h3>
          <p className="mb-3 text-xs text-slate-500">La línea muestra el resultado mensual</p>
          <div className="h-72">
            <ResponsiveContainer>
              <ComposedChart data={monthly} barGap={2} margin={{ left: 8, right: 8 }}>
                <CartesianGrid vertical={false} stroke={t.grid} />
                <XAxis dataKey="label" tick={{ fill: t.text, fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tickFormatter={(v) => compact(v).replace("C$ ", "")} tick={{ fill: t.text, fontSize: 11 }} axisLine={false} tickLine={false} width={56} />
                <Tooltip {...tooltipStyle()} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="income" name="Ingresos" fill={c1} radius={[4, 4, 0, 0]} maxBarSize={22} />
                <Bar dataKey="expense" name="Costos y gastos" fill={c2} radius={[4, 4, 0, 0]} maxBarSize={22} />
                <Line dataKey="result" name="Resultado" stroke={c3} strokeWidth={2} dot={{ r: 4 }} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card p-4">
          <h3 className="mb-3 font-semibold">Saldos de cajas y bancos</h3>
          <ul className="divide-y divide-slate-100 dark:divide-slate-800">
            {d.banks.map((b: any) => (
              <li key={b.id} className="flex items-center justify-between py-2 text-sm">
                <span className="truncate pr-2">{b.name}</span>
                <span className="text-right tabular-nums"><span className="font-medium">{money(b.balance_currency, b.currency_code)}</span>
                  {b.currency_code !== "NIO" && <span className="block text-xs text-slate-500">{money(b.balance_nio)}</span>}</span>
              </li>
            ))}
          </ul>
          <Link to="/bancos" className="mt-2 inline-block text-xs text-brand-600 hover:underline">Ver cajas y bancos →</Link>
        </div>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <h3 className="mb-3 font-semibold">Antigüedad de saldos (C$)</h3>
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={aging} barGap={2}>
                <CartesianGrid vertical={false} stroke={t.grid} />
                <XAxis dataKey="name" tick={{ fill: t.text, fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tickFormatter={(v) => compact(v).replace("C$ ", "")} tick={{ fill: t.text, fontSize: 11 }} axisLine={false} tickLine={false} width={56} />
                <Tooltip {...tooltipStyle()} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="cxc" name="Por cobrar" fill={c1} radius={[4, 4, 0, 0]} maxBarSize={28} />
                <Bar dataKey="cxp" name="Por pagar" fill={c2} radius={[4, 4, 0, 0]} maxBarSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card p-4">
          <h3 className="mb-3 font-semibold">Gastos del año por grupo</h3>
          <div className="space-y-2.5">
            {mix.map((m: any) => {
              const max = mix[0]?.amount || 1;
              return (
                <div key={m.name}>
                  <div className="flex justify-between text-xs"><span className="truncate pr-2">{m.name}</span><span className="tabular-nums text-slate-500">{compact(m.amount)}</span></div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100 dark:bg-slate-800"><div className="h-2 rounded-full" style={{ width: `${(m.amount / max) * 100}%`, background: c1 }} /></div>
                </div>
              );
            })}
          </div>
          <h3 className="mb-2 mt-6 font-semibold">Principales saldos de clientes</h3>
          <ul className="text-sm">
            {d.top_customers.map((c: any) => <li key={c.partner} className="flex justify-between py-1"><span className="truncate pr-2">{c.partner}</span><span className="tabular-nums">{money(c.total)}</span></li>)}
          </ul>
        </div>
      </div>
    </div>
  );
}
