import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowLeft, ArrowLeftRight, ArrowUpRight, Ban, Banknote, FileSpreadsheet, Landmark, Plus, Printer, Vault, Wallet } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Confirm, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { compact, fdate, money, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useBanks, usePartners } from "../lib/hooks";
import { useToast } from "../lib/toast";

const CASH_TYPE: Record<string, string> = { general: "Caja general", petty: "Caja chica", pos: "Caja de punto de venta" };
const KIND_ICON: Record<string, any> = { transfer: ArrowLeftRight, deposit: Landmark, income: ArrowDownLeft, expense: ArrowUpRight };
const KIND_LABEL: Record<string, string> = { transfer: "Transferencia entre cuentas", deposit: "Depósito de efectivo en banco", income: "Ingreso varios", expense: "Egreso varios" };
const monthStart = () => `${today().slice(0, 8)}01`;

export function TreasuryDashboard() {
  const q = useQuery({ queryKey: ["treasury-dashboard"], queryFn: () => api.get<any>("/treasury/dashboard") });
  const nav = useNavigate();
  if (q.isLoading) return <Spinner />;
  const d = q.data;
  if (!d) return null;
  const flows = (d.flows || []).map((f: any) => ({ ...f, label: fdate(f.date).slice(0, 5), inflow: Number(f.inflow), outflow: -Number(f.outflow) }));
  return (
    <div>
      <PageHeader title="Tablero de tesorería" subtitle={`Disponibilidad y vencimientos al ${fdate(d.as_of)} (valores en C$)`}
        actions={<><Link to="/tesoreria/movimientos" className="btn-primary"><Plus size={15} /> Transferencia / ingreso / egreso</Link><Link to="/tesoreria/reportes" className="btn-secondary">Reportes</Link></>} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Disponible (cajas + bancos)" value={money(d.available_nio)} icon={<Wallet size={18} />} />
        <Kpi label="Cajas" value={money(d.cash_nio)} icon={<Banknote size={18} />} tone="accent" />
        <Kpi label="Bancos" value={money(d.bank_nio)} icon={<Landmark size={18} />} tone="accent" />
        <Kpi label="Caja de resguardo" value={money(d.vault_nio)} icon={<Vault size={18} />} tone="slate" />
        <Kpi label="Por cobrar" value={money(d.receivable_nio)} sub={<span className="text-rose-600">Vencido {money(d.receivable_overdue_nio)}</span>} tone="brand" />
        <Kpi label="Por pagar" value={money(d.payable_nio)} sub={<span className="text-rose-600">Vencido {money(d.payable_overdue_nio)}</span>} tone="amber" />
        <Kpi label="Notas de crédito por aplicar" value={money(Number(d.customer_credits_nio) + Number(d.supplier_credits_nio))} sub={`Clientes ${compact(d.customer_credits_nio)} · Proveedores ${compact(d.supplier_credits_nio)}`} tone="slate" />
        <Kpi label="Anticipos" value={money(Number(d.customer_advances_nio) + Number(d.supplier_advances_nio))} sub={`De clientes ${compact(d.customer_advances_nio)} · A proveedores ${compact(d.supplier_advances_nio)}`} tone="slate" />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="card p-4 lg:col-span-2">
          <h3 className="mb-2 text-sm font-semibold">Entradas y salidas de efectivo, últimos 30 días</h3>
          <div className="h-64">
            <ResponsiveContainer><BarChart data={flows} stackOffset="sign">
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
              <XAxis dataKey="label" fontSize={11} tickLine={false} /><YAxis fontSize={11} tickFormatter={(v) => compact(v).replace("C$ ", "")} width={60} />
              <Tooltip formatter={(v: any) => money(Math.abs(Number(v)))} /><Legend />
              <Bar dataKey="inflow" name="Entradas" fill="#16a34a" stackId="a" radius={[3, 3, 0, 0]} />
              <Bar dataKey="outflow" name="Salidas" fill="#e11d48" stackId="a" radius={[0, 0, 3, 3]} />
            </BarChart></ResponsiveContainer>
          </div>
        </div>
        <div className="card p-4">
          <h3 className="mb-2 text-sm font-semibold">Cajas y bancos</h3>
          <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
            {d.accounts.map((a: any) => (
              <li key={a.id} className="flex items-center justify-between py-2">
                <span><span className="block font-medium">{a.name}</span><span className="text-xs text-slate-500">{a.kind === "cash" ? CASH_TYPE[a.cash_type] || "Caja general" : "Banco"} · {a.currency_code}</span></span>
                <span className="text-right tabular-nums">{money(a.balance, a.currency_code)}{a.currency_code !== "NIO" && <span className="block text-xs text-slate-500">{money(a.balance_nio)}</span>}</span>
              </li>
            ))}
          </ul>
          <Link to="/bancos" className="mt-2 inline-block text-xs text-brand-600 hover:underline">Administrar cajas y bancos →</Link>
        </div>
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        {[["Cobros próximos y vencidos", d.due_receivable, "/cobros"], ["Pagos próximos y vencidos", d.due_payable, "/pagos"]].map(([t, rows, link]: any) => (
          <div key={t} className="card p-4">
            <div className="mb-2 flex items-center justify-between"><h3 className="text-sm font-semibold">{t}</h3><Link to={link} className="text-xs text-brand-600 hover:underline">Registrar →</Link></div>
            <table className="min-w-full text-sm"><tbody>
              {(rows || []).map((r: any) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50" onClick={() => nav(`/facturas/${r.id}`)}>
                  <td className="py-1.5 font-mono text-xs">{r.number}</td><td className="max-w-[180px] truncate">{r.partner}</td>
                  <td className={r.days_overdue ? "text-rose-600" : ""}>{fdate(r.due_date)}{r.days_overdue ? ` (${r.days_overdue}d)` : ""}</td>
                  <td className="text-right tabular-nums">{money(r.residual, r.currency_code)}</td>
                </tr>
              ))}
              {!rows?.length && <tr><td className="py-2 text-slate-400">Sin documentos pendientes en los próximos 7 días.</td></tr>}
            </tbody></table>
          </div>
        ))}
      </div>
    </div>
  );
}

