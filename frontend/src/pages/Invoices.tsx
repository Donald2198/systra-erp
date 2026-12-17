import { useQuery } from "@tanstack/react-query";
import { Ban, CheckCircle2, Printer, FileSpreadsheet, Plus, Receipt, Save, ShoppingCart, Trash2, Wallet } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useCompany, useCostCenters, usePartners, useTaxes } from "../lib/hooks";
import { useToast } from "../lib/toast";
import Attachments from "../components/Attachments";
import { Confirm, DataTable, Field, Kpi, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";
import PaymentModal from "./PaymentModal";

export function InvoiceList({ kind }: { kind: "sale" | "purchase" }) {
  const nav = useNavigate();
  const { can } = useAuth();
  const toast = useToast();
  const [sp] = useSearchParams();
  const [f, setF] = useState({ q: "", state: "", payment_state: "", date_from: "", date_to: "", overdue: sp.get("overdue") || "" });
  const q = useQuery({ queryKey: ["invoices", kind, f], queryFn: () => api.get<any>("/invoices", { kind, ...f, limit: 2000 }) });
  const sale = kind === "sale";
  return (
    <div>
      <PageHeader title={sale ? "Facturación de ventas" : "Compras y gastos"} subtitle={sale ? "Facturas y notas de crédito a clientes" : "Facturas de proveedores, gastos y notas de crédito"}
        icon={sale ? <Receipt size={20} /> : <ShoppingCart size={20} />}
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/invoices", { kind, ...f, format: "xlsx" }).catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>}
          {can("invoices.write") && <Link to={`/facturas/nueva?tipo=${sale ? "out_invoice" : "in_invoice"}`} className="btn-primary"><Plus size={15} /> {sale ? "Nueva factura" : "Registrar compra/gasto"}</Link>}
        </>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <Kpi label="Documentos" value={q.data?.total ?? "…"} />
        <Kpi label="Total facturado (C$)" value={money(q.data?.sum_total_nio)} tone="accent" />
        <Kpi label="Saldo pendiente (C$)" value={money(q.data?.sum_residual_nio)} tone="amber" />
      </div>
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3 lg:grid-cols-6">
        <input className="input" placeholder="Número, tercero, referencia" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select className="input" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })}><option value="">Todos los estados</option><option value="draft">Borrador</option><option value="posted">Validada</option><option value="cancelled">Anulada</option></select>
        <select className="input" value={f.payment_state} onChange={(e) => setF({ ...f, payment_state: e.target.value })}><option value="">Estado de pago</option><option value="not_paid">Pendiente</option><option value="partial">Parcial</option><option value="paid">Pagada</option></select>
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.overdue} onChange={(e) => setF({ ...f, overdue: e.target.checked ? "true" : "" })} /> Solo vencidas</label>
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data?.items || []} searchable={false} onRowClick={(r) => nav(`/facturas/${r.id}`)} pageSize={50}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number || "(borrador)"}</span> },
            { key: "type_label", label: "Tipo" },
            { key: "partner_name", label: sale ? "Cliente" : "Proveedor", className: "max-w-xs truncate" },
            ...(!sale ? [{ key: "supplier_reference", label: "Ref. proveedor" }] : []),
            { key: "due_date", label: "Vence", render: (r: any) => <span className={r.days_overdue ? "text-rose-600 font-medium" : ""}>{fdate(r.due_date)}{r.days_overdue ? ` (${r.days_overdue}d)` : ""}</span> },
            { key: "amount_total", label: "Total", align: "right", render: (r: any) => money(r.amount_total, r.currency_code) },
            { key: "amount_residual", label: "Saldo", align: "right", render: (r: any) => (r.state === "posted" ? money(r.amount_residual, r.currency_code) : "") },
            { key: "state", label: "Estado", render: (r: any) => <span className="flex gap-1"><StateBadge state={r.state} />{r.state === "posted" && <StateBadge state={r.payment_state} />}</span> },
          ]} />
      )}
    </div>
  );
}

type L = { description: string; account_id: number | null; cost_center_id: number | null; quantity: string; unit_price: string; discount_pct: string; tax_codes: string[] };

