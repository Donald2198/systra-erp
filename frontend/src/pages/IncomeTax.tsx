import { useQuery } from "@tanstack/react-query";
import { Calculator, CheckCircle2, ExternalLink, Info } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, monthName, num } from "../lib/format";
import { useAction } from "../lib/hooks";
import { Badge, Confirm, PageHeader, Spinner } from "../components/ui";

export default function IncomeTax() {
  const { can } = useAuth();
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [confirm, setConfirm] = useState<null | { kind: "advance"; month: number; amount: number } | { kind: "annual" }>(null);
  const adv = useQuery({ queryKey: ["ir-advances", year], queryFn: () => api.get<any[]>(`/income-tax/advances?year=${year}`) });
  const ann = useQuery({ queryKey: ["ir-annual", year], queryFn: () => api.get<any>(`/income-tax/annual?year=${year}`) });
  const inv = ["ir-advances", "ir-annual", "entries", "dashboard"];
  const postAdv = useAction((m: number) => api.post("/income-tax/advances", { year, month: m }), { ok: (r) => `Anticipo contabilizado (${r.number})`, invalidate: inv, onDone: () => setConfirm(null) });
  const postAnn = useAction(() => api.post("/income-tax/annual", { year }), { ok: (r) => `Liquidación IR registrada (${r.number})`, invalidate: inv, onDone: () => setConfirm(null) });
  const canPost = can("entries.post");
  const rows = adv.data || [];
  const totalAdv = rows.reduce((s, r) => s + (r.entry_id ? Number(r.amount) : 0), 0);
  const a = ann.data;
  return (
    <div>
      <PageHeader title="Impuesto sobre la renta (IR)" subtitle="Anticipos mensuales (pago mínimo sobre ingresos brutos) y liquidación anual" icon={<Calculator size={20} />}
        actions={<select className="input w-32" value={year} onChange={(e) => setYear(Number(e.target.value))}>
          {[thisYear + 1, thisYear, thisYear - 1, thisYear - 2].map((y) => <option key={y} value={y}>{y}</option>)}</select>} />
      <div className="mb-4 flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-900/20 dark:text-amber-200">
        <Info size={16} className="mt-0.5 shrink-0" />
        <p>Tasas configurables en Ajustes de la empresa (IR {a?.ir_rate ?? 30}% sobre renta neta, anticipo {rows[0]?.rate ?? 1}% sobre ingresos brutos). Son valores por defecto que su contador debe confirmar según la Ley de Concepción Fiscal vigente. El IR anual es el mayor entre el 30% de la renta neta y la suma de anticipos (pago mínimo definitivo).</p>
      </div>

      <div className="card mb-5 p-4">
        <h3 className="mb-3 font-semibold">Anticipos mensuales {year}</h3>
        {adv.isLoading ? <Spinner /> : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Mes</th><th>Fecha de registro</th><th className="text-right">Ingresos brutos</th><th className="text-right">Tasa</th><th className="text-right">Anticipo</th><th>Asiento</th><th></th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.month}>
                    <td>{monthName(r.month)} {year}</td><td>{fdate(r.date)}</td>
                    <td className="text-right tabular-nums">{money(r.base)}</td><td className="text-right">{num(r.rate)}%</td>
                    <td className="text-right tabular-nums font-medium">{money(r.amount)}</td>
                    <td>{r.entry_id ? <Link className="inline-flex items-center gap-1 text-brand-600 hover:underline" to={`/asientos/${r.entry_id}`}>{r.entry_number} <ExternalLink size={12} /></Link> : <Badge>Pendiente</Badge>}</td>
                    <td className="text-right">{!r.entry_id && canPost && Number(r.amount) > 0 &&
                      <button className="btn-secondary btn-sm" onClick={() => setConfirm({ kind: "advance", month: r.month, amount: r.amount })}>Contabilizar</button>}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="font-semibold"><td colSpan={4}>Total anticipos contabilizados</td><td className="text-right tabular-nums">{money(totalAdv)}</td><td colSpan={2}></td></tr></tfoot>
            </table>
          </div>
        )}
      </div>

      <div className="card p-4">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h3 className="font-semibold">Liquidación anual {year}</h3>
          {a?.entry_id ? <Badge color="emerald"><CheckCircle2 size={12} className="mr-1 inline" />Registrada</Badge> : <Badge color="amber">Sin registrar</Badge>}
          <span className="ml-auto">
            {a?.entry_id ? <Link className="btn-secondary btn-sm" to={`/asientos/${a.entry_id}`}>Ver asiento {a.entry_number}</Link>
              : canPost && a && Number(a.ir) > 0 && <button className="btn-primary" onClick={() => setConfirm({ kind: "annual" })}>Registrar liquidación al 31/12/{year}</button>}
          </span>
        </div>
        {ann.isLoading || !a ? <Spinner /> : (
          <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
            {[
              ["Renta neta antes de IR", a.profit_before_tax],
              [`IR ${num(a.ir_rate)}% sobre renta neta`, a.ir_by_rate],
              ["Anticipos (pago mínimo) del año", a.advances],
              [a.minimum_payment_applies ? "IR del ejercicio (aplica pago mínimo)" : "IR del ejercicio", a.ir],
              ["(-) Anticipos acreditados", a.credit_advances],
              ["(-) Retenciones IR a favor acreditadas", a.credit_withheld],
            ].map(([l, v]) => <div key={l as string} className="flex justify-between border-b border-slate-100 py-1 dark:border-slate-800"><dt>{l}</dt><dd className="tabular-nums">{money(v)}</dd></div>)}
            <div className="flex justify-between py-1 text-base font-semibold sm:col-span-2"><dt>Saldo de IR por pagar</dt><dd className="tabular-nums">{money(a.payable)}</dd></div>
          </dl>
        )}
        <p className="mt-3 text-xs text-slate-500">Asiento: Débito Gasto por IR · Crédito Anticipos de IR, Retenciones a favor e IR anual por pagar. Para recalcular, revierta el asiento existente desde Asientos.</p>
      </div>

      <Confirm open={!!confirm} title={confirm?.kind === "annual" ? `Registrar IR anual ${year}` : `Contabilizar anticipo ${confirm && confirm.kind === "advance" ? monthName(confirm.month) : ""} ${year}`}
        text={confirm?.kind === "annual" ? `Se registrará un asiento al 31/12/${year} por IR de ${money(a?.ir)} con saldo por pagar de ${money(a?.payable)}.`
          : `Se registrará un asiento por ${money(confirm && confirm.kind === "advance" ? confirm.amount : 0)} (Débito Anticipos de IR / Crédito Anticipo de IR por pagar).`}
        onClose={() => setConfirm(null)} onConfirm={() => (confirm?.kind === "annual" ? postAnn.mutate(undefined as any) : confirm && postAdv.mutate(confirm.month))} />
    </div>
  );
}