export function TreasuryMoves() {
  const { can } = useAuth();
  const banks = useBanks();
  const accounts = useAccounts();
  const partners = usePartners();
  const [f, setF] = useState({ kind: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["treasury-moves", f], queryFn: () => api.get<any[]>("/treasury/moves", f) });
  const [edit, setEdit] = useState<any>(null);
  const [cancelId, setCancelId] = useState<number | null>(null);
  const nav = useNavigate();
  const active = (banks.data || []).filter((b: any) => b.active);
  const from = active.find((b: any) => b.id === Number(edit?.from_account_id));
  const to = active.find((b: any) => b.id === Number(edit?.to_account_id));
  const postable = (accounts.data || []).filter((a) => !a.is_group && a.active && a.account_type !== "asset_cash");
  const save = useAction(() => api.post("/treasury/moves", {
    ...edit, from_account_id: edit.from_account_id ? Number(edit.from_account_id) : null, to_account_id: edit.to_account_id ? Number(edit.to_account_id) : null,
    amount: Number(edit.amount), amount_to: edit.amount_to ? Number(edit.amount_to) : null,
  }), { ok: (r) => `${r.kind_label} ${r.number} registrado`, invalidate: ["treasury-moves", "treasury-dashboard", "banks"], onDone: () => setEdit(null) });
  const cancel = useAction((id: number) => api.post(`/treasury/moves/${id}/cancel`, {}), { ok: "Movimiento anulado", invalidate: ["treasury-moves", "treasury-dashboard", "banks"], onDone: () => setCancelId(null) });
  const k = edit?.kind;
  const needFrom = k === "transfer" || k === "deposit" || k === "expense";
  const needTo = k === "transfer" || k === "deposit" || k === "income";
  return (
    <div>
      <PageHeader title="Transferencias, depósitos, ingresos y egresos" subtitle="Movimientos de efectivo entre cajas y bancos, y entradas o salidas que no provienen de facturas"
        actions={can("payments.write") && <>{Object.entries(KIND_LABEL).map(([kk, l]) => {
          const I = KIND_ICON[kk];
          return <button key={kk} className={kk === "transfer" ? "btn-primary" : "btn-secondary"} onClick={() => setEdit({ kind: kk, date: today(), amount: "" })}><I size={15} /> {l.split(" ")[0]}</button>;
        })}</>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3">
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">Todos los tipos</option>{Object.entries(KIND_LABEL).map(([kk, l]) => <option key={kk} value={kk}>{l}</option>)}</select>
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data || []} searchable={false}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
            { key: "kind_label", label: "Tipo" },
            { key: "from_name", label: "Sale de", render: (r) => r.from_name || "—" },
            { key: "to_name", label: "Entra a", render: (r) => r.to_name || "—" },
            { key: "counterpart", label: "Contrapartida / tercero", render: (r) => <span className="text-xs">{[r.counterpart, r.partner_name].filter(Boolean).join(" · ") || r.description}</span> },
            { key: "amount", label: "Monto", align: "right", render: (r) => money(r.amount, r.currency_code) },
            { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> },
            { key: "id", label: "", render: (r) => <span className="flex justify-end gap-1">
              <button className="btn-ghost btn-sm" title="Imprimir comprobante" onClick={(e) => { e.stopPropagation(); nav(`/tesoreria/recibos/treasury/${r.id}`); }}><Printer size={13} /></button>
              {r.entry_id && <Link className="btn-ghost btn-sm text-xs" to={`/asientos/${r.entry_id}`} onClick={(e) => e.stopPropagation()}>Asiento</Link>}
              {r.state === "posted" && can("payments.write") && <button className="btn-ghost btn-sm text-rose-600" onClick={(e) => { e.stopPropagation(); setCancelId(r.id); }}><Ban size={13} /></button>}
            </span> },
          ]} />
      )}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={KIND_LABEL[k] || ""}
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" disabled={save.isPending || !Number(edit?.amount)} onClick={() => save.mutate(undefined)}>Registrar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Fecha"><input type="date" className="input" value={edit.date} onChange={(e) => setEdit({ ...edit, date: e.target.value })} /></Field>
          <Field label={`Monto${from ? ` (${from.currency_code})` : to ? ` (${to.currency_code})` : ""}`}><input className="input text-right" value={edit.amount} onChange={(e) => setEdit({ ...edit, amount: e.target.value })} /></Field>
          {needFrom && <Field label={k === "deposit" ? "Caja de donde sale el efectivo" : "Cuenta de origen"}><select className="input" value={edit.from_account_id || ""} onChange={(e) => setEdit({ ...edit, from_account_id: e.target.value })}>
            <option value="">Seleccione…</option>{active.filter((b: any) => k !== "deposit" || b.kind === "cash").map((b: any) => <option key={b.id} value={b.id}>{b.name} ({b.currency_code}) · saldo {num(b.balance)}</option>)}</select></Field>}
          {needTo && <Field label={k === "deposit" ? "Banco donde se deposita" : "Cuenta de destino"}><select className="input" value={edit.to_account_id || ""} onChange={(e) => setEdit({ ...edit, to_account_id: e.target.value })}>
            <option value="">Seleccione…</option>{active.filter((b: any) => (k !== "deposit" || b.kind === "bank") && b.id !== Number(edit.from_account_id)).map((b: any) => <option key={b.id} value={b.id}>{b.name} ({b.currency_code})</option>)}</select></Field>}
          {from && to && from.currency_code !== to.currency_code && <Field label={`Monto recibido (${to.currency_code})`} hint="Si difiere del cambio oficial, se registra diferencial cambiario">
            <input className="input text-right" value={edit.amount_to || ""} onChange={(e) => setEdit({ ...edit, amount_to: e.target.value })} /></Field>}
          {(k === "income" || k === "expense") && <Field label="Cuenta contable de contrapartida" className="sm:col-span-2">
            <SearchSelect items={postable} value={edit.counterpart_account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, counterpart_account_id: v })} /></Field>}
          {(k === "income" || k === "expense") && <Field label="Tercero (opcional)"><SearchSelect items={partners.data || []} value={edit.partner_id} label={(p) => p.name} onChange={(v) => setEdit({ ...edit, partner_id: v })} /></Field>}
          <Field label="Referencia / N.º documento"><input className="input" value={edit.reference || ""} onChange={(e) => setEdit({ ...edit, reference: e.target.value })} /></Field>
          <Field label="Concepto" className="sm:col-span-2"><input className="input" value={edit.description || ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Confirm open={!!cancelId} danger title="Anular movimiento" text="Se revertirá el asiento contable del movimiento." onClose={() => setCancelId(null)} onConfirm={() => cancelId && cancel.mutate(cancelId)} />
    </div>
  );
}

