import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Ban, Info, Plus, Printer, Undo2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import Attachments from "../components/Attachments";
import { Confirm, DataTable, Field, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { useAction, useBanks, useCompany } from "../lib/hooks";
import { clearUnsaved, useUnsaved } from "../lib/unsaved";

const RSTATE: Record<string, string> = { done: "posted", cancelled: "cancelled" };

/** Devoluciones de ventas (reingreso a bodega + nota de crédito + reembolso opcional) y de compras (salida + nota de crédito del proveedor). */
export function ReturnsList({ kind }: { kind: "sale" | "purchase" }) {
  const nav = useNavigate();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [f, setF] = useState({ q: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["returns", kind, f], queryFn: () => api.get<any[]>("/returns", { kind, ...f }) });
  const fromInvoice = Number(sp.get("factura") || 0);
  const [open, setOpen] = useState(!!fromInvoice);
  const sale = kind === "sale";
  return (
    <div>
      <PageHeader title={sale ? "Devoluciones de ventas" : "Devoluciones de compras"}
        subtitle={sale ? "Mercadería que regresa del cliente: reingreso a bodega, nota de crédito y reembolso" : "Mercadería devuelta al proveedor: salida de bodega y nota de crédito del proveedor"}
        actions={can("returns.write") && <button className="btn-primary" onClick={() => setOpen(true)}><Plus size={15} /> Nueva devolución</button>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3">
        <input className="input" placeholder="Número o tercero" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data || []} searchable={false} onRowClick={(r) => nav(`/devoluciones/${r.id}`)}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
            { key: "partner_name", label: sale ? "Cliente" : "Proveedor" },
            { key: "invoice_number", label: "Factura", render: (r) => <span className="font-mono text-xs">{r.invoice_number}</span> },
            { key: "reason_label", label: "Motivo" },
            { key: "credit_note_number", label: "Nota de crédito", render: (r) => <span className="font-mono text-xs">{r.credit_note_number || "—"}</span> },
            { key: "credit_note_total", label: "Total", align: "right", render: (r) => money(r.credit_note_total, r.currency_code) },
            { key: "state", label: "Estado", render: (r) => <StateBadge state={RSTATE[r.state] || r.state} /> },
          ]} />
      )}
      {open && <NewReturn kind={kind} invoiceId={fromInvoice || null} onClose={() => { setOpen(false); if (fromInvoice) setSp({}); }} />}
    </div>
  );
}

