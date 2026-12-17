import { useQuery } from "@tanstack/react-query";
import { BarChart3, BookText, FileText, Library, Percent, Scale, Waves } from "lucide-react";
import { Fragment, ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, num, pct, today, yearStart } from "../lib/format";
import { accLabel, useAccounts, useJournals, usePartners } from "../lib/hooks";
import ReportFilters, { Filters } from "../components/ReportFilters";
import { Badge, Empty, PageHeader, SearchSelect, Spinner } from "../components/ui";

function useReport(url: string, f: any) {
  return useQuery({ queryKey: ["report", url, f], queryFn: () => api.get<any>(url, f) });
}

function ReportShell({ title, subtitle, icon, children }: { title: string; subtitle: string; icon: ReactNode; children: ReactNode }) {
  const { company } = useAuth();
  return (
    <div>
      <PageHeader title={title} subtitle={subtitle} icon={icon} />
      <div className="hidden print:block mb-4"><p className="text-lg font-bold">{company?.name}</p><p>{title} · {subtitle}</p></div>
      {children}
    </div>
  );
}

const Row = ({ r, strong }: { r: any; strong?: boolean }) => (
  <tr className={r.is_group || strong ? "font-semibold bg-slate-50/60 dark:bg-slate-800/30" : ""}>
    <td className="td font-mono text-xs w-28">{r.code}</td>
    <td className="td" style={{ paddingLeft: 12 + ((r.level || 1) - 1) * 16 }}>{r.account_id && !r.is_group ? <Link className="hover:underline" to={`/reportes/mayor?account=${r.account_id}`}>{r.name}</Link> : r.name}</td>
    <td className="td num">{num(r.amount)}</td>
  </tr>
);

function Section({ title, rows, total }: { title: string; rows: any[]; total: any }) {
  return (
    <>
      <tr><td colSpan={3} className="px-3 pb-1 pt-5 text-xs font-bold uppercase tracking-wider text-brand-700 dark:text-brand-300">{title}</td></tr>
      {rows.map((r, i) => <Row key={i} r={r} />)}
      <tr className="border-t-2 border-slate-300 font-bold dark:border-slate-600"><td className="td" /><td className="td">Total {title.toLowerCase()}</td><td className="td num">{num(total)}</td></tr>
    </>
  );
}

export function TrialBalance() {
  const [f, setF] = useState<Filters>({ date_from: yearStart(), date_to: today(), level: "4" });
  const q = useReport("/reports/trial-balance", f);
  const t = q.data?.totals;
  return (
    <ReportShell title="Balanza de comprobación" subtitle={`Del ${fdate(f.date_from)} al ${fdate(f.date_to)}`} icon={<Scale size={20} />}>
      <ReportFilters value={f} onChange={setF} exportUrl="/reports/trial-balance" showCostCenter showLevel />
      {q.isLoading ? <Spinner /> : q.data && (
        <div className="card overflow-x-auto">
          <div className="flex items-center gap-2 p-3 text-sm">{t.balanced ? <Badge color="emerald">✓ Balanza cuadrada: debe = haber</Badge> : <Badge color="rose">Descuadre detectado</Badge>}</div>
          <table className="min-w-full text-sm">
            <thead><tr><th className="th">Código</th><th className="th">Cuenta</th><th className="th text-right">S. inicial deudor</th><th className="th text-right">S. inicial acreedor</th><th className="th text-right">Debe</th><th className="th text-right">Haber</th><th className="th text-right">S. final deudor</th><th className="th text-right">S. final acreedor</th></tr></thead>
            <tbody>{q.data.rows.map((r: any) => (
              <tr key={r.account_id} className={r.is_group ? "font-semibold bg-slate-50/60 dark:bg-slate-800/30" : ""}>
                <td className="td font-mono text-xs">{r.code}</td>
                <td className="td" style={{ paddingLeft: 12 + (r.level - 1) * 14 }}>{r.is_group ? r.name : <Link className="hover:underline" to={`/reportes/mayor?account=${r.account_id}&from=${f.date_from}&to=${f.date_to}`}>{r.name}</Link>}</td>
                {["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"].map((k) => <td key={k} className="td num">{Number(r[k]) ? num(r[k]) : ""}</td>)}
              </tr>
            ))}</tbody>
            <tfoot><tr className="font-bold bg-slate-100 dark:bg-slate-800"><td className="td" colSpan={2}>Totales (cuentas de detalle)</td>
              {["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"].map((k) => <td key={k} className="td num">{num(t[k])}</td>)}</tr></tfoot>
          </table>
        </div>
      )}
    </ReportShell>
  );
}