const RKIND: Record<string, [string, "emerald" | "rose" | "sky"]> = { receipt: ["Recibo de caja", "emerald"], voucher: ["Comprobante de egreso", "rose"], transfer: ["Transferencia", "sky"] };

export function Receipts() {
  const nav = useNavigate();
  const [f, setF] = useState({ q: "", date_from: monthStart(), date_to: today() });
  const q = useQuery({ queryKey: ["receipts", f], queryFn: () => api.get<any[]>("/treasury/receipts", f) });
  return (
    <div>
      <PageHeader title="Recibos y comprobantes" subtitle="Recibos de caja por cobros e ingresos, y comprobantes de egreso por pagos y egresos. Haga clic para imprimir." />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3">
        <input className="input" placeholder="Número, tercero o referencia" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data || []} searchable={false} onRowClick={(r) => nav(`/tesoreria/recibos/${r.model}/${r.id}`)}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
            { key: "kind", label: "Documento", render: (r) => <Badge color={RKIND[r.kind]?.[1]}>{RKIND[r.kind]?.[0]}</Badge> },
            { key: "partner", label: "Tercero / concepto", className: "max-w-xs truncate" },
            { key: "reference", label: "Referencia" },
            { key: "amount", label: "Monto", align: "right", render: (r) => money(r.amount, r.currency_code) },
            { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> },
          ]} />
      )}
    </div>
  );
}