function NewReturn({ kind, invoiceId, onClose }: { kind: "sale" | "purchase"; invoiceId: number | null; onClose: () => void }) {
  const nav = useNavigate();
  const { can } = useAuth();
  const sale = kind === "sale";
  const [inv, setInv] = useState<number | null>(invoiceId);
  const [h, setH] = useState({ date: today(), reason: "return", notes: "", warehouse_id: "" as any, refund: false, bank_account_id: "" as any, method: "cash", reference: "" });
  const [qty, setQty] = useState<Record<number, string>>({});
  const [cond, setCond] = useState<Record<number, string>>({});
  const reasons = useQuery({ queryKey: ["return-reasons"], queryFn: () => api.get<any>("/returns/reasons"), staleTime: 300_000 });
  const invoices = useQuery({ queryKey: ["returnable-invoices", kind], queryFn: () => api.get<any>("/invoices", { kind, state: "posted", move_types: sale ? "out_invoice" : "in_invoice", limit: 2000 }) });
  const det = useQuery({ queryKey: ["returnable", inv], queryFn: () => api.get<any>(`/invoices/${inv}/returnable`), enabled: !!inv });
  const whs = useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<any[]>("/warehouses"), retry: false, enabled: can("products.read") });
  const banks = useBanks();
  useEffect(() => { setQty({}); setCond({}); }, [inv]);
  const lines = det.data?.lines || [];
  const items = lines.filter((l: any) => Number(qty[l.invoice_line_id] || 0) > 0);
  const est = items.reduce((s: number, l: any) => s + Number(qty[l.invoice_line_id]) * Number(l.unit_price) * (1 - Number(l.discount_pct) / 100), 0);
  const dirty = !!inv && items.length > 0;
  useUnsaved(dirty);
  const save = useAction(() => api.post("/returns", {
    kind, invoice_id: inv, date: h.date, reason: h.reason, notes: h.notes || null, warehouse_id: h.warehouse_id || null,
    lines: items.map((l: any) => ({ invoice_line_id: l.invoice_line_id, quantity: Number(qty[l.invoice_line_id]), condition: cond[l.invoice_line_id] || "good" })),
    refund: sale && h.refund && h.bank_account_id ? { bank_account_id: Number(h.bank_account_id), method: h.method, reference: h.reference || null } : null,
  }), { ok: (r) => `Devolución ${r.number} registrada con la nota ${r.credit_note_number}`, invalidate: ["returns", "invoices", "stock", "products", "payments"],
    onDone: (r) => { clearUnsaved(); nav(`/devoluciones/${r.id}`); } });
  const invItems = useMemo(() => (invoices.data?.items || []).map((i: any) => ({ ...i })), [invoices.data]);
  return (
    <Modal open onClose={onClose} title={sale ? "Nueva devolución de venta" : "Nueva devolución de compra"} size="xl"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button>
        <button className="btn-primary" disabled={!items.length || save.isPending || (h.refund && !h.bank_account_id)} onClick={() => save.mutate(undefined)}><Undo2 size={15} /> Registrar devolución</button></>}>
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label={sale ? "Factura de venta" : "Factura de compra"} className="sm:col-span-2">
          <SearchSelect items={invItems} value={inv} onChange={(v) => setInv(v)} label={(i: any) => `${i.number} · ${i.partner_name} · ${fdate(i.date)} · ${money(i.amount_total, i.currency_code)}`} />
        </Field>
        <Field label="Fecha"><input type="date" className="input" value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        <Field label="Motivo"><select className="input" value={h.reason} onChange={(e) => setH({ ...h, reason: e.target.value })}>
          {Object.entries(reasons.data?.[kind] || {}).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}</select></Field>
        <Field label={sale ? "Bodega de reingreso" : "Bodega de salida"} hint="Vacío = la bodega de la factura">
          <select className="input" value={h.warehouse_id} onChange={(e) => setH({ ...h, warehouse_id: e.target.value ? Number(e.target.value) : "" })}>
            <option value="">Bodega de la factura</option>{(whs.data || []).filter((w: any) => w.active !== false).map((w: any) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
        </Field>
        <Field label="Observaciones" className="sm:col-span-3"><input className="input" value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
      </div>
      {inv && (det.isLoading ? <Spinner /> : (
        <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800">
          <table className="min-w-full text-sm">
            <thead><tr><th className="th">Producto</th><th className="th text-right">Facturado</th><th className="th text-right">Ya devuelto</th><th className="th text-right">Disponible</th><th className="th text-right">Precio</th><th className="th text-right">A devolver</th>{sale && <th className="th">Estado</th>}</tr></thead>
            <tbody>
              {lines.map((l: any) => (
                <tr key={l.invoice_line_id}>
                  <td className="td"><span className="font-mono text-xs">{l.code}</span> {l.name}{l.kind === "service" && <span className="block text-[11px] text-slate-500">Servicio: solo ajusta el importe</span>}</td>
                  <td className="td num">{num(l.invoiced)}</td><td className="td num">{num(l.returned)}</td><td className="td num font-medium">{num(l.returnable)}</td>
                  <td className="td num">{num(l.unit_price)}</td>
                  <td className="td w-28"><input className={`input text-right ${Number(qty[l.invoice_line_id] || 0) > Number(l.returnable) ? "border-rose-400" : ""}`} disabled={Number(l.returnable) <= 0}
                    value={qty[l.invoice_line_id] || ""} onChange={(e) => setQty({ ...qty, [l.invoice_line_id]: e.target.value })} /></td>
                  {sale && <td className="td w-40">{l.kind === "product" && <select className="input" value={cond[l.invoice_line_id] || "good"} onChange={(e) => setCond({ ...cond, [l.invoice_line_id]: e.target.value })}>
                    <option value="good">Buen estado (a bodega)</option><option value="damaged">Dañado (a averías)</option></select>}</td>}
                </tr>
              ))}
              {!lines.length && <tr><td className="td text-slate-400" colSpan={7}>La factura no tiene productos del catálogo. Para ajustar importes use una nota de crédito.</td></tr>}
            </tbody>
          </table>
        </div>
      ))}
      {sale && items.length > 0 && (
        <div className="mt-4 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={h.refund} disabled={!can("payments.write")} onChange={(e) => setH({ ...h, refund: e.target.checked })} />
            Reembolsar ahora el saldo a favor al cliente (si la factura ya fue cobrada)</label>
          {h.refund && <div className="mt-2 grid gap-3 sm:grid-cols-3">
            <Field label="Caja / banco"><select className="input" value={h.bank_account_id} onChange={(e) => setH({ ...h, bank_account_id: e.target.value })}>
              <option value="">Seleccione…</option>{banks.data?.filter((b: any) => b.active).map((b: any) => <option key={b.id} value={b.id}>{b.name} ({b.currency_code})</option>)}</select></Field>
            <Field label="Forma"><select className="input" value={h.method} onChange={(e) => setH({ ...h, method: e.target.value })}><option value="cash">Efectivo</option><option value="transfer">Transferencia</option><option value="card">Tarjeta (reverso)</option><option value="check">Cheque</option></select></Field>
            <Field label="Referencia"><input className="input" value={h.reference} onChange={(e) => setH({ ...h, reference: e.target.value })} /></Field>
          </div>}
        </div>
      )}
      <p className="mt-3 flex items-start gap-2 text-xs text-slate-500"><Info size={14} className="mt-0.5 shrink-0" />
        {sale ? "Se registra la entrada a bodega al costo original de la venta (reverso del costo de ventas), la nota de crédito al cliente por el importe y, si se indica, el reembolso. Si la factura tiene saldo, la nota se aplica automáticamente." :
          "Se registra la salida de bodega al costo promedio y la nota de crédito del proveedor; la diferencia con el costo se lleva a ajustes de inventario."}
        {items.length > 0 && <b className="ml-auto whitespace-nowrap">Importe estimado sin IVA: {num(est)}</b>}
      </p>
    </Modal>
  );
}

