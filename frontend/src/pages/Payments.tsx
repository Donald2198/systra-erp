import { useQuery } from "@tanstack/react-query";
import { Ban, Coins, Plus, Wallet } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money } from "../lib/format";
import { useAction } from "../lib/hooks";
import { Confirm, DataTable, PageHeader, Spinner, StateBadge } from "../components/ui";
import PaymentModal from "./PaymentModal";

export default function Payments({ type }: { type: "inbound" | "outbound" }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const [cancel, setCancel] = useState<any>(null);
  const [f, setF] = useState({ date_from: "", date_to: "", q: "" });
  const q = useQuery({ queryKey: ["payments", type, f], queryFn: () => api.get<any[]>("/payments", { payment_type: type, ...f, limit: 2000 }) });
  const doCancel = useAction((id: number) => api.post(`/payments/${id}/cancel`, {}), { ok: "Pago anulado; los saldos de las facturas fueron restituidos", invalidate: ["payments", "invoices"], onDone: () => setCancel(null) });
  const inbound = type === "inbound";
  return (
    <div>
      <PageHeader title={inbound ? "Cobros a clientes" : "Pagos a proveedores"} subtitle="Movimientos de caja y bancos aplicados a facturas, con retenciones y diferencial cambiario"
        icon={inbound ? <Wallet size={20} /> : <Coins size={20} />}
        actions={can("payments.write") && <button className="btn-primary" onClick={() => setOpen(true)}><Plus size={15} /> {inbound ? "Registrar cobro" : "Registrar pago"}</button>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-3">
        <input className="input" placeholder="Número, tercero, referencia" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data || []} searchable={false} pageSize={50}
          columns={[
            { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
            { key: "number", label: "Número", render: (r) => <Link className="font-mono text-xs text-brand-600 hover:underline" to={`/asientos/${r.entry_id}`}>{r.number}</Link> },
            { key: "partner_name", label: inbound ? "Cliente" : "Proveedor" },
            { key: "allocations", label: "Facturas", sortable: false, render: (r) => r.allocations.map((a: any) => <Link key={a.id} to={`/facturas/${a.invoice_id}`} className="mr-1 font-mono text-xs text-brand-600 hover:underline">{a.invoice_number}</Link>) },
            { key: "method", label: "Forma", render: (r) => ({ transfer: "Transferencia", cash: "Efectivo", check: "Cheque", card: "Tarjeta" } as any)[r.method] || r.method },
            { key: "withholding_amount", label: "Retenciones C$", align: "right", render: (r) => (Number(r.withholding_amount) ? money(r.withholding_amount) : "") },
            { key: "amount", label: "Monto neto", align: "right", render: (r) => money(r.amount, r.currency_code) },
            { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> },
            { key: "x", label: "", sortable: false, render: (r) => r.state === "posted" && can("payments.write") && <button className="btn-ghost btn-sm text-rose-600" onClick={() => setCancel(r)}><Ban size={13} /> Anular</button> },
          ]} />
      )}
      {open && <PaymentModal open onClose={() => { setOpen(false); q.refetch(); }} type={type} />}
      <Confirm open={!!cancel} danger title="Anular pago" text={`Se revertirá el asiento ${cancel?.number} y se restituirán los saldos de las facturas.`} onClose={() => setCancel(null)} onConfirm={() => doCancel.mutate(cancel.id)} />
    </div>
  );
}