export function InvoiceForm() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const isNew = id === "nueva";
  const nav = useNavigate();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api.get<any>(`/invoices/${id}`), enabled: !isNew });
  const mt = isNew ? sp.get("tipo") || "out_invoice" : q.data?.move_type;
  const sale = mt?.startsWith("out");
  const accounts = useAccounts();
  const partners = usePartners(sale ? "customer" : "supplier");
  const taxes = useTaxes();
  const cc = useCostCenters();
  const company = useCompany();
  const lineAccounts = useMemo(() => (accounts.data || []).filter((a) => !a.is_group && a.active && (sale ? a.account_class === "income" : ["expense", "asset"].includes(a.account_class))), [accounts.data, sale]);
  const vatTaxes = (taxes.data || []).filter((t) => !t.is_withholding && t.active && (t.scope === (sale ? "sale" : "purchase") || t.scope === "both") && t.tax_kind.startsWith("vat") || t.code === "EXENTO");
  const whTaxes = (taxes.data || []).filter((t) => t.is_withholding && t.active && (t.scope === (sale ? "sale" : "purchase") || t.scope === "both") && t.tax_kind !== "payroll");
  const defaultTax = sale ? "IVA-15" : "IVA-15-C";
  const [h, setH] = useState<any>({ move_type: mt, partner_id: null, date: today(), due_date: "", currency_code: "NIO", supplier_reference: "", withholding_codes: [], notes: "", branch_id: localStorage.getItem("systra.branch") || "" });
  const [lines, setLines] = useState<L[]>([]);
  const [confirm, setConfirm] = useState<"" | "cancel" | "delete">("");
  const [payOpen, setPayOpen] = useState(false);
  useEffect(() => {
    if (q.data) {
      const d = q.data;
      setH({ move_type: d.move_type, partner_id: d.partner_id, date: d.date, due_date: d.due_date, currency_code: d.currency_code, supplier_reference: d.supplier_reference || "", withholding_codes: d.withholding_codes || [], notes: d.notes || "", branch_id: d.branch_id || "" });
      setLines(d.lines.map((l: any) => ({ description: l.description, account_id: l.account_id, cost_center_id: l.cost_center_id, quantity: String(Number(l.quantity)), unit_price: String(Number(l.unit_price)), discount_pct: String(Number(l.discount_pct)), tax_codes: l.tax_codes })));
    } else if (isNew && lines.length === 0) {
      setH((x: any) => ({ ...x, move_type: mt }));
      setLines([{ description: "", account_id: null, cost_center_id: null, quantity: "1", unit_price: "", discount_pct: "0", tax_codes: [defaultTax] }]);
    }
  }, [q.data, mt]);
  const editable = isNew || q.data?.state === "draft";
  const rate = (taxes.data || []).reduce((m: any, t: any) => ({ ...m, [t.code]: Number(t.rate) }), {});
  const calc = lines.map((l) => {
    const sub = Math.round(Number(l.quantity || 0) * Number(l.unit_price || 0) * (1 - Number(l.discount_pct || 0) / 100) * 100) / 100;
    const tax = l.tax_codes.reduce((s, c) => s + Math.round(sub * (rate[c] || 0)) / 100, 0);
    return { sub, tax };
  });
  const untaxed = calc.reduce((s, c) => s + c.sub, 0), tax = calc.reduce((s, c) => s + c.tax, 0);
  const whPreview = h.withholding_codes.reduce((s: number, c: string) => s + Math.round(untaxed * (rate[c] || 0)) / 100, 0);
  const body = (post: boolean) => ({ ...h, due_date: h.due_date || null, branch_id: h.branch_id || null, post,
    lines: lines.filter((l) => l.account_id).map((l) => ({ ...l, quantity: Number(l.quantity), unit_price: Number(l.unit_price || 0), discount_pct: Number(l.discount_pct || 0) })) });
  const save = useAction((post: boolean) => (isNew ? api.post("/invoices", body(post)) : api.put(`/invoices/${id}`, body(post))),
    { ok: (r) => (r.state === "posted" ? `Documento ${r.number} validado y contabilizado` : "Borrador guardado"), invalidate: ["invoices", "dashboard", "partners"], onDone: (r) => nav(`/facturas/${r.id}`, { replace: true }) });
  const post = useAction(() => api.post(`/invoices/${id}/post`), { ok: "Documento validado", invalidate: ["invoices"], onDone: () => q.refetch() });
  const cancel = useAction(() => api.post(`/invoices/${id}/cancel`, {}), { ok: "Documento anulado (asiento revertido)", invalidate: ["invoices"], onDone: () => { setConfirm(""); q.refetch(); } });
  const del = useAction(() => api.del(`/invoices/${id}`), { ok: "Borrador eliminado", invalidate: ["invoices"], onDone: () => nav(sale ? "/ventas" : "/compras") });
  if (!isNew && q.isLoading) return <Spinner />;
  const d = q.data;
  const cur = h.currency_code;
  const setL = (i: number, p: Partial<L>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...p } : l)));
  const title = { out_invoice: "Factura de venta", out_refund: "Nota de crédito a cliente", in_invoice: "Factura de compra / gasto", in_refund: "Nota de crédito de proveedor" }[mt as string] || "Documento";
  return (
    <div>
      <PageHeader title={isNew ? `Nueva ${title.toLowerCase()}` : `${title} ${d?.number || "(borrador)"}`} icon={sale ? <Receipt size={20} /> : <ShoppingCart size={20} />}
        actions={<>
          {d && <><StateBadge state={d.state} />{d.state === "posted" && <StateBadge state={d.payment_state} />}</>}
          {editable && can("invoices.write") && <button className="btn-secondary" disabled={save.isPending} onClick={() => save.mutate(false)}><Save size={15} /> Guardar borrador</button>}
          {editable && can("invoices.post") && <button className="btn-primary" disabled={save.isPending} onClick={() => (isNew ? save.mutate(true) : save.mutate(true))}><CheckCircle2 size={15} /> Validar</button>}
          {d?.state === "posted" && Number(d.amount_residual) > 0 && can("payments.write") && (d.move_type === "out_invoice" || d.move_type === "in_invoice") &&
            <button className="btn-accent" onClick={() => setPayOpen(true)}><Wallet size={15} /> Registrar {sale ? "cobro" : "pago"}</button>}
          {d && d.state !== "cancelled" && !isNew && can("invoices.post") && d.state === "posted" && <button className="btn-secondary" onClick={() => setConfirm("cancel")}><Ban size={15} /> Anular</button>}
          {d && <Link className="btn-secondary" to={`/facturas/${d.id}/imprimir`}><Printer size={15} /> Imprimir</Link>}
          {d?.state === "draft" && can("invoices.write") && <button className="btn-ghost text-rose-600" onClick={() => setConfirm("delete")}><Trash2 size={15} /></button>}
        </>} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={sale ? "Cliente" : "Proveedor"} className="lg:col-span-2">
          <SearchSelect items={partners.data || []} value={h.partner_id} disabled={!editable} label={(p) => `${p.name}${p.ruc ? ` · ${p.ruc}` : ""}`}
            onChange={(v, p: any) => setH({ ...h, partner_id: v, withholding_codes: sale ? (p?.is_withholding_agent ? ["RET-IR-2-V"] : []) : h.withholding_codes })} />
        </Field>
        <Field label="Tipo"><select className="input" disabled={!editable} value={h.move_type} onChange={(e) => setH({ ...h, move_type: e.target.value })}>
          {sale ? <><option value="out_invoice">Factura de venta</option><option value="out_refund">Nota de crédito</option></> : <><option value="in_invoice">Factura de compra/gasto</option><option value="in_refund">Nota de crédito de proveedor</option></>}
        </select></Field>
        <Field label="Moneda"><select className="input" disabled={!editable} value={cur} onChange={(e) => setH({ ...h, currency_code: e.target.value })}><option>NIO</option><option>USD</option></select></Field>
        <Field label="Fecha"><input type="date" className="input" disabled={!editable} value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        <Field label="Vencimiento" hint="Vacío = según días de crédito del tercero"><input type="date" className="input" disabled={!editable} value={h.due_date || ""} onChange={(e) => setH({ ...h, due_date: e.target.value })} /></Field>
        {!sale && <Field label="N.º factura del proveedor"><input className="input" disabled={!editable} value={h.supplier_reference} onChange={(e) => setH({ ...h, supplier_reference: e.target.value })} /></Field>}
        {(company.data?.branches?.length || 0) > 1 && <Field label="Sucursal"><select className="input" disabled={!editable} value={h.branch_id} onChange={(e) => setH({ ...h, branch_id: e.target.value })}><option value="">—</option>{company.data.branches.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
        <Field label={sale ? "Retenciones que aplicará el cliente al pagar" : "Retenciones a efectuar al pagar"} className="lg:col-span-2">
          <div className="flex flex-wrap gap-3 pt-1">{whTaxes.map((t) => (
            <label key={t.code} className="flex items-center gap-1.5 text-sm"><input type="checkbox" disabled={!editable} checked={h.withholding_codes.includes(t.code)}
              onChange={(e) => setH({ ...h, withholding_codes: e.target.checked ? [...h.withholding_codes, t.code] : h.withholding_codes.filter((c: string) => c !== t.code) })} />{t.name}</label>
          ))}</div>
        </Field>
      </div>
      <div className="card overflow-x-auto">
        <table className="min-w-full">
          <thead><tr><th className="th">Descripción</th><th className="th">Cuenta</th><th className="th">C. costo</th><th className="th text-right">Cant.</th><th className="th text-right">Precio</th><th className="th text-right">Desc.%</th><th className="th">Impuesto</th><th className="th text-right">Subtotal</th>{editable && <th className="th" />}</tr></thead>
          <tbody>
            {lines.map((l, i) => (
              <tr key={i}>
                <td className="td min-w-[200px]"><input className="input" disabled={!editable} value={l.description} onChange={(e) => setL(i, { description: e.target.value })} /></td>
                <td className="td min-w-[240px]"><SearchSelect items={lineAccounts} value={l.account_id} disabled={!editable} label={accLabel} onChange={(v) => setL(i, { account_id: v })} /></td>
                <td className="td"><select className="input" disabled={!editable} value={l.cost_center_id || ""} onChange={(e) => setL(i, { cost_center_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code}</option>)}</select></td>
                <td className="td w-20"><input className="input text-right" disabled={!editable} value={l.quantity} onChange={(e) => setL(i, { quantity: e.target.value })} /></td>
                <td className="td w-28"><input className="input text-right" disabled={!editable} value={l.unit_price} onChange={(e) => setL(i, { unit_price: e.target.value })} /></td>
                <td className="td w-20"><input className="input text-right" disabled={!editable} value={l.discount_pct} onChange={(e) => setL(i, { discount_pct: e.target.value })} /></td>
                <td className="td w-40"><select className="input" disabled={!editable} value={l.tax_codes[0] || ""} onChange={(e) => setL(i, { tax_codes: e.target.value && e.target.value !== "EXENTO" ? [e.target.value] : [] })}>
                  <option value="">Sin impuesto</option>{vatTaxes.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></td>
                <td className="td num">{num(calc[i]?.sub)}</td>
                {editable && <td className="td"><button className="btn-ghost btn-sm text-rose-600" onClick={() => setLines(lines.filter((_, j) => j !== i))}><Trash2 size={13} /></button></td>}
              </tr>
            ))}
          </tbody>
        </table>
        {editable && <div className="border-t border-slate-100 p-2 dark:border-slate-800"><button className="btn-ghost btn-sm" onClick={() => setLines([...lines, { description: "", account_id: null, cost_center_id: null, quantity: "1", unit_price: "", discount_pct: "0", tax_codes: [defaultTax] }])}><Plus size={13} /> Agregar línea</button></div>}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-4">
          <Field label="Notas"><textarea className="input" rows={2} disabled={!editable} value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
          {d && d.payments?.length > 0 && (
            <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Pagos aplicados</h4>
              <table className="min-w-full text-sm"><tbody>{d.payments.map((p: any) => (
                <tr key={p.id}><td className="py-1 font-mono text-xs">{p.number}</td><td>{fdate(p.date)}</td><td><StateBadge state={p.state === "posted" ? "posted" : "cancelled"} /></td><td className="num">{money(p.amount, cur)}</td><td className="num text-xs text-slate-500">ret. {num(p.withholding)}</td></tr>
              ))}</tbody></table></div>
          )}
          {d && <Attachments model="Invoice" id={d.id} />}
        </div>
        <div className="card h-fit p-4 text-sm">
          <div className="flex justify-between py-1"><span>Subtotal</span><span className="tabular-nums">{money(untaxed, cur)}</span></div>
          <div className="flex justify-between py-1"><span>IVA</span><span className="tabular-nums">{money(tax, cur)}</span></div>
          <div className="flex justify-between border-t border-slate-200 py-2 text-base font-semibold dark:border-slate-700"><span>Total</span><span className="tabular-nums">{money(untaxed + tax, cur)}</span></div>
          {whPreview > 0 && <div className="flex justify-between py-1 text-slate-500"><span>Retenciones al pago (est.)</span><span className="tabular-nums">- {money(whPreview, cur)}</span></div>}
          {d?.state === "posted" && <div className="flex justify-between py-1 font-medium text-amber-700"><span>Saldo pendiente</span><span className="tabular-nums">{money(d.amount_residual, cur)}</span></div>}
          {d?.entry_id && <Link to={`/asientos/${d.entry_id}`} className="mt-2 inline-block text-xs text-brand-600 hover:underline">Ver asiento contable →</Link>}
          {cur !== "NIO" && d && <p className="mt-1 text-xs text-slate-500">TC del documento: {Number(d.exchange_rate).toFixed(4)}</p>}
        </div>
      </div>
      <Confirm open={confirm === "cancel"} danger title="Anular documento" text="Se revertirá el asiento contable. Solo es posible si no tiene pagos aplicados." onClose={() => setConfirm("")} onConfirm={() => cancel.mutate(undefined)} />
      <Confirm open={confirm === "delete"} danger title="Eliminar borrador" text="Se eliminará este documento en borrador." onClose={() => setConfirm("")} onConfirm={() => del.mutate(undefined)} />
      {payOpen && d && <PaymentModal open onClose={() => { setPayOpen(false); q.refetch(); }} type={sale ? "inbound" : "outbound"} partnerId={d.partner_id} invoice={d} />}
    </div>
  );
}