export function ReturnView() {
  const { id } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["return", id], queryFn: () => api.get<any>(`/returns/${id}`) });
  const [confirm, setConfirm] = useState(false);
  const [print, setPrint] = useState(false);
  const company = useCompany();
  const cancel = useAction(() => api.post(`/returns/${id}/cancel`), { ok: "Devolución anulada", invalidate: ["returns", "invoices", "stock"], onDone: () => { setConfirm(false); q.refetch(); } });
  if (q.isLoading) return <Spinner />;
  const r = q.data;
  if (!r) return <p>No encontrada.</p>;
  const sale = r.kind === "sale";
  const doc = (
    <div className="text-sm">
      <div className="grid gap-3 sm:grid-cols-4">
        <p><span className="block text-xs text-slate-500">{sale ? "Cliente" : "Proveedor"}</span>{r.partner_name}<span className="block text-xs">RUC {r.partner_ruc || "—"}</span></p>
        <p><span className="block text-xs text-slate-500">Factura original</span><Link className="text-brand-600 hover:underline print:text-black" to={`/facturas/${r.invoice_id}`}>{r.invoice_number}</Link></p>
        <p><span className="block text-xs text-slate-500">Nota de crédito</span>{r.credit_note_id ? <Link className="text-brand-600 hover:underline print:text-black" to={`/facturas/${r.credit_note_id}`}>{r.credit_note_number}</Link> : "—"}</p>
        <p><span className="block text-xs text-slate-500">Motivo</span>{r.reason_label}</p>
        <p><span className="block text-xs text-slate-500">Fecha</span>{fdate(r.date)}</p>
        <p><span className="block text-xs text-slate-500">Bodega</span>{r.warehouse_name}</p>
        <p><span className="block text-xs text-slate-500">Movimiento de inventario</span>{r.picking_number || "—"}</p>
        <p><span className="block text-xs text-slate-500">Registrado por</span>{r.created_by_name}</p>
      </div>
      <table className="mt-4 min-w-full">
        <thead><tr><th className="th">Código</th><th className="th">Producto</th><th className="th text-right">Cantidad</th><th className="th">Estado</th><th className="th">Bodega</th><th className="th text-right">Precio</th><th className="th text-right">Costo</th></tr></thead>
        <tbody>{(r.lines || []).map((l: any, i: number) => (
          <tr key={i}><td className="td font-mono text-xs">{l.code}</td><td className="td">{l.name}</td><td className="td num">{num(l.quantity)}</td>
            <td className="td">{l.condition === "damaged" ? "Dañado" : "Buen estado"}</td><td className="td">{l.warehouse_name || "—"}</td>
            <td className="td num">{num(l.unit_price)}</td><td className="td num">{num(l.value)}</td></tr>
        ))}</tbody>
      </table>
      <p className="mt-3 text-right">Total nota de crédito: <b>{money(r.credit_note_total, r.currency_code)}</b>{r.credit_note_residual != null && Number(r.credit_note_residual) > 0 && <span className="ml-3 text-amber-700">Saldo a favor por aplicar: {money(r.credit_note_residual, r.currency_code)}</span>}</p>
      {r.notes && <p className="mt-2"><b>Observaciones:</b> {r.notes}</p>}
    </div>
  );
  return (
    <div>
      <PageHeader title={`${sale ? "Devolución de venta" : "Devolución de compra"} ${r.number}`}
        actions={<>
          <StateBadge state={RSTATE[r.state] || r.state} />
          <Link to={sale ? "/ventas/devoluciones" : "/compras/devoluciones"} className="btn-secondary"><ArrowLeft size={15} /> Devoluciones</Link>
          <button className="btn-secondary" onClick={() => setPrint(true)}><Printer size={15} /> Imprimir / PDF</button>
          {r.state === "done" && can("returns.write") && can("invoices.post") && <button className="btn-secondary" onClick={() => setConfirm(true)}><Ban size={15} /> Anular</button>}
        </>} />
      <div className="card p-4">{doc}</div>
      {r.entry_id && <Link to={`/asientos/${r.entry_id}`} className="mt-2 inline-block text-xs text-brand-600 hover:underline">Ver asiento de inventario →</Link>}
      <div className="mt-4"><Attachments model="ReturnOrder" id={r.id} /></div>
      <Confirm open={confirm} danger title="Anular devolución" text="Se revierte el movimiento de bodega, el asiento y la nota de crédito. No es posible si la nota ya fue reembolsada o aplicada." onClose={() => setConfirm(false)} onConfirm={() => cancel.mutate(undefined)} />
      {print && (
        <div className="fixed inset-0 z-50 overflow-auto bg-white p-8 print:static print:p-0">
          <div className="mb-4 flex gap-2 print:hidden"><button className="btn-secondary" onClick={() => setPrint(false)}><ArrowLeft size={15} /> Volver</button><button className="btn-primary" onClick={() => window.print()}><Printer size={15} /> Imprimir / Guardar PDF</button></div>
          <div className="mx-auto max-w-[210mm] text-slate-800">
            <div className="mb-4 flex justify-between border-b-2 border-slate-800 pb-3">
              <div><h1 className="text-lg font-bold">{company.data?.legal_name || company.data?.name}</h1><p className="text-xs">RUC {company.data?.ruc}</p></div>
              <div className="text-right"><h2 className="font-bold">{sale ? "COMPROBANTE DE DEVOLUCIÓN DE VENTA" : "COMPROBANTE DE DEVOLUCIÓN A PROVEEDOR"}</h2><p>N.º {r.number}</p></div>
            </div>
            {doc}
            <div className="mt-16 grid grid-cols-2 gap-16 text-center text-xs"><div className="border-t border-slate-500 pt-1">Entregado por</div><div className="border-t border-slate-500 pt-1">Recibido por</div></div>
          </div>
        </div>
      )}
    </div>
  );
}
