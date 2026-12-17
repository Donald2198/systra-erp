import { useQuery } from "@tanstack/react-query";
import { Ban, CheckCircle2, Download, FileText, HandCoins, PackageCheck, Plus, Printer, Save, Send, ShoppingCart, Trash2, Truck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fdate, money, num, today } from "../../lib/format";
import { useAction, usePartners, useTaxes } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import { Confirm, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, Tabs } from "../../components/ui";
import { OpsBadge, STATES, prodLabel, useProducts, useWarehouses } from "./common";

type Kind = "sale" | "purchase";
const CFG = {
  sale: { api: "/sale-orders", path: "/ventas/pedido", partnerRole: "customer", partner: "Cliente", read: "sales.read", write: "sales.write", confirm: "sales.confirm",
    title: "Pedido de venta", qtyDone: "qty_delivered", qtyInv: "qty_invoiced", taxKey: "sale_tax_codes", priceKey: "sale_price" },
  purchase: { api: "/purchase-orders", path: "/compras/orden", partnerRole: "supplier", partner: "Proveedor", read: "purchases.read", write: "purchases.write", confirm: "purchases.write",
    title: "Orden de compra", qtyDone: "qty_received", qtyInv: "qty_billed", taxKey: "purchase_tax_codes", priceKey: "purchase_price" },
} as const;

export function OrderList({ kind, quotations }: { kind: Kind; quotations?: boolean }) {
  const c = CFG[kind];
  const { can } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [state, setState] = useState("");
  const params: any = kind === "sale" ? { quotations, state: state || undefined } : { state: state || undefined };
  const q = useQuery({ queryKey: [c.api, params], queryFn: () => api.get<any[]>(c.api, params) });
  const summary = useQuery({ queryKey: [c.api, "summary"], queryFn: () => api.get<any>(kind === "sale" ? "/sales/summary" : "/purchases/summary") });
  const rows = q.data || [];
  const s = summary.data || {};
  const title = kind === "sale" ? (quotations ? "Cotizaciones" : "Pedidos de venta") : "Órdenes de compra";
  return (
    <div>
      <PageHeader title={title} icon={kind === "sale" ? <HandCoins size={20} /> : <ShoppingCart size={20} />}
        subtitle={kind === "sale" ? "Cotización → pedido → despacho (costo de ventas) → factura → cobro" : "Solicitud → aprobación → recepción (inventario) → factura del proveedor → pago"}
        actions={<>
          <button className="btn-secondary" onClick={() => api.download(c.api, { ...params, format: "xlsx" }).catch(toast.error)}><Download size={15} /> Exportar</button>
          {can(c.write) && <button className="btn-primary" onClick={() => nav(`${c.path}/nuevo`)}><Plus size={15} /> {kind === "sale" ? "Nueva cotización" : "Nueva solicitud"}</button>}
        </>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        {kind === "sale" ? <>
          <Kpi label="Cotizaciones abiertas" value={s.quotations ?? "—"} /><Kpi label="Por despachar" value={s.to_deliver ?? "—"} tone="amber" />
          <Kpi label="Por facturar" value={s.to_invoice ?? "—"} tone="rose" /><Kpi label="Vendido este mes (sin IVA)" value={money(s.confirmed_month)} tone="emerald" />
        </> : <>
          <Kpi label="Solicitudes en borrador" value={s.rfq ?? "—"} /><Kpi label="Por aprobar" value={s.to_approve ?? "—"} tone="amber" />
          <Kpi label="Por recibir" value={s.to_receive ?? "—"} tone="rose" /><Kpi label="Por facturar" value={s.to_bill ?? "—"} tone="emerald" />
        </>}
      </div>
      {q.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(o) => nav(`${c.path}/${o.id}`)}
        toolbar={<select className="input w-48" value={state} onChange={(e) => setState(e.target.value)}><option value="">Todos los estados</option>
          {(kind === "sale" ? ["draft", "sent", "confirmed", "done", "cancelled"] : ["draft", "to_approve", "approved", "done", "rejected", "cancelled"]).map((x) => <option key={x} value={x}>{STATES[x]?.[0] ?? x}</option>)}</select>}
        columns={[
          { key: "number", label: "Número", render: (o) => <span className="font-mono text-xs">{o.number}</span> }, { key: "date", label: "Fecha", render: (o) => fdate(o.date) },
          { key: "partner_name", label: c.partner }, ...(kind === "sale" ? [{ key: "salesperson_name", label: "Vendedor" }] : [{ key: "tender_ref", label: "Concurso" }]),
          { key: "amount_total", label: "Total", align: "right" as const, render: (o: any) => money(o.amount_total, o.currency_code) },
          { key: "state", label: "Estado", render: (o: any) => <OpsBadge state={o.state} /> },
          { key: "x", label: kind === "sale" ? "Entrega" : "Recepción", render: (o: any) => ["confirmed", "approved", "done"].includes(o.state) ? <OpsBadge state={kind === "sale" ? o.delivery_status : o.receipt_status} /> : "" },
          { key: "y", label: "Facturación", render: (o: any) => ["confirmed", "approved", "done"].includes(o.state) ? <OpsBadge state={kind === "sale" ? o.invoice_status : o.bill_status} /> : "" },
        ]} />}
    </div>
  );
}