const METHOD: Record<string, string> = { cash: "Efectivo", transfer: "Transferencia", check: "Cheque", card: "Tarjeta" };

/** Recibo de caja / comprobante de egreso imprimible (Imprimir → Guardar como PDF). */
export function ReceiptPrint() {
  const { model, id } = useParams();
  const q = useQuery({ queryKey: ["receipt", model, id], queryFn: () => api.get<any>(`/treasury/receipts/${model}/${id}`) });
  if (q.isLoading) return <Spinner />;
  const r = q.data;
  if (!r) return <p className="p-6">Documento no encontrado.</p>;
  const title = r.kind === "receipt" ? "RECIBO DE CAJA" : r.kind === "voucher" ? "COMPROBANTE DE EGRESO" : "COMPROBANTE DE TRANSFERENCIA";
  return (
    <div className="min-h-screen bg-slate-100 py-6 print:bg-white print:py-0">
      <div className="mx-auto mb-4 flex max-w-[210mm] gap-2 px-2 print:hidden">
        <button className="btn-secondary" onClick={() => history.back()}><ArrowLeft size={15} /> Volver</button>
        <button className="btn-primary ml-auto" onClick={() => window.print()}><Printer size={15} /> Imprimir / Guardar PDF</button>
      </div>
      <div className="mx-auto max-w-[210mm] bg-white p-10 text-[13px] text-slate-800 shadow print:p-0 print:shadow-none">
        {r.state === "cancelled" && <p className="mb-4 rounded border border-rose-300 bg-rose-50 p-2 text-center font-semibold text-rose-800">ANULADO</p>}
        <div className="flex justify-between border-b-2 border-slate-800 pb-3">
          <div><h1 className="text-lg font-bold">{r.company}</h1><p>RUC: {r.company_ruc}</p><p>{r.company_address}</p><p>{r.company_phone}</p></div>
          <div className="text-right"><h2 className="text-lg font-bold">{title}</h2><p className="text-base font-semibold">N.º {r.number}</p><p>Fecha: {fdate(r.date)}</p></div>
        </div>
        <div className="my-4 grid grid-cols-2 gap-3">
          <p><span className="block text-xs uppercase text-slate-500">{r.kind === "receipt" ? "Recibimos de" : r.kind === "voucher" ? "Pagado a" : "Concepto"}</span><b>{r.partner || "—"}</b>{r.partner_ruc && <span className="block">RUC {r.partner_ruc}</span>}</p>
          <p className="text-right"><span className="block text-xs uppercase text-slate-500">La cantidad de</span><b className="text-xl">{money(r.amount, r.currency_code)}</b></p>
          <p><span className="block text-xs uppercase text-slate-500">Forma de pago</span>{METHOD[r.method] || r.method}{r.reference ? ` · Ref. ${r.reference}` : ""}</p>
          <p className="text-right"><span className="block text-xs uppercase text-slate-500">{r.kind === "transfer" ? "De / a" : "Caja / banco"}</span>{r.bank}{r.to_bank && r.to_bank !== r.bank ? ` → ${r.to_bank}` : ""}</p>
          {r.counterpart && <p className="col-span-2"><span className="text-xs uppercase text-slate-500">Cuenta: </span>{r.counterpart}</p>}
        </div>
        {r.lines?.length > 0 && <table className="w-full border-collapse">
          <thead><tr className="border-y border-slate-400 text-left text-xs uppercase"><th className="py-1">Documento aplicado</th><th className="text-right">Retención</th><th className="text-right">Monto aplicado</th></tr></thead>
          <tbody>{r.lines.map((l: any, i: number) => <tr key={i} className="border-b border-slate-200"><td className="py-1 font-mono text-xs">{l.document}</td><td className="text-right">{Number(l.withholding) ? num(l.withholding) : ""}</td><td className="text-right">{num(l.amount)}</td></tr>)}</tbody>
        </table>}
        {Number(r.withholding) > 0 && <p className="mt-2 text-right">Retenciones: {money(r.withholding)}</p>}
        {r.notes && <p className="mt-4"><b>Concepto: </b>{r.notes}</p>}
        <div className="mt-20 grid grid-cols-3 gap-10 text-center text-xs"><div className="border-t border-slate-500 pt-1">Elaborado</div><div className="border-t border-slate-500 pt-1">Autorizado</div><div className="border-t border-slate-500 pt-1">{r.kind === "receipt" ? "Entregué conforme" : "Recibí conforme"}</div></div>
      </div>
    </div>
  );
}

