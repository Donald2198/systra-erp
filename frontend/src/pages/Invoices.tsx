import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Ban, CheckCircle2, FilePlus2, FileSpreadsheet, Info, Link2, Plus, Printer, Save, Trash2, Wallet } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useCompany, useCostCenters, usePartners, useTaxes } from "../lib/hooks";
import { useToast } from "../lib/toast";
import Attachments from "../components/Attachments";
import { Confirm, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";
import ProductPicker, { PickedProduct } from "../components/ProductPicker";
import { clearUnsaved, useUnsaved } from "../lib/unsaved";
import PaymentModal from "./PaymentModal";

export function InvoiceList({ kind, types, title, subtitle }: { kind: "sale" | "purchase" | "all"; types?: string; title?: string; subtitle?: string }) {
  const nav = useNavigate();
  const { can } = useAuth();
  const toast = useToast();
  const [sp] = useSearchParams();
  const [f, setF] = useState({ q: "", state: "", payment_state: "", date_from: "", date_to: "", overdue: sp.get("overdue") || "" });
  const params = { kind, ...f, ...(types ? { move_types: types } : {}) };
  const q = useQuery({ queryKey: ["invoices", params], queryFn: () => api.get<any>("/invoices", { ...params, limit: 2000 }) });
  const sale = kind === "sale";
  const tlist = (types || "").split(",").filter(Boolean);
  const newButtons = types ? tlist : [sale ? "out_invoice" : "in_invoice"];
  return (
    <div>
      <PageHeader title={title || (sale ? "Facturación de ventas" : "Facturas de proveedores")} subtitle={subtitle || (sale ? "Facturas de venta a clientes" : "Facturas de proveedores y gastos")}
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/invoices", { ...params, format: "xlsx" }).catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>}
          {can("invoices.write") && newButtons.map((t, i) => (
            <Link key={t} to={`/facturas/nueva?tipo=${t}`} className={i === 0 ? "btn-primary" : "btn-secondary"}><Plus size={15} /> {t === "out_invoice" ? "Nueva factura" : t === "in_invoice" ? "Registrar compra/gasto" : DOC_TITLES[t]}</Link>
          ))}
        </>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <Kpi label="Documentos" value={q.data?.total ?? "…"} />
        <Kpi label="Total (C$)" value={money(q.data?.sum_total_nio)} tone="accent" />
        <Kpi label="Saldo pendiente (C$)" value={money(q.data?.sum_residual_nio)} tone="amber" />
      </div>
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3 lg:grid-cols-6">
        <input className="input" placeholder="Número, tercero, RUC, referencia" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select className="input" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })}><option value="">Todos los estados</option><option value="draft">Borrador</option><option value="posted">Validada</option><option value="cancelled">Anulada</option></select>
        <select className="input" value={f.payment_state} onChange={(e) => setF({ ...f, payment_state: e.target.value })}><option value="">Estado de pago</option><option value="not_paid">Pendiente</option><option value="partial">Parcial</option><option value="paid">Pagada / aplicada</option></select>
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
            { key: "partner_name", label: kind === "all" ? "Tercero" : sale ? "Cliente" : "Proveedor", className: "max-w-xs truncate" },
            { key: "partner_ruc", label: "RUC", render: (r: any) => <span className="text-xs">{r.partner_ruc || ""}</span> },
            ...(kind !== "sale" ? [{ key: "supplier_reference", label: "Ref. proveedor" }] : []),
            { key: "due_date", label: "Vence", render: (r: any) => <span className={r.days_overdue ? "text-rose-600 font-medium" : ""}>{fdate(r.due_date)}{r.days_overdue ? ` (${r.days_overdue}d)` : ""}</span> },
            { key: "amount_total", label: "Total", align: "right", render: (r: any) => money(r.amount_total, r.currency_code) },
            { key: "amount_residual", label: "Saldo", align: "right", render: (r: any) => (r.state === "posted" ? money(r.amount_residual, r.currency_code) : "") },
            { key: "state", label: "Estado", render: (r: any) => <span className="flex gap-1"><StateBadge state={r.state} />{r.state === "posted" && <StateBadge state={r.payment_state} />}</span> },
          ]} />
      )}
    </div>
  );
}

type L = {
  product_id: number | null; product_label: string; product_kind: string | null; description: string; account_id: number | null;
  cost_center_id: number | null; quantity: string; unit_price: string; discount_pct: string; tax_codes: string[]; uom: string;
  origin_line_id: number | null; available: number | null;
};
const emptyLine = (tax: string): L => ({ product_id: null, product_label: "", product_kind: null, description: "", account_id: null, cost_center_id: null,
  quantity: "1", unit_price: "", discount_pct: "0", tax_codes: tax ? [tax] : [], uom: "", origin_line_id: null, available: null });