type Line = { id?: number; product_id: number | null; description: string; quantity: string; unit_price: string; discount_pct: string; tax_codes: string[]; [k: string]: any };

export function OrderForm({ kind }: { kind: Kind }) {
  const c = CFG[kind];
  const { id } = useParams();
  const isNew = id === "nuevo";
  const nav = useNavigate();
  const { can } = useAuth();
  const partners = usePartners(c.partnerRole);
  const products = useProducts();
  const whs = useWarehouses();
  const taxes = useTaxes();
  const pricelists = useQuery({ queryKey: ["pricelists"], queryFn: () => api.get<any[]>("/pricelists"), enabled: kind === "sale" });
  const q = useQuery({ queryKey: [c.api, id], queryFn: () => api.get<any>(`${c.api}/${id}`), enabled: !isNew });
  const [h, setH] = useState<any>({ partner_id: null, date: today(), currency_code: "NIO", warehouse_id: null, notes: "", pricelist_id: null, commission_pct: "0",
    validity_date: "", expected_date: "", tender_ref: "", supplier_reference: "", withholding_codes: [] });
  const [lines, setLines] = useState<Line[]>([]);
  const [confirm, setConfirm] = useState("");
  const [moveOpen, setMoveOpen] = useState(false);
  useEffect(() => {
    if (q.data) {
      const d = q.data;
      setH({ ...d, validity_date: d.validity_date || "", expected_date: d.expected_date || "", tender_ref: d.tender_ref || "", supplier_reference: d.supplier_reference || "", notes: d.notes || "", withholding_codes: d.withholding_codes || [] });
      setLines(d.lines.map((l: any) => ({ ...l, quantity: String(l.quantity), unit_price: String(l.unit_price), discount_pct: String(l.discount_pct) })));
    }
  }, [q.data]);
  const d = q.data;
  const editable = isNew || ["draft", "sent", "rejected"].includes(d?.state);
  const prodMap = Object.fromEntries((products.data || []).map((p) => [p.id, p]));
  const pl = (pricelists.data || []).find((x) => x.id === h.pricelist_id);
  const rate = (taxes.data || []).reduce((m: any, t: any) => ({ ...m, [t.code]: Number(t.rate) }), {});
  const calc = lines.map((l) => { const sub = Math.round(Number(l.quantity || 0) * Number(l.unit_price || 0) * (1 - Number(l.discount_pct || 0) / 100) * 100) / 100;
    return { sub, tax: l.tax_codes.reduce((s, code) => s + Math.round(sub * (rate[code] || 0)) / 100, 0) }; });
  const untaxed = calc.reduce((s, x) => s + x.sub, 0), tax = calc.reduce((s, x) => s + x.tax, 0);
  const setL = (i: number, p: Partial<Line>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...p } : l)));
  const pickProduct = (i: number, pid: number | null) => {
    const p = pid ? prodMap[pid] : null;
    setL(i, { product_id: pid, description: p?.name || "", unit_price: p ? String(p[c.priceKey]) : "", tax_codes: p ? p[c.taxKey] || [] : [], discount_pct: kind === "sale" && pl ? String(pl.discount_pct) : "0" });
  };
  const body = (confirm: boolean) => ({ ...h, confirm, validity_date: h.validity_date || null, expected_date: h.expected_date || null, tender_ref: h.tender_ref || null,
    pricelist_id: h.pricelist_id || null, warehouse_id: h.warehouse_id || null, commission_pct: Number(h.commission_pct || 0),
    lines: lines.filter((l) => l.product_id).map((l) => ({ product_id: l.product_id, description: l.description, quantity: Number(l.quantity), unit_price: Number(l.unit_price || 0),
      discount_pct: Number(l.discount_pct || 0), tax_codes: l.tax_codes })) });
  const inv = [c.api, "products"];
  const save = useAction((confirm: boolean) => (isNew ? api.post(c.api, body(confirm)) : api.put(`${c.api}/${id}`, body(confirm))),
    { ok: (r) => `${r.number} guardado${["confirmed", "approved"].includes(r.state) ? " y confirmado" : r.state === "to_approve" ? ": pendiente de aprobación" : ""}`, invalidate: inv, onDone: (r) => nav(`${c.path}/${r.id}`, { replace: true }) });
  const act = (path: string, ok: string | ((r: any) => string), payload?: any) => useAction(() => api.post(`${c.api}/${id}/${path}`, payload ?? {}), { ok, invalidate: inv, onDone: () => { setConfirm(""); q.refetch(); } });
  const confirmAct = act("confirm", (r) => r.state === "to_approve" ? "Enviada a aprobación" : "Confirmado");
  const override = act("confirm", "Pedido confirmado con exceso de crédito autorizado", { override_credit: true });
  const sendAct = act("send", "Cotización marcada como enviada");
  const invoiceAct = act(kind === "sale" ? "invoice" : "bill", (r) => `Factura ${r.invoice_number} generada y contabilizada`);
  const cancelAct = act("cancel", "Documento anulado");
  const del = useAction(() => api.del(`${c.api}/${id}`), { ok: "Eliminado", invalidate: inv, onDone: () => nav(kind === "sale" ? "/ventas/cotizaciones" : "/compras/ordenes") });
  if (!isNew && q.isLoading) return <Spinner />;
  const cur = h.currency_code;
  const active = d && ["confirmed", "approved"].includes(d.state);
  const pendingMove = d?.lines?.some((l: any) => l.product_kind === "product" && Number(l.quantity) > Number(l[c.qtyDone]));
  const pendingInv = d?.lines?.some((l: any) => Number(l[c.qtyInv]) < (l.product_kind === "product" ? Number(l[c.qtyDone]) : Number(l.quantity)));
  const title = kind === "sale" ? (d && !["draft", "sent"].includes(d.state) ? "Pedido de venta" : "Cotización") : (d && d.state !== "draft" ? "Orden de compra" : "Solicitud de cotización");
  return (
    <div>
      <PageHeader title={isNew ? `Nueva ${title.toLowerCase()}` : `${title} ${d?.number}`} icon={kind === "sale" ? <HandCoins size={20} /> : <ShoppingCart size={20} />}
        actions={<>
          {d && <OpsBadge state={d.state} />}
          {editable && can(c.write) && <button className="btn-secondary" disabled={save.isPending} onClick={() => save.mutate(false)}><Save size={15} /> Guardar</button>}
          {editable && can(c.confirm) && <button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(true)}><CheckCircle2 size={15} /> {kind === "sale" ? "Confirmar pedido" : "Confirmar orden"}</button>}
          {kind === "sale" && d?.state === "draft" && can(c.write) && <button className="btn-secondary" onClick={() => sendAct.mutate(undefined)}><Send size={15} /> Marcar enviada</button>}
          {d && editable && <Link className="btn-secondary" to={`${c.path}/${d.id}/imprimir`}><Printer size={15} /> Imprimir</Link>}
          {active && pendingMove && can(kind === "sale" ? "sales.confirm" : "purchases.write") && <button className="btn-accent" onClick={() => setMoveOpen(true)}>{kind === "sale" ? <><Truck size={15} /> Despachar</> : <><PackageCheck size={15} /> Recibir</>}</button>}
          {active && pendingInv && can("invoices.post") && <button className="btn-primary" disabled={invoiceAct.isPending} onClick={() => invoiceAct.mutate(undefined)}><FileText size={15} /> {kind === "sale" ? "Facturar" : "Registrar factura"}</button>}
          {d && !["cancelled", "done"].includes(d.state) && can(c.write) && <button className="btn-secondary" onClick={() => setConfirm("cancel")}><Ban size={15} /> Anular</button>}
          {d && ["draft", "sent", "cancelled", "rejected"].includes(d.state) && can(c.write) && <button className="btn-ghost text-rose-600" onClick={() => setConfirm("delete")}><Trash2 size={15} /></button>}
        </>} />
      {d?.credit?.exceeded && <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-900/20 dark:text-amber-200">
        El cliente excede su límite de crédito ({money(d.credit.limit)}): saldo {money(d.credit.receivable)} + pedidos abiertos {money(d.credit.open_orders)} + este pedido {money(d.credit.this_order)}.
        {can("sales.credit_override") && <button className="btn-secondary btn-sm ml-3" onClick={() => override.mutate(undefined)}>Autorizar y confirmar</button>}</div>}
      {d?.state === "to_approve" && <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-900/20 dark:text-amber-200">
        Esta orden supera el límite de aprobación (C$ {num(d.amount_nio)} sin IVA). <Link className="underline" to="/compras/aprobaciones">Ir a aprobaciones</Link></div>}
      {d?.approval_note && <p className="mb-3 text-sm text-slate-500">Aprobación: {d.approval_note}{d.approved_by_name ? ` · ${d.approved_by_name}` : ""}</p>}
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={c.partner} className="lg:col-span-2"><SearchSelect items={partners.data || []} value={h.partner_id} disabled={!editable} label={(p) => `${p.name}${p.ruc ? ` · ${p.ruc}` : ""}`} onChange={(v) => setH({ ...h, partner_id: v })} /></Field>
        <Field label="Fecha"><input type="date" className="input" disabled={!editable} value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        <Field label="Moneda"><select className="input" disabled={!editable} value={cur} onChange={(e) => setH({ ...h, currency_code: e.target.value })}><option>NIO</option><option>USD</option></select></Field>
        <Field label="Bodega"><select className="input" disabled={!editable} value={h.warehouse_id || ""} onChange={(e) => setH({ ...h, warehouse_id: Number(e.target.value) || null })}><option value="">Bodega principal</option>{whs.data?.filter((w) => w.active).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
        {kind === "sale" ? <>
          <Field label="Válida hasta"><input type="date" className="input" disabled={!editable} value={h.validity_date} onChange={(e) => setH({ ...h, validity_date: e.target.value })} /></Field>
          <Field label="Lista de precios"><select className="input" disabled={!editable} value={h.pricelist_id || ""} onChange={(e) => { const v = Number(e.target.value) || null; const p = (pricelists.data || []).find((x) => x.id === v); setH({ ...h, pricelist_id: v }); setLines(lines.map((l) => ({ ...l, discount_pct: String(p ? p.discount_pct : 0) }))); }}>
            <option value="">Precio de lista</option>{pricelists.data?.filter((p) => p.active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          <Field label="Comisión del vendedor %"><input className="input text-right" disabled={!editable} value={h.commission_pct} onChange={(e) => setH({ ...h, commission_pct: e.target.value })} /></Field>
        </> : <>
          <Field label="Entrega esperada"><input type="date" className="input" disabled={!editable} value={h.expected_date} onChange={(e) => setH({ ...h, expected_date: e.target.value })} /></Field>
          <Field label="Referencia de concurso" hint="Misma referencia = cotizaciones comparables"><input className="input" disabled={!editable} value={h.tender_ref} onChange={(e) => setH({ ...h, tender_ref: e.target.value })} /></Field>
          <Field label="Cotización / factura del proveedor"><input className="input" disabled={!editable} value={h.supplier_reference} onChange={(e) => setH({ ...h, supplier_reference: e.target.value })} /></Field>
        </>}
      </div>
      <div className="card overflow-x-auto">
        <table className="min-w-full">
          <thead><tr><th className="th">Producto</th><th className="th">Descripción</th><th className="th text-right">Cant.</th><th className="th text-right">Precio</th><th className="th text-right">Desc.%</th><th className="th">Impuesto</th><th className="th text-right">Subtotal</th>
            {d && !editable && <><th className="th text-right">{kind === "sale" ? "Despachado" : "Recibido"}</th><th className="th text-right">Facturado</th></>}{editable && <th className="th" />}</tr></thead>
          <tbody>{lines.map((l, i) => (
            <tr key={i}>
              <td className="td min-w-[240px]"><SearchSelect items={(products.data || []).filter((p) => p.active)} value={l.product_id} disabled={!editable} label={prodLabel} onChange={(v) => pickProduct(i, v)} />
                {kind === "sale" && l.product_id && prodMap[l.product_id]?.kind === "product" && <span className="text-[11px] text-slate-500">Disponible: {num(prodMap[l.product_id].qty_on_hand)}</span>}</td>
              <td className="td min-w-[180px]"><input className="input" disabled={!editable} value={l.description} onChange={(e) => setL(i, { description: e.target.value })} /></td>
              <td className="td w-20"><input className="input text-right" disabled={!editable} value={l.quantity} onChange={(e) => setL(i, { quantity: e.target.value })} /></td>
              <td className="td w-28"><input className="input text-right" disabled={!editable} value={l.unit_price} onChange={(e) => setL(i, { unit_price: e.target.value })} /></td>
              <td className="td w-20"><input className="input text-right" disabled={!editable} value={l.discount_pct} onChange={(e) => setL(i, { discount_pct: e.target.value })} /></td>
              <td className="td w-40"><select className="input" disabled={!editable} value={l.tax_codes[0] || ""} onChange={(e) => setL(i, { tax_codes: e.target.value ? [e.target.value] : [] })}>
                <option value="">Sin impuesto</option>{(taxes.data || []).filter((t: any) => !t.is_withholding && (t.scope === (kind === "sale" ? "sale" : "purchase") || t.scope === "both")).map((t: any) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></td>
              <td className="td num">{num(calc[i]?.sub)}</td>
              {d && !editable && <><td className="td num">{l.product_kind === "product" ? num(l[c.qtyDone]) : "—"}</td><td className="td num">{num(l[c.qtyInv])}</td></>}
              {editable && <td className="td"><button className="btn-ghost btn-sm text-rose-600" onClick={() => setLines(lines.filter((_, j) => j !== i))}><Trash2 size={13} /></button></td>}
            </tr>))}</tbody>
        </table>
        {editable && <div className="border-t border-slate-100 p-2 dark:border-slate-800"><button className="btn-ghost btn-sm" onClick={() => setLines([...lines, { product_id: null, description: "", quantity: "1", unit_price: "", discount_pct: kind === "sale" && pl ? String(pl.discount_pct) : "0", tax_codes: [] }])}><Plus size={13} /> Agregar producto</button></div>}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Field label="Notas"><textarea className="input" rows={2} disabled={!editable} value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
          {d?.pickings?.length > 0 && <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">{kind === "sale" ? "Despachos" : "Recepciones"}</h4>
            <table className="min-w-full text-sm"><tbody>{d.pickings.map((p: any) => <tr key={p.id}><td className="py-1 font-mono text-xs">{p.number}</td><td>{fdate(p.date)}</td><td className="num">{money(p.value)}</td>
              <td>{p.state === "cancelled" ? <OpsBadge state="cancelled" /> : kind === "sale" ? <OpsBadge state={p.shipping_state} /> : <OpsBadge state="done" label="Recibido" />}</td>
              <td>{p.entry_id && <Link className="text-xs text-brand-600 hover:underline" to={`/asientos/${p.entry_id}`}>Asiento</Link>}</td></tr>)}</tbody></table></div>}
          {d?.invoices?.length > 0 && <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Facturas</h4>
            <table className="min-w-full text-sm"><tbody>{d.invoices.map((i: any) => <tr key={i.id}><td className="py-1"><Link className="font-mono text-xs text-brand-600 hover:underline" to={`/facturas/${i.id}`}>{i.number || "Borrador"}</Link></td>
              <td>{fdate(i.date)}</td><td className="num">{money(i.amount_total, cur)}</td><td><OpsBadge state={i.payment_state === "paid" ? "paid" : i.state === "cancelled" ? "cancelled" : "partial"} label={i.payment_state === "paid" ? "Pagada" : i.state === "cancelled" ? "Anulada" : `Saldo ${num(i.amount_residual)}`} /></td></tr>)}</tbody></table></div>}
        </div>
        <div className="card h-fit p-4 text-sm">
          <div className="flex justify-between py-1"><span>Subtotal</span><span className="tabular-nums">{money(untaxed, cur)}</span></div>
          <div className="flex justify-between py-1"><span>IVA</span><span className="tabular-nums">{money(tax, cur)}</span></div>
          <div className="flex justify-between border-t border-slate-200 py-2 text-base font-semibold dark:border-slate-700"><span>Total</span><span className="tabular-nums">{money(untaxed + tax, cur)}</span></div>
          {d?.salesperson_name && <p className="mt-1 text-xs text-slate-500">Vendedor: {d.salesperson_name} · comisión {num(d.commission_pct)}%</p>}
          {d?.buyer_name && <p className="mt-1 text-xs text-slate-500">Comprador: {d.buyer_name}</p>}
        </div>
      </div>
      {moveOpen && d && <MoveModal kind={kind} order={d} onClose={() => { setMoveOpen(false); q.refetch(); }} />}
      <Confirm open={confirm === "cancel"} danger title="Anular documento" text="Solo es posible si no tiene despachos/recepciones ni facturas vigentes." onClose={() => setConfirm("")} onConfirm={() => cancelAct.mutate(undefined)} />
      <Confirm open={confirm === "delete"} danger title="Eliminar" text="Se eliminará este documento." onClose={() => setConfirm("")} onConfirm={() => del.mutate(undefined)} />
    </div>
  );
}

function MoveModal({ kind, order, onClose }: { kind: Kind; order: any; onClose: () => void }) {
  const c = CFG[kind];
  const lines = order.lines.filter((l: any) => l.product_kind === "product" && Number(l.quantity) > Number(l[c.qtyDone]));
  const [date, setDate] = useState(today());
  const [qty, setQty] = useState<Record<number, string>>(Object.fromEntries(lines.map((l: any) => [l.id, String(Number(l.quantity) - Number(l[c.qtyDone]))])));
  const [lots, setLots] = useState<Record<number, any>>({});
  const run = useAction(() => api.post(`${c.api}/${order.id}/${kind === "sale" ? "deliver" : "receive"}`, {
    date, quantities: Object.fromEntries(Object.entries(qty).map(([k, v]) => [k, Number(v || 0)])),
    lots: kind === "purchase" ? lots : undefined }), { ok: (r) => `${r.picking?.number || "Movimiento"} registrado con su asiento contable`, invalidate: [c.api, "products", "pickings"], onDone: onClose });
  return (
    <Modal open onClose={onClose} title={kind === "sale" ? `Despachar ${order.number}` : `Recibir ${order.number}`} size="lg"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={run.isPending} onClick={() => run.mutate(undefined)}>Registrar</button></>}>
      <Field label="Fecha"><input type="date" className="input w-44" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
      <table className="mt-3 min-w-full text-sm"><thead><tr><th className="th">Producto</th><th className="th text-right">Pendiente</th><th className="th text-right">Cantidad</th>{kind === "purchase" && <><th className="th">Lote</th><th className="th">Vence</th></>}</tr></thead>
        <tbody>{lines.map((l: any) => <tr key={l.id}><td className="td">{l.product_code} · {l.description}</td><td className="td num">{num(Number(l.quantity) - Number(l[c.qtyDone]))}</td>
          <td className="td w-28"><input className="input text-right" value={qty[l.id]} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} /></td>
          {kind === "purchase" && <><td className="td">{l.tracking === "lot" && <input className="input" placeholder="Lote" value={lots[l.id]?.lot_name || ""} onChange={(e) => setLots({ ...lots, [l.id]: { ...lots[l.id], lot_name: e.target.value } })} />}</td>
            <td className="td">{l.use_expiry && <input type="date" className="input" value={lots[l.id]?.expiry_date || ""} onChange={(e) => setLots({ ...lots, [l.id]: { ...lots[l.id], expiry_date: e.target.value } })} />}</td></>}</tr>)}</tbody></table>
      <p className="mt-3 text-xs text-slate-500">{kind === "sale" ? "Sale del inventario al costo promedio y se contabiliza Costo de ventas / Inventario. Los productos con lote salen por FEFO." : "Entra al inventario al precio de la orden y se contabiliza Inventario / Mercadería recibida pendiente de facturar."}</p>
    </Modal>
  );
}

export function OrderPrint({ kind }: { kind: Kind }) {
  const c = CFG[kind];
  const { id } = useParams();
  const q = useQuery({ queryKey: [c.api, id], queryFn: () => api.get<any>(`${c.api}/${id}`) });
  const company = useQuery({ queryKey: ["company"], queryFn: () => api.get<any>("/company") });
  useEffect(() => { if (q.data && company.data) setTimeout(() => window.print(), 400); }, [q.data, company.data]);
  const d = q.data;
  if (!d || !company.data) return <Spinner />;
  const title = kind === "sale" ? (["draft", "sent"].includes(d.state) ? "COTIZACIÓN" : "PEDIDO DE VENTA") : (d.state === "draft" ? "SOLICITUD DE COTIZACIÓN" : "ORDEN DE COMPRA");
  return (
    <div className="mx-auto max-w-3xl bg-white p-8 text-sm text-slate-900">
      <div className="flex justify-between border-b pb-3"><div><h1 className="text-lg font-bold">{company.data.legal_name || company.data.name}</h1><p>RUC {company.data.ruc} · {company.data.address}</p></div>
        <div className="text-right"><p className="text-lg font-bold">{title}</p><p className="font-mono">{d.number}</p><p>{fdate(d.date)}</p></div></div>
      <p className="my-3"><b>{c.partner}:</b> {d.partner_name} {d.partner_ruc && `· RUC ${d.partner_ruc}`}</p>
      <table className="min-w-full"><thead><tr className="border-b"><th className="py-1 text-left">Descripción</th><th className="text-right">Cant.</th><th className="text-right">Precio</th><th className="text-right">Desc.</th><th className="text-right">Subtotal</th></tr></thead>
        <tbody>{d.lines.map((l: any) => <tr key={l.id} className="border-b border-slate-100"><td className="py-1">{l.description}</td><td className="text-right">{num(l.quantity)} {l.uom}</td><td className="text-right">{num(l.unit_price)}</td><td className="text-right">{Number(l.discount_pct) ? `${num(l.discount_pct)}%` : ""}</td><td className="text-right">{num(l.subtotal)}</td></tr>)}</tbody></table>
      <div className="ml-auto mt-3 w-64"><div className="flex justify-between"><span>Subtotal</span><span>{money(d.amount_untaxed, d.currency_code)}</span></div><div className="flex justify-between"><span>IVA</span><span>{money(d.amount_tax, d.currency_code)}</span></div>
        <div className="flex justify-between border-t font-bold"><span>Total</span><span>{money(d.amount_total, d.currency_code)}</span></div></div>
      {d.validity_date && <p className="mt-4">Oferta válida hasta {fdate(d.validity_date)}.</p>}
      {d.notes && <p className="mt-2 whitespace-pre-line">{d.notes}</p>}
    </div>
  );
}

export function SalesReports() {
  const { can } = useAuth();
  const [tab, setTab] = useState("analysis");
  const [r, setR] = useState({ date_from: `${new Date().getFullYear()}-01-01`, date_to: today() });
  const an = useQuery({ queryKey: ["sales-analysis", r], queryFn: () => api.get<any>("/sales/analysis", r), enabled: tab === "analysis" });
  const com = useQuery({ queryKey: ["commissions", r], queryFn: () => api.get<any[]>("/sales/commissions", r), enabled: tab === "commissions" });
  const pls = useQuery({ queryKey: ["pricelists"], queryFn: () => api.get<any[]>("/pricelists"), enabled: tab === "pricelists" });
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((p: any) => (p.id ? api.put(`/pricelists/${p.id}`, p) : api.post("/pricelists", p)), { ok: "Lista guardada", invalidate: ["pricelists"], onDone: () => setEdit(null) });
  return (
    <div>
      <PageHeader title="Análisis de ventas" subtitle="Ventas facturadas, margen estimado, comisiones y listas de precios" icon={<HandCoins size={20} />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "analysis", label: "Ventas y margen" }, { key: "commissions", label: "Comisiones" }, { key: "pricelists", label: "Listas de precios" }]} />
      {tab !== "pricelists" && <div className="mb-3 flex gap-2"><input type="date" className="input w-44" value={r.date_from} onChange={(e) => setR({ ...r, date_from: e.target.value })} /><input type="date" className="input w-44" value={r.date_to} onChange={(e) => setR({ ...r, date_to: e.target.value })} /></div>}
      {tab === "analysis" && (an.isLoading ? <Spinner /> : an.data && <>
        <div className="mb-4 grid gap-3 sm:grid-cols-3"><Kpi label="Ventas netas C$" value={money(an.data.total)} /><Kpi label="Ventas de productos / costo" value={`${money(an.data.product_total)} / ${money(an.data.cost_estimate)}`} tone="amber" /><Kpi label={`Margen bruto productos${an.data.margin_pct != null ? ` (${an.data.margin_pct}%)` : ""}`} value={money(an.data.margin)} tone="emerald" /></div>
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2"><DataTable rows={an.data.by_product} columns={[{ key: "code", label: "Código" }, { key: "name", label: "Producto" }, { key: "quantity", label: "Cantidad", align: "right", render: (x) => num(x.quantity) },
            { key: "amount", label: "Ventas C$", align: "right", render: (x) => num(x.amount) }, { key: "margin", label: "Margen", align: "right", render: (x) => x.margin == null ? "—" : num(x.margin) }, { key: "margin_pct", label: "%", align: "right", render: (x) => x.margin_pct ?? "" }]} /></div>
          <div className="card p-4"><h4 className="mb-2 text-sm font-semibold">Mejores clientes</h4><table className="min-w-full text-sm"><tbody>{an.data.by_customer.map((x: any) => <tr key={x.partner_id}><td className="py-1">{x.name}</td><td className="num">{num(x.amount)}</td></tr>)}</tbody></table></div>
        </div>
        <p className="mt-2 text-xs text-slate-500">{an.data.note}</p>
      </>)}
      {tab === "commissions" && (com.isLoading ? <Spinner /> : <DataTable rows={com.data || []} columns={[{ key: "salesperson", label: "Vendedor" }, { key: "orders", label: "Pedidos", align: "right" },
        { key: "base", label: "Facturado sin IVA", align: "right", render: (x) => num(x.base) }, { key: "collected_base", label: "De ello cobrado", align: "right", render: (x) => num(x.collected_base) },
        { key: "commission", label: "Comisión C$", align: "right", render: (x) => <b>{num(x.commission)}</b> }]} />)}
      {tab === "pricelists" && <>
        {can("sales.confirm") && <button className="btn-primary mb-3" onClick={() => setEdit({ name: "", discount_pct: "0", active: true })}><Plus size={15} /> Nueva lista</button>}
        <DataTable rows={pls.data || []} onRowClick={(p) => can("sales.confirm") && setEdit(p)} columns={[{ key: "name", label: "Lista" }, { key: "discount_pct", label: "Descuento %", align: "right", render: (p) => num(p.discount_pct) }, { key: "active", label: "Estado", render: (p) => <OpsBadge state={p.active ? "open" : "closed"} label={p.active ? "Activa" : "Inactiva"} /> }]} />
        <Modal open={!!edit} onClose={() => setEdit(null)} title="Lista de precios" size="sm" footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate({ ...edit, discount_pct: Number(edit.discount_pct) })}>Guardar</button></>}>
          {edit && <div className="space-y-3"><Field label="Nombre"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Descuento sobre precio de lista %"><input className="input" value={edit.discount_pct} onChange={(e) => setEdit({ ...edit, discount_pct: e.target.value })} /></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activa</label></div>}
        </Modal>
      </>}
    </div>
  );
}