export function BalanceSheet() {
  const [f, setF] = useState<Filters>({ as_of: today(), level: "4" });
  const q = useReport("/reports/balance-sheet", f);
  const d = q.data;
  return (
    <ReportShell title="Balance general" subtitle={`Estado de situación financiera al ${fdate(f.as_of)} · C$`} icon={<FileText size={20} />}>
      <ReportFilters value={f} onChange={setF} mode="asof" exportUrl="/reports/balance-sheet" showLevel />
      {q.isLoading ? <Spinner /> : d && (
        <>
          <div className="mb-3">{d.balanced ? <Badge color="emerald">✓ Activo = Pasivo + Capital</Badge> : <Badge color="rose">El balance no cuadra</Badge>}</div>
          <div className="grid gap-4 xl:grid-cols-2">
            <div className="card overflow-x-auto"><table className="min-w-full text-sm"><tbody><Section title="Activo" rows={d.assets} total={d.total_assets} /></tbody></table></div>
            <div className="card overflow-x-auto"><table className="min-w-full text-sm"><tbody>
              <Section title="Pasivo" rows={d.liabilities} total={d.total_liabilities} />
              <Section title="Capital" rows={d.equity} total={d.total_equity} />
              <tr className="bg-brand-50 font-bold dark:bg-brand-900/30"><td className="td" /><td className="td">TOTAL PASIVO + CAPITAL</td><td className="td num">{num(d.total_liabilities_equity)}</td></tr>
            </tbody></table></div>
          </div>
        </>
      )}
    </ReportShell>
  );
}

export function IncomeStatement() {
  const [f, setF] = useState<Filters>({ date_from: yearStart(), date_to: today(), level: "4" });
  const q = useReport("/reports/income-statement", f);
  const d = q.data;
  const Sum = ({ label, v, big }: { label: string; v: any; big?: boolean }) => (
    <tr className={`${big ? "bg-brand-50 text-base dark:bg-brand-900/30" : "bg-slate-100 dark:bg-slate-800"} font-bold`}><td className="td" /><td className="td">{label}</td><td className={`td num ${Number(v) < 0 ? "text-rose-600" : ""}`}>{num(v)}</td></tr>
  );
  return (
    <ReportShell title="Estado de resultados" subtitle={`Del ${fdate(f.date_from)} al ${fdate(f.date_to)} · C$`} icon={<BarChart3 size={20} />}>
      <ReportFilters value={f} onChange={setF} exportUrl="/reports/income-statement" showCostCenter showLevel />
      {q.isLoading ? <Spinner /> : d && (
        <div className="card overflow-x-auto max-w-4xl"><table className="min-w-full text-sm"><tbody>
          <Section title={d.sections[0].title} rows={d.sections[0].rows} total={d.sections[0].total} />
          <Section title={d.sections[1].title} rows={d.sections[1].rows} total={d.sections[1].total} />
          <Sum label={`Utilidad bruta (margen ${pct(d.gross_margin)})`} v={d.gross_profit} />
          <Section title={d.sections[2].title} rows={d.sections[2].rows} total={d.sections[2].total} />
          <Sum label="Utilidad de operación" v={d.operating_income} />
          <Section title={d.sections[3].title} rows={d.sections[3].rows} total={d.sections[3].total} />
          <Section title={d.sections[4].title} rows={d.sections[4].rows} total={d.sections[4].total} />
          <Sum label="Resultado antes de impuesto sobre la renta" v={d.result_before_tax} />
          {Number(d.income_tax) !== 0 && <Section title={d.sections[5].title} rows={d.sections[5].rows} total={d.sections[5].total} />}
          <Sum big label={`Resultado neto del período (margen ${pct(d.net_margin)})`} v={d.net_income} />
        </tbody></table>
        {Number(d.income_tax) === 0 && <p className="p-3 text-xs text-slate-500">Aún no se ha registrado el IR anual de este período. Se calcula en Contabilidad › Configuración › IR: anticipos y anual.</p>}</div>
      )}
    </ReportShell>
  );
}