export const DOC_TITLES: Record<string, string> = {
  out_invoice: "Factura de venta", out_refund: "Nota de crédito a cliente", out_debit: "Nota de débito a cliente",
  in_invoice: "Factura de compra / gasto", in_refund: "Nota de crédito de proveedor", in_debit: "Nota de débito de proveedor",
};
const NOTE = ["out_refund", "out_debit", "in_refund", "in_debit"];
const inboundTypes = ["out_invoice", "out_debit", "in_refund"];

export function InvoiceForm() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const isNew = id === "nueva";
  const nav = useNavigate();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api.get<any>(`/invoices/${id}`), enabled: !isNew });
  const originId = isNew ? Number(sp.get("origen") || 0) : 0;
  const origin = useQuery({ queryKey: ["invoice", String(originId)], queryFn: () => api.get<any>(`/invoices/${originId}`), enabled: !!originId });
  const reasons = useQuery({ queryKey: ["invoice-reasons"], queryFn: () => api.get<any>("/invoice-reasons"), staleTime: 300_000 });
  const mtParam = isNew ? sp.get("tipo") || "out_invoice" : q.data?.move_type;
  const [h, setH0] = useState<any>({ move_type: mtParam, partner_id: null, date: today(), due_date: "", currency_code: "NIO", supplier_reference: "", withholding_codes: [],
    notes: "", branch_id: localStorage.getItem("systra.branch") || "", warehouse_id: "", reason: "", refund_of_id: null });
  const mt: string = h.move_type || mtParam;
  const sale = mt?.startsWith("out");
  const isNote = NOTE.includes(mt);
  const movesStock = mt === "out_invoice" || mt === "in_invoice";
  const accounts = useAccounts();
  const partners = usePartners(sale ? "customer" : "supplier");
  const taxes = useTaxes();
  const cc = useCostCenters();
  const company = useCompany();
  const warehouses = useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<any[]>("/warehouses"), staleTime: 60_000, retry: false, enabled: can("products.read") });
  const lineAccounts = useMemo(() => (accounts.data || []).filter((a) => !a.is_group && a.active && (sale ? a.account_class === "income" : ["expense", "asset", "liability"].includes(a.account_class))), [accounts.data, sale]);
  const vatTaxes = (taxes.data || []).filter((t) => !t.is_withholding && t.active && (t.scope === (sale ? "sale" : "purchase") || t.scope === "both") && t.tax_kind.startsWith("vat") || t.code === "EXENTO");
  const whTaxes = (taxes.data || []).filter((t) => t.is_withholding && t.active && (t.scope === (sale ? "sale" : "purchase") || t.scope === "both") && t.tax_kind !== "payroll");
  const defaultTax = sale ? "IVA-15" : "IVA-15-C";
  const [lines, setLines0] = useState<L[]>([]);
  const [touched, setTouched] = useState(false);
  const setH = (v: any) => { setH0(v); setTouched(true); };
  const setLines = (v: L[]) => { setLines0(v); setTouched(true); };
  const [confirm, setConfirm] = useState<"" | "cancel" | "delete">("");
  const [payOpen, setPayOpen] = useState(false);
  const [applyOpen, setApplyOpen] = useState(false);
  const rateQ = useQuery({ queryKey: ["rate", h.date], queryFn: () => api.get<any>("/exchange-rates/current", { currency: "USD", on: h.date }), enabled: h.currency_code === "USD", retry: false });
  const fx = h.currency_code === "USD" ? Number(rateQ.data?.rate || 0) : 1;

  useEffect(() => {
    if (q.data) {
      const d = q.data;
      setH0({ move_type: d.move_type, partner_id: d.partner_id, date: d.date, due_date: d.due_date, currency_code: d.currency_code, supplier_reference: d.supplier_reference || "",
        withholding_codes: d.withholding_codes || [], notes: d.notes || "", branch_id: d.branch_id || "", warehouse_id: d.warehouse_id || "", reason: d.reason || "", refund_of_id: d.refund_of_id || null });
      setLines0(d.lines.map((l: any) => ({ product_id: l.product_id, product_label: l.product_id ? `${l.product_ref || ""} · ${l.product_name || l.description}` : "",
        product_kind: l.product_kind, description: l.description, account_id: l.account_id, cost_center_id: l.cost_center_id, quantity: String(Number(l.quantity)),
        unit_price: String(Number(l.unit_price)), discount_pct: String(Number(l.discount_pct)), tax_codes: l.tax_codes, uom: l.uom || "", origin_line_id: l.origin_line_id, available: null })));
      setTouched(false);
    } else if (isNew && origin.data) {
      const o = origin.data;
      setH0((x: any) => ({ ...x, move_type: mtParam, partner_id: o.partner_id, currency_code: o.currency_code, branch_id: o.branch_id || "", warehouse_id: o.warehouse_id || "",
        refund_of_id: o.id, withholding_codes: [], notes: `Referente a ${o.number}` }));
      setLines0(o.lines.map((l: any) => ({ product_id: l.product_id, product_label: l.product_id ? `${l.product_ref || ""} · ${l.product_name || l.description}` : "",
        product_kind: l.product_kind, description: l.description, account_id: l.account_id, cost_center_id: l.cost_center_id, quantity: String(Number(l.quantity)),
        unit_price: String(Number(l.unit_price)), discount_pct: String(Number(l.discount_pct)), tax_codes: l.tax_codes, uom: l.uom || "", origin_line_id: l.id, available: null })));
    } else if (isNew && !originId && lines.length === 0) {
      setH0((x: any) => ({ ...x, move_type: mtParam }));
      setLines0([emptyLine(defaultTax)]);
    }
  }, [q.data, origin.data, mtParam]); // eslint-disable-line
  const editable = isNew || q.data?.state === "draft";
  useUnsaved(editable && touched);

  // facturas originales del tercero (para notas)
  const originals = useQuery({
    queryKey: ["originals", h.partner_id, sale],
    queryFn: () => api.get<any>("/invoices", { kind: sale ? "sale" : "purchase", partner_id: h.partner_id, state: "posted", move_types: sale ? "out_invoice" : "in_invoice", limit: 500 }),
    enabled: isNote && editable && !!h.partner_id,
  });

  const rate = (taxes.data || []).reduce((m: any, t: any) => ({ ...m, [t.code]: Number(t.rate) }), {});
  const calc = lines.map((l) => {
    const sub = Math.round(Number(l.quantity || 0) * Number(l.unit_price || 0) * (1 - Number(l.discount_pct || 0) / 100) * 100) / 100;
    const tax = l.tax_codes.reduce((s, c) => s + Math.round(sub * (rate[c] || 0)) / 100, 0);
    return { sub, tax };
  });
  const untaxed = calc.reduce((s, c) => s + c.sub, 0), tax = calc.reduce((s, c) => s + c.tax, 0);
  const whPreview = h.withholding_codes.reduce((s: number, c: string) => s + Math.round(untaxed * (rate[c] || 0)) / 100, 0);
  const body = (post: boolean) => ({ ...h, due_date: h.due_date || null, branch_id: h.branch_id || null, warehouse_id: h.warehouse_id || null,
    reason: h.reason || null, refund_of_id: isNote ? h.refund_of_id || null : null, post,
    lines: lines.filter((l) => l.account_id || l.product_id).map((l) => ({ description: l.description, account_id: l.account_id, cost_center_id: l.cost_center_id,
      product_id: l.product_id, uom: l.uom || null, origin_line_id: l.origin_line_id, quantity: Number(l.quantity), unit_price: Number(l.unit_price || 0),
      discount_pct: Number(l.discount_pct || 0), tax_codes: l.tax_codes })) });
  const done = (r: any) => { clearUnsaved(); setTouched(false); nav(`/facturas/${r.id}`, { replace: true }); q.refetch(); };
  const save = useAction((post: boolean) => (isNew ? api.post("/invoices", body(post)) : api.put(`/invoices/${id}`, body(post))),
    { ok: (r) => (r.state === "posted" ? `Documento ${r.number} validado y contabilizado` : "Borrador guardado"), invalidate: ["invoices", "dashboard", "partners", "stock", "products"], onDone: done });
  const cancel = useAction(() => api.post(`/invoices/${id}/cancel`, {}), { ok: "Documento anulado (asiento revertido)", invalidate: ["invoices", "stock", "products"], onDone: () => { setConfirm(""); q.refetch(); } });
  const del = useAction(() => api.del(`/invoices/${id}`), { ok: "Borrador eliminado", invalidate: ["invoices"], onDone: () => { clearUnsaved(); nav(sale ? "/ventas" : "/compras"); } });
  const unrec = useAction((rid: number) => api.post(`/invoices/reconciliations/${rid}/cancel`), { ok: "Aplicación anulada", invalidate: ["invoices"], onDone: () => q.refetch() });
  if (!isNew && q.isLoading) return <Spinner />;
  const d = q.data;
  const cur = h.currency_code;
  const setL = (i: number, p: Partial<L>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...p } : l)));
  const pickProduct = (i: number, p: PickedProduct) => {
    const base = Number(sale ? p.sale_price : p.purchase_price);
    const price = cur === "USD" ? (fx ? base / fx : 0) : base;
    const tc = (sale ? p.sale_tax_codes : p.purchase_tax_codes) || [];
    setL(i, { product_id: p.id, product_label: `${p.code} · ${p.name}`, product_kind: p.kind, description: p.name, uom: p.uom,
      unit_price: price ? String(Math.round(price * 100) / 100) : "", tax_codes: tc.length ? tc.filter((c) => c !== "EXENTO") : [],
      account_id: sale ? p.income_account_id : null, available: p.kind === "product" ? Number(p.qty_in_warehouse ?? p.qty_on_hand) : null });
  };
  const title = DOC_TITLES[mt] || "Documento";
  const whList = (warehouses.data || []).filter((w: any) => w.active !== false);
  const hasStorable = lines.some((l) => l.product_kind === "product");
  const payType: "inbound" | "outbound" = inboundTypes.includes(d?.move_type) ? "inbound" : "outbound";
  const isCredit = d && ["out_refund", "in_refund"].includes(d.move_type);
  const stockIssues = (d?.stock_check || []).filter((s: any) => !s.ok);
  return (
    <div>
      <PageHeader title={isNew ? `Nueva ${title.toLowerCase()}` : `${title} ${d?.number || "(borrador)"}`}
        subtitle={d?.source_label ? `Origen: ${d.source_label}` : d?.refund_of ? `Referente a la factura ${d.refund_of.number}` : undefined}
        actions={<>
          {d && <><StateBadge state={d.state} />{d.state === "posted" && <StateBadge state={d.payment_state} />}</>}
          {editable && can("invoices.write") && <button className="btn-secondary" disabled={save.isPending} onClick={() => save.mutate(false)}><Save size={15} /> Guardar borrador</button>}
          {editable && can("invoices.post") && <button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(true)}><CheckCircle2 size={15} /> Validar</button>}
          {d?.state === "posted" && Number(d.amount_residual) > 0 && can("payments.write") && !isCredit &&
            <button className="btn-accent" onClick={() => setPayOpen(true)}><Wallet size={15} /> Registrar {payType === "inbound" ? "cobro" : "pago"}</button>}
          {d?.state === "posted" && Number(d.amount_residual) > 0 && can("payments.write") && isCredit && <>
            <button className="btn-accent" onClick={() => setApplyOpen(true)}><Link2 size={15} /> Aplicar a factura</button>
            <button className="btn-secondary" onClick={() => setPayOpen(true)}><Wallet size={15} /> {d.move_type === "out_refund" ? "Reembolsar al cliente" : "Registrar reembolso recibido"}</button>
          </>}
          {d?.state === "posted" && ["out_invoice", "in_invoice"].includes(d.move_type) && can("invoices.write") && <NoteMenu inv={d} canReturn={can("returns.write")} />}
          {d && d.state === "posted" && can("invoices.post") && <button className="btn-secondary" onClick={() => setConfirm("cancel")}><Ban size={15} /> Anular</button>}
          {d && <Link className="btn-secondary" to={`/facturas/${d.id}/imprimir`}><Printer size={15} /> Imprimir / PDF</Link>}
          {d?.state === "draft" && can("invoices.write") && <button className="btn-ghost text-rose-600" onClick={() => setConfirm("delete")}><Trash2 size={15} /></button>}
        </>} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={sale ? "Cliente" : "Proveedor"} className="lg:col-span-2">
          <SearchSelect items={partners.data || []} value={h.partner_id} disabled={!editable || !!originId} label={(p) => `${p.name}${p.ruc ? ` · ${p.ruc}` : ""}`}
            onChange={(v, p: any) => setH({ ...h, partner_id: v, refund_of_id: null, withholding_codes: sale && !isNote ? (p?.is_withholding_agent ? ["RET-IR-2-V"] : []) : h.withholding_codes })} />
        </Field>
        <Field label="Tipo"><select className="input" disabled={!editable || !!originId} value={mt} onChange={(e) => setH({ ...h, move_type: e.target.value, refund_of_id: null })}>
          {(sale ? ["out_invoice", "out_refund", "out_debit"] : ["in_invoice", "in_refund", "in_debit"]).map((t) => <option key={t} value={t}>{DOC_TITLES[t]}</option>)}
        </select></Field>
        <Field label="Moneda"><select className="input" disabled={!editable || !!h.refund_of_id} value={cur} onChange={(e) => setH({ ...h, currency_code: e.target.value })}><option>NIO</option><option>USD</option></select></Field>
        <Field label="Fecha"><input type="date" className="input" disabled={!editable} value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        <Field label="Vencimiento" hint="Vacío = según días de crédito del tercero"><input type="date" className="input" disabled={!editable} value={h.due_date || ""} onChange={(e) => setH({ ...h, due_date: e.target.value })} /></Field>
        {!sale && <Field label={isNote ? "N.º de nota del proveedor" : "N.º factura del proveedor"}><input className="input" disabled={!editable} value={h.supplier_reference} onChange={(e) => setH({ ...h, supplier_reference: e.target.value })} /></Field>}
        {(company.data?.branches?.length || 0) > 1 && <Field label="Sucursal"><select className="input" disabled={!editable} value={h.branch_id} onChange={(e) => setH({ ...h, branch_id: e.target.value })}><option value="">—</option>{company.data.branches.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
        {movesStock && whList.length > 0 && !d?.source_model && (
          <Field label={sale ? "Bodega de salida" : "Bodega de entrada"} hint={hasStorable ? "Los productos almacenables mueven inventario al validar" : "Solo aplica a productos almacenables"}>
            <select className="input" disabled={!editable} value={h.warehouse_id} onChange={(e) => setH({ ...h, warehouse_id: e.target.value ? Number(e.target.value) : "" })}>
              <option value="">Predeterminada</option>{whList.map((w: any) => <option key={w.id} value={w.id}>{w.name}{w.branch_name ? ` (${w.branch_name})` : ""}</option>)}
            </select>
          </Field>
        )}
        {isNote && <>
          <Field label="Motivo de la nota *"><select className="input" disabled={!editable} value={h.reason} onChange={(e) => setH({ ...h, reason: e.target.value })}>
            <option value="">Seleccione…</option>{Object.entries(reasons.data?.reasons || {}).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}
          </select></Field>
          <Field label="Factura original" className="lg:col-span-2" hint="Recomendado: vincula la nota con la factura que corrige">
            {editable ? <SearchSelect items={originals.data?.items || []} value={h.refund_of_id} disabled={!h.partner_id || !!originId}
              label={(i: any) => `${i.number} · ${fdate(i.date)} · ${money(i.amount_total, i.currency_code)}`}
              onChange={(v, i: any) => setH({ ...h, refund_of_id: v, currency_code: i?.currency_code || h.currency_code })} />
              : d?.refund_of ? <Link className="input block text-brand-600" to={`/facturas/${d.refund_of.id}`}>{d.refund_of.number} · {fdate(d.refund_of.date)}</Link> : <p className="input text-slate-400">Sin factura vinculada</p>}
          </Field>
        </>}
        {!isNote && <Field label={sale ? "Retenciones que aplicará el cliente al pagar" : "Retenciones a efectuar al pagar"} className="lg:col-span-2">
          <div className="flex flex-wrap gap-3 pt-1">{whTaxes.map((t) => (
            <label key={t.code} className="flex items-center gap-1.5 text-sm"><input type="checkbox" disabled={!editable} checked={h.withholding_codes.includes(t.code)}
              onChange={(e) => setH({ ...h, withholding_codes: e.target.checked ? [...h.withholding_codes, t.code] : h.withholding_codes.filter((c: string) => c !== t.code) })} />{t.name}</label>
          ))}</div>
        </Field>}
      </div>
      {isNote && editable && mt.endsWith("refund") && (
        <p className="mb-3 flex items-start gap-2 rounded-lg bg-sky-50 p-3 text-xs text-sky-800 dark:bg-sky-900/30 dark:text-sky-200">
          <Info size={14} className="mt-0.5 shrink-0" /> Esta nota ajusta el saldo y la contabilidad, pero no mueve inventario. Si la mercadería regresa físicamente a bodega, registre la operación en
          <Link to={sale ? "/ventas/devoluciones" : "/compras/devoluciones"} className="font-medium underline">Devoluciones</Link>: allí se genera la nota de crédito automáticamente.
        </p>
      )}
      {stockIssues.length > 0 && (
        <p className="mb-3 flex items-start gap-2 rounded-lg bg-rose-50 p-3 text-xs text-rose-800 dark:bg-rose-900/30 dark:text-rose-200">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" />
          Existencias insuficientes en la bodega: {stockIssues.map((s: any) => `${s.code} ${s.name} (requiere ${num(s.required)}, hay ${num(s.available)})`).join("; ")}. No se podrá validar.
        </p>
      )}
      <div className="card overflow-x-auto">
        <table className="min-w-full">
          <thead><tr><th className="th">Producto</th><th className="th">Descripción</th><th className="th">Cuenta</th><th className="th">C. costo</th><th className="th text-right">Cant.</th><th className="th">Unidad</th><th className="th text-right">Precio</th><th className="th text-right">Desc.%</th><th className="th">Impuesto</th><th className="th text-right">Subtotal</th>{editable && <th className="th" />}</tr></thead>
          <tbody>
            {lines.map((l, i) => {
              const short = l.available != null && sale && movesStock && Number(l.quantity || 0) > l.available;
              return (
                <tr key={i}>
                  <td className="td min-w-[220px]">
                    <ProductPicker value={l.product_id} label={l.product_label} disabled={!editable} sale={sale} warehouseId={h.warehouse_id || null}
                      onSelect={(p) => pickProduct(i, p)} onClear={() => setL(i, { product_id: null, product_label: "", product_kind: null, available: null, uom: "" })} />
                    {l.product_kind === "product" && l.available != null && editable &&
                      <span className={`mt-0.5 block text-[11px] ${short ? "text-rose-600" : "text-slate-500"}`}>Existencia: {num(l.available)}{short ? " · insuficiente" : ""}</span>}
                    {l.product_kind === "service" && <span className="mt-0.5 block text-[11px] text-slate-500">Servicio: no mueve inventario</span>}
                  </td>
                  <td className="td min-w-[200px]"><input className="input" disabled={!editable} value={l.description} onChange={(e) => setL(i, { description: e.target.value })} /></td>
                  <td className="td min-w-[220px]">
                    {l.product_id && !l.account_id ? <span className="input block truncate text-xs text-slate-500">Cuenta del producto</span>
                      : <SearchSelect items={lineAccounts} value={l.account_id} disabled={!editable} label={accLabel} onChange={(v) => setL(i, { account_id: v })} />}
                  </td>
                  <td className="td"><select className="input" disabled={!editable} value={l.cost_center_id || ""} onChange={(e) => setL(i, { cost_center_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code}</option>)}</select></td>
                  <td className="td min-w-[80px]"><input className={`input text-right ${short ? "border-rose-400" : ""}`} disabled={!editable} value={l.quantity} onChange={(e) => setL(i, { quantity: e.target.value })} /></td>
                  <td className="td min-w-[80px]"><input className="input" disabled={!editable || !!l.product_id} value={l.uom} placeholder="—" onChange={(e) => setL(i, { uom: e.target.value })} /></td>
                  <td className="td min-w-[110px]"><input className="input text-right" disabled={!editable} value={l.unit_price} onChange={(e) => setL(i, { unit_price: e.target.value })} /></td>
                  <td className="td min-w-[72px]"><input className="input text-right" disabled={!editable} value={l.discount_pct} onChange={(e) => setL(i, { discount_pct: e.target.value })} /></td>
                  <td className="td min-w-[150px]"><select className="input" disabled={!editable} value={l.tax_codes[0] || ""} onChange={(e) => setL(i, { tax_codes: e.target.value && e.target.value !== "EXENTO" ? [e.target.value] : [] })}>
                    <option value="">Sin impuesto</option>{vatTaxes.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></td>
                  <td className="td num">{num(calc[i]?.sub)}</td>
                  {editable && <td className="td"><button className="btn-ghost btn-sm text-rose-600" onClick={() => setLines(lines.filter((_, j) => j !== i))}><Trash2 size={13} /></button></td>}
                </tr>
              );
            })}
          </tbody>
        </table>
        {editable && <div className="border-t border-slate-100 p-2 dark:border-slate-800"><button className="btn-ghost btn-sm" onClick={() => setLines([...lines, emptyLine(defaultTax)])}><Plus size={13} /> Agregar línea</button>
          <span className="ml-2 text-xs text-slate-400">Elija un producto del catálogo de Inventarios o deje el producto vacío para un concepto manual con su cuenta contable.</span></div>}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Field label="Notas"><textarea className="input" rows={2} disabled={!editable} value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
          {d && (d.picking || d.warehouse_name || d.created_by_name) && (
            <div className="card grid gap-2 p-4 text-sm sm:grid-cols-3">
              {d.warehouse_name && <p><span className="block text-xs text-slate-500">Bodega</span>{d.warehouse_name}</p>}
              {d.picking && <p><span className="block text-xs text-slate-500">Movimiento de inventario</span><Link className="text-brand-600 hover:underline" to="/inventario/despachos">{d.picking.number}</Link></p>}
              {d.created_by_name && <p><span className="block text-xs text-slate-500">Registrado por</span>{d.created_by_name}</p>}
              {d.reason_label && <p><span className="block text-xs text-slate-500">Motivo</span>{d.reason_label}</p>}
            </div>
          )}
          {d && d.payments?.length > 0 && (
            <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Pagos aplicados</h4>
              <table className="min-w-full text-sm"><tbody>{d.payments.map((p: any) => (
                <tr key={p.id}><td className="py-1 font-mono text-xs">{p.number}</td><td>{fdate(p.date)}</td><td><StateBadge state={p.state === "posted" ? "posted" : "cancelled"} /></td><td className="num">{money(p.amount, cur)}</td><td className="num text-xs text-slate-500">ret. {num(p.withholding)}</td></tr>
              ))}</tbody></table></div>
          )}
          {d && d.reconciliations?.length > 0 && (
            <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Notas de crédito aplicadas</h4>
              <table className="min-w-full text-sm"><tbody>{d.reconciliations.map((r: any) => (
                <tr key={r.id}><td className="py-1"><Link className="font-mono text-xs text-brand-600 hover:underline" to={`/facturas/${r.document_id}`}>{r.document}</Link> <span className="text-xs text-slate-500">{r.type_label}</span></td>
                  <td>{fdate(r.date)}</td><td className="num">{money(r.amount, cur)}</td>
                  <td className="text-right">{can("payments.write") && <button className="btn-ghost btn-sm text-rose-600" onClick={() => unrec.mutate(r.id)}>Desaplicar</button>}</td></tr>
              ))}</tbody></table></div>
          )}
          {d && d.notes_issued?.length > 0 && (
            <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Notas emitidas sobre esta factura</h4>
              <table className="min-w-full text-sm"><tbody>{d.notes_issued.map((n: any) => (
                <tr key={n.id}><td className="py-1"><Link className="font-mono text-xs text-brand-600 hover:underline" to={`/facturas/${n.id}`}>{n.number || "(borrador)"}</Link></td>
                  <td className="text-xs">{n.type_label}</td><td className="text-xs text-slate-500">{n.reason_label}</td><td>{fdate(n.date)}</td><td><StateBadge state={n.state} /></td><td className="num">{money(n.amount_total, cur)}</td></tr>
              ))}</tbody></table></div>
          )}
          {d && d.returns?.length > 0 && (
            <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Devoluciones</h4>
              <div className="flex flex-wrap gap-2">{d.returns.map((r: any) => <Link key={r.id} to={`/devoluciones/${r.id}`} className="rounded-lg border border-slate-200 px-2 py-1 font-mono text-xs text-brand-600 hover:bg-slate-50 dark:border-slate-700">{r.number} · {fdate(r.date)}</Link>)}</div></div>
          )}
          {d && <Attachments model="Invoice" id={d.id} />}
        </div>
        <div className="card h-fit p-4 text-sm">
          <div className="flex justify-between py-1"><span>Subtotal</span><span className="tabular-nums">{money(untaxed, cur)}</span></div>
          <div className="flex justify-between py-1"><span>IVA</span><span className="tabular-nums">{money(tax, cur)}</span></div>
          <div className="flex justify-between border-t border-slate-200 py-2 text-base font-semibold dark:border-slate-700"><span>Total</span><span className="tabular-nums">{money(untaxed + tax, cur)}</span></div>
          {whPreview > 0 && <div className="flex justify-between py-1 text-slate-500"><span>Retenciones al pago (est.)</span><span className="tabular-nums">- {money(whPreview, cur)}</span></div>}
          {d?.state === "posted" && <div className="flex justify-between py-1 font-medium text-amber-700"><span>{isCredit ? "Saldo a favor por aplicar" : "Saldo pendiente"}</span><span className="tabular-nums">{money(d.amount_residual, cur)}</span></div>}
          {d?.entry_id && <Link to={`/asientos/${d.entry_id}`} className="mt-2 inline-block text-xs text-brand-600 hover:underline">Ver asiento contable →</Link>}
          {cur !== "NIO" && d && <p className="mt-1 text-xs text-slate-500">TC del documento: {Number(d.exchange_rate).toFixed(4)}</p>}
          {cur !== "NIO" && !d && fx > 0 && <p className="mt-1 text-xs text-slate-500">TC del día: {fx.toFixed(4)} (precios del catálogo convertidos a US$)</p>}
        </div>
      </div>
      <Confirm open={confirm === "cancel"} danger title="Anular documento" text="Se revertirá el asiento contable y, si movió inventario, el movimiento de bodega. Solo es posible si no tiene pagos ni devoluciones aplicadas." onClose={() => setConfirm("")} onConfirm={() => cancel.mutate(undefined)} />
      <Confirm open={confirm === "delete"} danger title="Eliminar borrador" text="Se eliminará este documento en borrador." onClose={() => setConfirm("")} onConfirm={() => del.mutate(undefined)} />
      {payOpen && d && <PaymentModal open onClose={() => { setPayOpen(false); q.refetch(); }} type={payType} partnerId={d.partner_id} invoice={d} />}
      {applyOpen && d && <ApplyCreditModal credit={d} onClose={() => { setApplyOpen(false); q.refetch(); }} />}
    </div>
  );
}

/** Menú para emitir nota de crédito, nota de débito o devolución a partir de una factura validada. */
function NoteMenu({ inv, canReturn }: { inv: any; canReturn: boolean }) {
  const [open, setOpen] = useState(false);
  const sale = inv.move_type === "out_invoice";
  const hasProducts = inv.lines?.some((l: any) => l.product_kind === "product");
  return (
    <div className="relative">
      <button className="btn-secondary" onClick={() => setOpen(!open)} onBlur={() => setTimeout(() => setOpen(false), 150)}><FilePlus2 size={15} /> Notas y devoluciones</button>
      {open && (
        <div className="pop-in absolute right-0 z-30 mt-1 w-64 card py-1 text-sm shadow-xl">
          <Link className="block px-3 py-2 hover:bg-slate-50 dark:hover:bg-slate-800" to={`/facturas/nueva?tipo=${sale ? "out_refund" : "in_refund"}&origen=${inv.id}`}>Nota de crédito<span className="block text-xs text-slate-500">Descuento, error de facturación, ajuste</span></Link>
          <Link className="block px-3 py-2 hover:bg-slate-50 dark:hover:bg-slate-800" to={`/facturas/nueva?tipo=${sale ? "out_debit" : "in_debit"}&origen=${inv.id}`}>Nota de débito<span className="block text-xs text-slate-500">Cargo adicional o diferencia de precio</span></Link>
          {hasProducts && canReturn && <Link className="block px-3 py-2 hover:bg-slate-50 dark:hover:bg-slate-800" to={`/${sale ? "ventas" : "compras"}/devoluciones?factura=${inv.id}`}>Devolución de mercadería<span className="block text-xs text-slate-500">Reingreso o salida de bodega con nota de crédito</span></Link>}
        </div>
      )}
    </div>
  );
}

/** Aplica una nota de crédito (saldo a favor) contra facturas o notas de débito abiertas del mismo tercero. */
function ApplyCreditModal({ credit, onClose }: { credit: any; onClose: () => void }) {
  const sale = credit.move_type === "out_refund";
  const open = useQuery({ queryKey: ["open-charges", credit.partner_id, sale], queryFn: () => api.get<any>("/invoices", {
    kind: sale ? "sale" : "purchase", partner_id: credit.partner_id, state: "posted", move_types: sale ? "out_invoice,out_debit" : "in_invoice,in_debit", limit: 500 }) });
  const items = (open.data?.items || []).filter((i: any) => Number(i.amount_residual) > 0);
  const [alloc, setAlloc] = useState<Record<number, string>>({});
  const total = Object.values(alloc).reduce((s, v) => s + Number(v || 0), 0);
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      for (const [k, v] of Object.entries(alloc)) if (Number(v) > 0) await api.post("/invoices/reconcile", { credit_id: credit.id, debit_id: Number(k), amount: Number(v) });
      toast.ok("Nota de crédito aplicada");
      qc.invalidateQueries({ queryKey: ["invoices"] });
      onClose();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`Aplicar ${credit.number}`} size="lg"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={busy || !total || total > Number(credit.amount_residual) + 0.001} onClick={run}>Aplicar</button></>}>
      <p className="mb-3 text-sm">Saldo disponible: <b>{money(credit.amount_residual, credit.currency_code)}</b>. Total a aplicar: <b className={total > Number(credit.amount_residual) ? "text-rose-600" : ""}>{money(total, credit.currency_code)}</b></p>
      <table className="min-w-full text-sm">
        <thead><tr><th className="th">Documento</th><th className="th">Fecha</th><th className="th text-right">Saldo</th><th className="th text-right">Aplicar</th></tr></thead>
        <tbody>{items.map((i: any) => (
          <tr key={i.id}><td className="td"><span className="font-mono text-xs">{i.number}</span><span className="block text-[11px] text-slate-500">{i.type_label}</span></td><td className="td">{fdate(i.date)}</td>
            <td className="td num">{money(i.amount_residual, i.currency_code)}</td>
            <td className="td w-40"><div className="flex gap-1"><input className="input text-right" value={alloc[i.id] || ""} onChange={(e) => setAlloc({ ...alloc, [i.id]: e.target.value })} />
              <button className="btn-ghost btn-sm" onClick={() => setAlloc({ ...alloc, [i.id]: String(Math.min(Number(i.amount_residual), Number(credit.amount_residual) - total + Number(alloc[i.id] || 0)).toFixed(2)) })}>Máx.</button></div></td></tr>
        ))}
        {!items.length && <tr><td colSpan={4} className="td text-slate-400">El tercero no tiene facturas ni notas de débito pendientes.</td></tr>}</tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">Si las monedas o tipos de cambio difieren, el sistema registra el diferencial cambiario.</p>
    </Modal>
  );
}