export function Reorder() {
  const q = useQuery({ queryKey: ["reorder"], queryFn: () => api.get<any[]>("/purchases/reorder") });
  const nav = useNavigate();
  const { can } = useAuth();
  const create = useAction((rows: any[]) => api.post("/purchase-orders", { partner_id: rows[0].supplier_id, date: today(), lines: rows.map((r) => ({ product_id: r.product_id, quantity: r.suggested || 1 })) }),
    { ok: (r) => `Solicitud ${r.number} creada`, invalidate: ["/purchase-orders", "reorder"], onDone: (r) => nav(`/compras/orden/${r.id}`) });
  const rows = q.data || [];
  const bySup: Record<string, any[]> = {};
  rows.forEach((r) => { (bySup[r.supplier_id || 0] ||= []).push(r); });
  return (
    <div>
      <PageHeader title="Sugerencia de compra" subtitle="Productos bajo su existencia mínima, descontando lo ya pedido" icon={<ShoppingCart size={20} />} />
      {q.isLoading ? <Spinner /> : !rows.length ? <div className="card p-8 text-center text-slate-500">Ningún producto está bajo su mínimo.</div> :
        Object.entries(bySup).map(([sid, list]) => <div key={sid} className="card mb-4 p-4">
          <div className="mb-2 flex items-center justify-between"><h3 className="font-semibold">{list[0].supplier || "Sin proveedor habitual"}</h3>
            {Number(sid) > 0 && can("purchases.write") && <button className="btn-primary btn-sm" onClick={() => create.mutate(list)}><Plus size={13} /> Crear solicitud</button>}</div>
          <table className="min-w-full text-sm"><thead><tr><th className="th">Producto</th><th className="th text-right">Existencia</th><th className="th text-right">Mínimo</th><th className="th text-right">Por llegar</th><th className="th text-right">Sugerido</th></tr></thead>
            <tbody>{list.map((r) => <tr key={r.product_id}><td className="td">{r.code} · {r.name}</td><td className="td num text-rose-600">{num(r.qty_on_hand)}</td><td className="td num">{num(r.min_stock)}</td><td className="td num">{num(r.incoming)}</td><td className="td num font-semibold">{num(r.suggested)}</td></tr>)}</tbody></table>
        </div>)}
    </div>
  );
}