export function CashFlow() {
  const [f, setF] = useState<Filters>({ date_from: yearStart(), date_to: today() });
  const q = useReport("/reports/cash-flow", f);
  const d = q.data;
  return (
    <ReportShell title="Estado de flujo de efectivo" subtitle={`Método directo · del ${fdate(f.date_from)} al ${fdate(f.date_to)} · C$`} icon={<Waves size={20} />}>
      <ReportFilters value={f} onChange={setF} exportUrl="/reports/cash-flow" />
      {q.isLoading ? <Spinner /> : d && (
        <div className="card max-w-4xl overflow-x-auto"><table className="min-w-full text-sm"><tbody>
          <tr className="font-semibold"><td className="td">Efectivo y equivalentes al inicio</td><td className="td num">{num(d.opening_cash)}</td></tr>
          {d.sections.map((s: any) => (
            <Fragment key={s.key}>
              <tr><td colSpan={2} className="px-3 pb-1 pt-5 text-xs font-bold uppercase tracking-wider text-brand-700 dark:text-brand-300">{s.title}</td></tr>
              {s.rows.map((r: any) => <tr key={r.name}><td className="td pl-6">{r.name}</td><td className={`td num ${Number(r.amount) < 0 ? "text-rose-600" : ""}`}>{num(r.amount)}</td></tr>)}
              {!s.rows.length && <tr><td className="td pl-6 text-slate-400" colSpan={2}>Sin movimientos</td></tr>}
              <tr className="font-bold border-t-2 border-slate-300 dark:border-slate-600"><td className="td">Flujo neto de {s.title.toLowerCase()}</td><td className="td num">{num(s.total)}</td></tr>
            </Fragment>
          ))}
          <tr className="bg-slate-100 font-bold dark:bg-slate-800"><td className="td">Variación neta del efectivo</td><td className="td num">{num(d.net_change)}</td></tr>
          <tr className="bg-brand-50 text-base font-bold dark:bg-brand-900/30"><td className="td">Efectivo y equivalentes al final</td><td className="td num">{num(d.closing_cash)}</td></tr>
        </tbody></table>
        <p className="p-3 text-xs text-slate-500">{Number(d.unexplained_difference) === 0 ? "✓ El flujo concilia con la variación de saldos de efectivo." : `Diferencia no explicada: ${num(d.unexplained_difference)}`}</p></div>
      )}
    </ReportShell>
  );
}

export function GeneralLedger() {
  const [sp] = useSearchParams();
  const accounts = useAccounts();
  const partners = usePartners();
  const [acc, setAcc] = useState<number | null>(sp.get("account") ? Number(sp.get("account")) : null);
  const [partner, setPartner] = useState<number | null>(sp.get("partner") ? Number(sp.get("partner")) : null);
  const [f, setF] = useState<Filters>({ date_from: sp.get("from") || yearStart(), date_to: sp.get("to") || today() });
  const params = { ...f, account_ids: acc || undefined, partner_id: partner || undefined };
  const q = useQuery({ queryKey: ["ledger", params], queryFn: () => api.get<any>("/reports/general-ledger", params), enabled: !!(acc || partner) });
  return (
    <ReportShell title="Libro mayor" subtitle="Movimientos y saldos por cuenta (una cuenta de grupo incluye sus subcuentas)" icon={<Library size={20} />}>
      <ReportFilters value={f} onChange={setF} exportUrl={acc || partner ? `/reports/general-ledger?${acc ? `account_ids=${acc}` : ""}${partner ? `&partner_id=${partner}` : ""}` : undefined} showCostCenter
        extra={<>
          <label className="min-w-[280px]"><span className="label">Cuenta</span><SearchSelect items={accounts.data || []} value={acc} label={accLabel} onChange={setAcc} placeholder="Seleccione una cuenta…" /></label>
          <label className="min-w-[220px]"><span className="label">Tercero</span><SearchSelect items={partners.data || []} value={partner} label={(p) => p.name} onChange={setPartner} placeholder="Todos" /></label>
        </>} />
      {!acc && !partner ? <Empty text="Seleccione una cuenta o un tercero" /> : q.isLoading ? <Spinner /> : q.data?.accounts.map((a: any) => (
        <div key={a.account_id} className="card mb-4 overflow-x-auto">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2 dark:border-slate-800">
            <p className="font-semibold"><span className="font-mono">{a.code}</span> · {a.name}</p>
            <p className="text-sm">Saldo inicial <b className="tabular-nums">{num(a.opening)}</b> · Saldo final <b className="tabular-nums">{num(a.closing)}</b></p>
          </div>
          <table className="min-w-full text-sm">
            <thead><tr><th className="th">Fecha</th><th className="th">Asiento</th><th className="th">Descripción</th><th className="th">Tercero</th><th className="th text-right">Debe</th><th className="th text-right">Haber</th><th className="th text-right">Saldo</th></tr></thead>
            <tbody>{a.lines.map((l: any, i: number) => (
              <tr key={i}><td className="td">{fdate(l.date)}</td><td className="td"><Link className="font-mono text-xs text-brand-600 hover:underline" to={`/asientos/${l.entry_id}`}>{l.number}</Link></td>
                <td className="td">{l.description}{l.currency_code !== "NIO" && <span className="text-xs text-slate-500"> ({l.currency_code} {num(l.amount_currency)})</span>}</td><td className="td">{l.partner}</td>
                <td className="td num">{Number(l.debit) ? num(l.debit) : ""}</td><td className="td num">{Number(l.credit) ? num(l.credit) : ""}</td><td className="td num">{num(l.balance)}</td></tr>
            ))}</tbody>
            <tfoot><tr className="bg-slate-50 font-semibold dark:bg-slate-800/50"><td className="td" colSpan={4}>Totales del período</td><td className="td num">{num(a.debit)}</td><td className="td num">{num(a.credit)}</td><td className="td num">{num(a.closing)}</td></tr></tfoot>
          </table>
        </div>
      ))}
      {q.data && !q.data.accounts.length && <Empty text="Sin movimientos en el período" />}
    </ReportShell>
  );
}

