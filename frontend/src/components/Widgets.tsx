import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ink, series } from "../lib/chart";
import { compact, money, monthName, num, pct } from "../lib/format";

export type WidgetMeta = { key: string; name: string; kind: "kpi" | "chart" | "list"; category: string; fmt?: string; sizes: number[]; allowed?: boolean };

const tip = () => ({ contentStyle: { borderRadius: 10, border: "1px solid #e2e8f0", fontSize: 12 }, formatter: (v: any) => money(v) });
const axis = (t: any) => ({ tick: { fill: t.text, fontSize: 11 }, axisLine: false, tickLine: false });

function Kpi({ meta, v }: { meta: WidgetMeta; v: any }) {
  const n = Number(v);
  const text = v === null || v === undefined ? "—"
    : meta.fmt === "money" ? compact(v) : meta.fmt === "pct" ? pct(v) : meta.fmt === "ratio" ? `${n.toFixed(2)}×` : num(v).replace(/[.,]00$/, "");
  const tone = meta.key.includes("overdue") && n > 0 ? "text-amber-600" : meta.key === "net_income_ytd" && n < 0 ? "text-rose-600" : "";
  return (
    <div className="flex h-full flex-col justify-center">
      <p className={`text-2xl font-semibold tabular-nums tracking-tight ${tone}`}>{text}</p>
      {meta.fmt === "money" && <p className="mt-0.5 text-xs tabular-nums text-slate-500">{money(v)}</p>}
    </div>
  );
}

function Monthly({ v, resultOnly }: { v: any[]; resultOnly?: boolean }) {
  const [c1, c2, c3] = series();
  const t = ink();
  const data = v.map((m) => ({ label: `${monthName(Number(m.month.slice(5)))} ${m.month.slice(2, 4)}`, income: Number(m.income), expense: Number(m.expense), result: Number(m.result) }));
  return (
    <div className="h-64">
      <ResponsiveContainer>
        {resultOnly ? (
          <BarChart data={data} margin={{ left: 4, right: 4 }}>
            <CartesianGrid vertical={false} stroke={t.grid} />
            <XAxis dataKey="label" {...axis(t)} />
            <YAxis tickFormatter={(x) => compact(x).replace("C$ ", "")} width={52} {...axis(t)} />
            <Tooltip {...tip()} />
            <Bar dataKey="result" name="Resultado" radius={[4, 4, 0, 0]} maxBarSize={26}>
              {data.map((d, i) => <Cell key={i} fill={d.result >= 0 ? c3 : c2} />)}
            </Bar>
          </BarChart>
        ) : (
          <ComposedChart data={data} barGap={2} margin={{ left: 4, right: 4 }}>
            <CartesianGrid vertical={false} stroke={t.grid} />
            <XAxis dataKey="label" {...axis(t)} />
            <YAxis tickFormatter={(x) => compact(x).replace("C$ ", "")} width={52} {...axis(t)} />
            <Tooltip {...tip()} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Bar dataKey="income" name="Ingresos" fill={c1} radius={[4, 4, 0, 0]} maxBarSize={20} />
            <Bar dataKey="expense" name="Costos y gastos" fill={c2} radius={[4, 4, 0, 0]} maxBarSize={20} />
            <Line dataKey="result" name="Resultado" stroke={c3} strokeWidth={2} dot={{ r: 3 }} />
          </ComposedChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

function Aging({ v }: { v: any }) {
  const [c1, c2] = series();
  const t = ink();
  const data = ["current", "d1_30", "d31_60", "d61_90", "d90_plus"].map((b, i) => ({
    name: ["Por vencer", "1-30", "31-60", "61-90", "+90"][i], cxc: Number(v.receivable[b]), cxp: Number(v.payable[b]) }));
  return (
    <div className="h-64">
      <ResponsiveContainer>
        <BarChart data={data} barGap={2}>
          <CartesianGrid vertical={false} stroke={t.grid} />
          <XAxis dataKey="name" {...axis(t)} />
          <YAxis tickFormatter={(x) => compact(x).replace("C$ ", "")} width={52} {...axis(t)} />
          <Tooltip {...tip()} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="cxc" name="Por cobrar" fill={c1} radius={[4, 4, 0, 0]} maxBarSize={28} />
          <Bar dataKey="cxp" name="Por pagar" fill={c2} radius={[4, 4, 0, 0]} maxBarSize={28} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function BarList({ rows }: { rows: { name: string; value: number; sub?: string }[] }) {
  const [c1] = series();
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1);
  if (!rows.length) return <p className="py-6 text-center text-sm text-slate-400">Sin datos</p>;
  return (
    <div className="space-y-2.5">
      {rows.map((r) => (
        <div key={r.name}>
          <div className="flex justify-between gap-2 text-xs"><span className="truncate">{r.name}</span>
            <span className="shrink-0 text-right tabular-nums text-slate-600 dark:text-slate-300">{r.sub || money(r.value)}</span></div>
          <div className="mt-1 h-2 rounded-full bg-slate-100 dark:bg-slate-800"><div className="h-2 rounded-full" style={{ width: `${(Math.abs(r.value) / max) * 100}%`, background: c1 }} /></div>
        </div>
      ))}
    </div>
  );
}

export function WidgetBody({ meta, value }: { meta: WidgetMeta; value: any }) {
  if (value === undefined) return <p className="py-6 text-center text-sm text-slate-400">Su rol no tiene acceso a este indicador.</p>;
  if (meta.kind === "kpi") return <Kpi meta={meta} v={value} />;
  switch (meta.key) {
    case "monthly_pnl": return <Monthly v={value} />;
    case "monthly_result": return <Monthly v={value} resultOnly />;
    case "aging": return <Aging v={value} />;
    case "banks": return <BarList rows={value.map((b: any) => ({ name: b.name, value: Number(b.balance_nio),
      sub: b.currency_code !== "NIO" ? `${money(b.balance_currency, b.currency_code)} · ${money(b.balance_nio)}` : money(b.balance_nio) }))} />;
    case "expense_mix": return <BarList rows={value.slice(0, 8).map((x: any) => ({ name: x.name, value: Number(x.amount) }))} />;
    case "top_customers":
    case "top_suppliers": return <BarList rows={value.map((x: any) => ({ name: x.partner, value: Number(x.total) }))} />;
    default: return <pre className="text-xs">{JSON.stringify(value).slice(0, 200)}</pre>;
  }
}
