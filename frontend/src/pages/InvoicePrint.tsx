import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { fdate, money, num } from "../lib/format";
import { useCompany } from "../lib/hooks";
import { Spinner } from "../components/ui";

const TITLES: Record<string, string> = { out_invoice: "FACTURA", out_refund: "NOTA DE CRÉDITO", out_debit: "NOTA DE DÉBITO", in_invoice: "FACTURA DE PROVEEDOR (REGISTRO)",
  in_refund: "NOTA DE CRÉDITO DE PROVEEDOR (REGISTRO)", in_debit: "NOTA DE DÉBITO DE PROVEEDOR (REGISTRO)" };

/** Vista imprimible de una factura (usar "Imprimir" → "Guardar como PDF" del navegador). */
export default function InvoicePrint() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api.get<any>(`/invoices/${id}`) });
  const c = useCompany();
  const taxes = useQuery({ queryKey: ["taxes"], queryFn: () => api.get<any[]>("/taxes") });
  const dgi = useQuery({ queryKey: ["dgi-settings"], queryFn: () => api.get<any>("/dgi/settings"), retry: false });
  useEffect(() => { document.title = q.data ? `${q.data.number || "Borrador"} — ${q.data.partner_name}` : "Factura"; }, [q.data]);
  if (q.isLoading || c.isLoading) return <Spinner />;
  const d = q.data, co = c.data;
  if (!d) return <p className="p-6">Factura no encontrada.</p>;
  const cur = d.currency_code;
  const taxName = (code: string) => taxes.data?.find((t) => t.code === code)?.name || code;
  const branch = co?.branches?.find((b: any) => b.id === d.branch_id);
  const g = dgi.data || {};
  const sale = d.move_type === "out_invoice";
  const credit = d.due_date && d.due_date !== d.date;
  return (
    <div className="min-h-screen bg-slate-100 py-6 print:bg-white print:py-0">
      <div className="mx-auto mb-4 flex max-w-[210mm] items-center gap-2 px-2 print:hidden">
        <Link to={`/facturas/${d.id}`} className="btn-secondary"><ArrowLeft size={15} /> Volver</Link>
        <button className="btn-primary ml-auto" onClick={() => window.print()}><Printer size={15} /> Imprimir / Guardar PDF</button>
      </div>
      <div className="mx-auto max-w-[210mm] bg-white p-10 text-[13px] text-slate-800 shadow print:max-w-none print:p-0 print:shadow-none">
        {d.state === "draft" && <p className="mb-4 rounded border border-amber-300 bg-amber-50 p-2 text-center font-semibold text-amber-800">BORRADOR — SIN VALIDEZ</p>}
        {d.state === "cancelled" && <p className="mb-4 rounded border border-rose-300 bg-rose-50 p-2 text-center font-semibold text-rose-800">ANULADA</p>}
        <div className="flex items-start justify-between gap-6 border-b-2 border-slate-800 pb-4">
          <div>
            <h1 className="text-xl font-bold">{co?.legal_name || co?.name}</h1>
            {co?.legal_name && co?.name !== co?.legal_name && <p className="font-medium">{co?.name}</p>}
            <p>RUC: {co?.ruc}</p>
            {g.regime && <p>{g.regime}{g.economic_activity && ` · ${g.economic_activity}`}</p>}
            <p>{co?.address}</p>
            <p>{[co?.phone, co?.email].filter(Boolean).join(" · ")}</p>
            {branch && <p>Sucursal: {branch.name}</p>}
          </div>
          <div className="text-right">
            <h2 className="text-lg font-bold">{TITLES[d.move_type] || d.type_label}{sale && ` DE ${credit ? "CRÉDITO" : "CONTADO"}`}</h2>
            {d.fiscal_number ? <><p className="text-base font-semibold text-rose-700">N.º {d.fiscal_number}</p><p className="text-xs text-slate-500">Ref. contable {d.number}</p></>
              : <p className="text-base font-semibold">N.º {d.number || "—"}</p>}
            {d.supplier_reference && <p>Ref. proveedor: {d.supplier_reference}</p>}
            <p>Fecha: {fdate(d.date)}</p>
            <p>Vence: {fdate(d.due_date)}</p>
            <p>Moneda: {cur === "USD" ? "Dólares (US$)" : "Córdobas (C$)"}{cur !== "NIO" && ` · TC ${num(d.exchange_rate)}`}</p>
          </div>
        </div>
        <div className="my-4 grid grid-cols-2 gap-4">
          <div><p className="text-xs uppercase text-slate-500">{d.move_type.startsWith("out") ? "Cliente" : "Proveedor"}</p>
            <p className="font-semibold">{d.partner_name}</p><p>RUC: {d.partner_ruc || "—"}</p>{d.partner_address && <p className="text-xs">{d.partner_address}</p>}</div>
          <div className="text-right">
            {(d.refund_of || d.reason_label) && <div className="mb-2">
              {d.refund_of && <p><span className="text-xs uppercase text-slate-500">Factura afectada: </span><b>{d.refund_of.number}</b> del {fdate(d.refund_of.date)}</p>}
              {d.reason_label && <p><span className="text-xs uppercase text-slate-500">Motivo: </span>{d.reason_label}</p>}
            </div>}
            {d.warehouse_name && <p className="text-xs text-slate-500">Bodega: {d.warehouse_name}</p>}
            {d.withholding_codes?.length > 0 && <><p className="text-xs uppercase text-slate-500">Retenciones aplicables</p>{d.withholding_codes.map((w: string) => <p key={w}>{taxName(w)}</p>)}</>}</div>
        </div>
        <table className="w-full border-collapse">
          <thead><tr className="border-y border-slate-400 bg-slate-100 text-left text-xs uppercase print:bg-transparent">
            <th className="py-1.5 pl-1">Código</th><th>Descripción</th><th className="text-right">Cant.</th><th>Unidad</th><th className="text-right">Precio unit.</th><th className="text-right">Desc. %</th><th className="text-right">Impuesto</th><th className="pr-1 text-right">Subtotal</th></tr></thead>
          <tbody>{d.lines.map((l: any) => (
            <tr key={l.id} className="border-b border-slate-200 align-top">
              <td className="py-1.5 pl-1 font-mono text-[11px]">{l.product_ref || ""}</td><td>{l.description}</td><td className="text-right">{num(l.quantity)}</td><td className="pl-2 text-xs">{l.uom || ""}</td><td className="text-right">{num(l.unit_price)}</td>
              <td className="text-right">{Number(l.discount_pct) ? num(l.discount_pct) : ""}</td><td className="text-right text-xs">{l.tax_codes.join(", ")}</td>
              <td className="pr-1 text-right tabular-nums">{num(l.subtotal)}</td></tr>))}</tbody>
        </table>
        <div className="mt-4 flex justify-end">
          <dl className="w-72">
            <div className="flex justify-between py-0.5"><dt>Subtotal</dt><dd className="tabular-nums">{money(d.amount_untaxed, cur)}</dd></div>
            <div className="flex justify-between py-0.5"><dt>IVA</dt><dd className="tabular-nums">{money(d.amount_tax, cur)}</dd></div>
            <div className="mt-1 flex justify-between border-t-2 border-slate-800 pt-1 text-base font-bold"><dt>TOTAL</dt><dd className="tabular-nums">{money(d.amount_total, cur)}</dd></div>
            {d.state === "posted" && <div className="flex justify-between py-0.5 text-slate-600"><dt>Saldo pendiente</dt><dd className="tabular-nums">{money(d.amount_residual, cur)}</dd></div>}
          </dl>
        </div>
        {d.notes && <p className="mt-6 whitespace-pre-line border-t border-slate-200 pt-2"><span className="font-semibold">Notas: </span>{d.notes}</p>}
        <div className="mt-16 grid grid-cols-2 gap-16 text-center text-xs">
          <div className="border-t border-slate-500 pt-1">Elaborado por{d.created_by_name ? `: ${d.created_by_name}` : ""}</div><div className="border-t border-slate-500 pt-1">Recibido conforme</div>
        </div>
        {sale && g.auth_number ? <div className="mt-8 flex items-end justify-between gap-4 border-t border-slate-300 pt-2 text-[10px] text-slate-600">
          <div>{g.printer && <p>Sistema/imprenta: {g.printer}{g.printer_ruc && ` · RUC ${g.printer_ruc}`}</p>}<p>Original: cliente · Copia: emisor</p></div>
          <div className="text-right"><p className="font-semibold">Autorización DGI N.º {g.auth_number}</p>
            {g.range_from && <p>Rango autorizado {g.series ? `${g.series}-` : ""}{g.range_from} al {g.series ? `${g.series}-` : ""}{g.range_to}{g.auth_date && ` · ${fdate(g.auth_date)}`}</p>}</div>
        </div> : <p className="mt-8 text-center text-[10px] text-slate-400">Documento generado por SyStra ERP. {sale ? "Configure la autorización DGI (Contabilidad > Configuración > Datos fiscales DGI) para imprimir en formato fiscal." : "Registro interno de compra."}</p>}
      </div>
    </div>
  );
}