export function JournalBook() {
  const journals = useJournals();
  const [f, setF] = useState<any>({ date_from: today().slice(0, 8) + "01", date_to: today(), journal_id: "" });
  const q = useReport("/reports/journal", f);
  return (
    <ReportShell title="Libro diario" subtitle={`Asientos contabilizados del ${fdate(f.date_from)} al ${fdate(f.date_to)}`} icon={<BookText size={20} />}>
      <ReportFilters value={f} onChange={setF} exportUrl="/reports/journal"
        extra={<label><span className="label">Diario</span><select className="input" value={f.journal_id} onChange={(e) => setF({ ...f, journal_id: e.target.value })}><option value="">Todos</option>{journals.data?.map((j: any) => <option key={j.id} value={j.id}>{j.name}</option>)}</select></label>} />
      {q.isLoading ? <Spinner /> : q.data && (
        <div className="card overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr><th className="th">Fecha / asiento</th><th className="th">Código</th><th className="th">Cuenta</th><th className="th">Descripción</th><th className="th text-right">Debe</th><th className="th text-right">Haber</th></tr></thead>
            <tbody>{q.data.entries.map((e: any) => (
              <Fragment key={e.id}>
                <tr className="bg-slate-50 dark:bg-slate-800/40"><td className="td font-semibold" colSpan={6}>{fdate(e.date)} · <Link className="font-mono text-brand-600 hover:underline" to={`/asientos/${e.id}`}>{e.number}</Link> · {e.journal} — {e.description}</td></tr>
                {e.lines.map((l: any, i: number) => (
                  <tr key={i}><td className="td" /><td className="td font-mono text-xs">{l.code}</td><td className={`td ${Number(l.credit) ? "pl-8" : ""}`}>{l.account}</td><td className="td text-slate-500">{l.description}</td><td className="td num">{Number(l.debit) ? num(l.debit) : ""}</td><td className="td num">{Number(l.credit) ? num(l.credit) : ""}</td></tr>
                ))}
              </Fragment>
            ))}</tbody>
            <tfoot><tr className="bg-slate-100 font-bold dark:bg-slate-800"><td className="td" colSpan={4}>Totales ({q.data.entries.length} asientos)</td><td className="td num">{num(q.data.total_debit)}</td><td className="td num">{num(q.data.total_credit)}</td></tr></tfoot>
          </table>
          {!q.data.entries.length && <Empty />}
        </div>
      )}
    </ReportShell>
  );
}

export function TaxSummary() {
  const [f, setF] = useState<Filters>({ date_from: today().slice(0, 8) + "01", date_to: today() });
  const q = useReport("/reports/tax-summary", f);
  return (
    <ReportShell title="Resumen fiscal" subtitle="Movimientos de cuentas de impuestos y retenciones (base para declaraciones DGI, INSS, INATEC y alcaldía)" icon={<Percent size={20} />}>
      <ReportFilters value={f} onChange={setF} showBranch={false} />
      {q.isLoading ? <Spinner /> : (
        <div className="card overflow-x-auto"><table className="min-w-full text-sm">
          <thead><tr><th className="th">Impuesto</th><th className="th">Cuenta</th><th className="th text-right">Débitos</th><th className="th text-right">Créditos</th><th className="th text-right">Neto (créd. − déb.)</th><th className="th">Verificado</th></tr></thead>
          <tbody>{q.data?.rows.map((r: any) => (
            <tr key={r.code}><td className="td">{r.name}</td><td className="td text-xs">{r.account}</td><td className="td num">{num(r.debit)}</td><td className="td num">{num(r.credit)}</td><td className="td num font-medium">{num(r.net)}</td>
              <td className="td">{r.verified ? <Badge color="emerald">Sí</Badge> : <Badge color="amber">Pendiente</Badge>}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </ReportShell>
  );
}