export function TreasuryReports() {
  const { can } = useAuth();
  const toast = useToast();
  const banks = useBanks();
  const [f, setF] = useState({ date_from: monthStart(), date_to: today(), bank_account_id: "" });
  const q = useQuery({ queryKey: ["treasury-report", f], queryFn: () => api.get<any>("/treasury/report", f) });
  const r = q.data;
  return (
    <div>
      <PageHeader title="Reportes de tesorería" subtitle="Saldos iniciales, entradas, salidas y saldos finales por caja y banco, y origen de los movimientos"
        actions={can("data.export") && <button className="btn-secondary" onClick={() => api.download("/treasury/report", { ...f, format: "xlsx" }).catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3">
        <Field label="Desde"><input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} /></Field>
        <Field label="Hasta"><input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} /></Field>
        <Field label="Caja / banco"><select className="input" value={f.bank_account_id} onChange={(e) => setF({ ...f, bank_account_id: e.target.value })}><option value="">Todas</option>{banks.data?.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
      </div>
      {q.isLoading || !r ? <Spinner /> : <>
        <div className="mb-4 grid gap-4 sm:grid-cols-4">
          <Kpi label="Saldo inicial" value={money(r.totals.opening_nio)} tone="slate" />
          <Kpi label="Entradas" value={money(r.totals.inflow_nio)} tone="accent" />
          <Kpi label="Salidas" value={money(r.totals.outflow_nio)} tone="amber" />
          <Kpi label="Saldo final" value={money(r.totals.closing_nio)} />
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="card overflow-x-auto lg:col-span-2">
            <table className="min-w-full text-sm">
              <thead><tr><th className="th">Caja / banco</th><th className="th text-right">Inicial C$</th><th className="th text-right">Entradas C$</th><th className="th text-right">Salidas C$</th><th className="th text-right">Final C$</th><th className="th text-right">Final (moneda)</th></tr></thead>
              <tbody>{r.accounts.map((a: any) => (
                <tr key={a.id}><td className="td">{a.name}<span className="block text-xs text-slate-500">{a.kind === "cash" ? "Caja" : "Banco"} · {a.currency_code}</span></td>
                  <td className="td num">{num(a.opening_nio)}</td><td className="td num text-emerald-700">{num(a.inflow_nio)}</td><td className="td num text-rose-700">{num(a.outflow_nio)}</td>
                  <td className="td num font-medium">{num(a.closing_nio)}</td><td className="td num">{money(a.closing, a.currency_code)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          <div className="card p-4">
            <h3 className="mb-2 text-sm font-semibold">Por origen</h3>
            <table className="min-w-full text-sm"><thead><tr><th className="th">Origen</th><th className="th text-right">Entradas</th><th className="th text-right">Salidas</th></tr></thead>
              <tbody>{r.by_origin.map((o: any) => <tr key={o.origin}><td className="td">{o.label}</td><td className="td num">{num(o.inflow_nio)}</td><td className="td num">{num(o.outflow_nio)}</td></tr>)}</tbody></table>
          </div>
        </div>
      </>}
    </div>
  );
}
