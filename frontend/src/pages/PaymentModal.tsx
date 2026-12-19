import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { fdate, money, today } from "../lib/format";
import { useAction, useBanks, usePartners } from "../lib/hooks";
import { Field, Modal, SearchSelect } from "../components/ui";

/** Registro de cobro/pago con aplicación a varias facturas, retenciones y anticipos. */
export default function PaymentModal({ open, onClose, type, partnerId, invoice }: { open: boolean; onClose: () => void; type: "inbound" | "outbound"; partnerId?: number; invoice?: any }) {
  const partners = usePartners(invoice ? undefined : type === "inbound" ? "customer" : "supplier");
  const banks = useBanks();
  const [h, setH] = useState<any>({ partner_id: partnerId || null, bank_account_id: null, date: today(), method: "transfer", reference: "", apply_withholdings: true, advance_amount: "" });
  const [alloc, setAlloc] = useState<Record<number, string>>({});
  const open_invoices = useQuery({
    queryKey: ["open-invoices", h.partner_id, type],
    queryFn: () => api.get<any>("/invoices", { kind: "all", partner_id: h.partner_id, state: "posted", limit: 500 }),
    enabled: !!h.partner_id,
  });
  const items = (open_invoices.data?.items || []).filter((i: any) => Number(i.amount_residual) > 0 && (type === "inbound" ? ["out_invoice", "out_debit", "in_refund"] : ["in_invoice", "in_debit", "out_refund"]).includes(i.move_type));
  useEffect(() => { if (invoice) setAlloc({ [invoice.id]: String(invoice.amount_residual) }); }, [invoice]);
  const bank = banks.data?.find((b: any) => b.id === h.bank_account_id);
  const save = useAction(() => api.post("/payments", {
    payment_type: type, ...h, advance_amount: Number(h.advance_amount || 0),
    allocations: Object.entries(alloc).filter(([, v]) => Number(v) > 0).map(([k, v]) => ({ invoice_id: Number(k), amount: Number(v) })),
  }), { ok: (r) => `${type === "inbound" ? "Cobro" : "Pago"} ${r.number} registrado por ${money(r.amount, r.currency_code)}${Number(r.withholding_amount) ? ` (retenciones C$ ${r.withholding_amount})` : ""}`,
    invalidate: ["invoices", "payments", "dashboard", "banks", "invoice", "partners"], onDone: onClose });
  const total = Object.values(alloc).reduce((s, v) => s + Number(v || 0), 0);
  return (
    <Modal open={open} onClose={onClose} title={type === "inbound" ? "Registrar cobro" : "Registrar pago"} size="lg"
           footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={save.isPending || !h.partner_id || !h.bank_account_id} onClick={() => save.mutate(undefined)}>Registrar</button></>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={type === "inbound" ? "Cliente" : "Proveedor"} className="sm:col-span-2">
          <SearchSelect items={partners.data || []} value={h.partner_id} label={(p) => p.name} disabled={!!invoice} onChange={(v) => { setH({ ...h, partner_id: v }); setAlloc({}); }} />
        </Field>
        <Field label="Fecha"><input type="date" className="input" value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        <Field label="Caja / banco"><select className="input" value={h.bank_account_id || ""} onChange={(e) => setH({ ...h, bank_account_id: Number(e.target.value) })}>
          <option value="">Seleccione…</option>{banks.data?.filter((b: any) => b.active).map((b: any) => <option key={b.id} value={b.id}>{b.name} ({b.currency_code})</option>)}</select></Field>
        <Field label="Forma de pago"><select className="input" value={h.method} onChange={(e) => setH({ ...h, method: e.target.value })}><option value="transfer">Transferencia</option><option value="cash">Efectivo</option><option value="check">Cheque</option><option value="card">Tarjeta</option></select></Field>
        <Field label="Referencia / N.º cheque"><input className="input" value={h.reference} onChange={(e) => setH({ ...h, reference: e.target.value })} /></Field>
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={h.apply_withholdings} onChange={(e) => setH({ ...h, apply_withholdings: e.target.checked })} /> Aplicar las retenciones configuradas en cada factura (IR / alcaldía)</label>
      <h4 className="mb-2 mt-4 text-sm font-semibold">Documentos pendientes</h4>
      <p className="mb-2 text-xs text-slate-500">{type === "inbound" ? "Facturas y notas de débito a clientes, y notas de crédito de proveedores por reembolsar." : "Facturas y notas de débito de proveedores, y notas de crédito a clientes por reembolsar."}</p>
      <div className="max-h-72 overflow-y-auto rounded-lg border border-slate-200 dark:border-slate-800">
        <table className="min-w-full text-sm">
          <thead><tr><th className="th">Documento</th><th className="th">Fecha</th><th className="th">Vence</th><th className="th text-right">Saldo</th><th className="th text-right">Aplicar</th></tr></thead>
          <tbody>
            {items.map((i: any) => (
              <tr key={i.id}>
                <td className="td"><span className="font-mono text-xs">{i.number}</span><span className="block text-[11px] text-slate-500">{i.type_label}</span></td><td className="td">{fdate(i.date)}</td><td className={`td ${i.days_overdue ? "text-rose-600" : ""}`}>{fdate(i.due_date)}</td>
                <td className="td num">{money(i.amount_residual, i.currency_code)}</td>
                <td className="td w-40"><div className="flex gap-1"><input className="input text-right" value={alloc[i.id] || ""} onChange={(e) => setAlloc({ ...alloc, [i.id]: e.target.value })} />
                  <button className="btn-ghost btn-sm" onClick={() => setAlloc({ ...alloc, [i.id]: String(i.amount_residual) })}>Todo</button></div></td>
              </tr>
            ))}
            {!items.length && <tr><td className="td text-slate-400" colSpan={5}>{h.partner_id ? "Sin facturas pendientes" : "Seleccione un tercero"}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label={`Anticipo sin factura (${bank?.currency_code || "moneda de la cuenta"})`} hint="Se registra en Anticipos de clientes / a proveedores">
          <input className="input" value={h.advance_amount} onChange={(e) => setH({ ...h, advance_amount: e.target.value })} />
        </Field>
        <div className="rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800/50">
          <p>Total aplicado a facturas: <b className="tabular-nums">{money(total)}</b></p>
          <p className="text-xs text-slate-500">El monto neto que entra/sale de caja se calcula descontando retenciones; si la moneda difiere o cambió el tipo de cambio, el sistema registra el diferencial cambiario.</p>
        </div>
      </div>
    </Modal>
  );
}
