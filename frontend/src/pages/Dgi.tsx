import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, FileSpreadsheet, Landmark, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, num } from "../lib/format";
import { useAction, useTaxes } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { DataTable, Field, Kpi, PageHeader, Spinner, Tabs } from "../components/ui";

const MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];

/** Declaración mensual de impuestos (DMI) y archivos VET, calculados desde facturas y pagos. */
export function DgiMonthly() {
  const { can } = useAuth();
  const toast = useToast();
  const now = new Date();
  const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const [year, setYear] = useState(prev.getFullYear());
  const [month, setMonth] = useState(prev.getMonth() + 1);
  const [tab, setTab] = useState("summary");
  const q = useQuery({ queryKey: ["dgi-monthly", year, month], queryFn: () => api.get<any>("/dgi/monthly", { year, month }) });
  const d = q.data;
  return (
    <div>
      <PageHeader title="Declaración mensual DGI (DMI / VET)" subtitle="IVA, retenciones IR en la fuente y anticipo IR del mes, con archivo Excel para la Ventanilla Electrónica Tributaria" icon={<Landmark size={20} />}
        actions={<>
          <select className="input w-auto" value={month} onChange={(e) => setMonth(Number(e.target.value))}>{MONTHS.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}</select>
          <input type="number" className="input w-24" value={year} onChange={(e) => setYear(Number(e.target.value))} />
          {can("data.export") && <button className="btn-primary" onClick={() => api.download("/dgi/monthly/export", { year, month }, `DMI_VET_${year}_${month}.xlsx`).catch(toast.error)}><FileSpreadsheet size={15} /> Exportar Excel (VET)</button>}
        </>} />
      {q.isLoading || !d ? <Spinner /> : <>
        {d.warnings.length > 0 && <div className="card mb-4 border-l-4 border-l-amber-500 p-3 text-sm">
          <p className="mb-1 flex items-center gap-2 font-medium"><AlertTriangle size={15} className="text-amber-500" /> Revise antes de declarar</p>
          <ul className="list-disc pl-6 text-slate-600 dark:text-slate-300">{d.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></div>}
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label={Number(d.vat_balance) >= 0 ? "IVA a pagar" : "IVA saldo a favor"} value={`C$ ${num(Math.abs(Number(d.vat_balance)))}`} tone={Number(d.vat_balance) >= 0 ? "amber" : "emerald"} />
          <Kpi label="Anticipo IR a pagar" value={`C$ ${num(d.advance_payable)}`} sub={`${Number(d.advance.rate)}% sobre C$ ${num(d.advance.base)}`} />
          <Kpi label="Retenciones IR a enterar" value={`C$ ${num(d.withholdings.reduce((s: number, r: any) => s + Number(r.withheld), 0))}`} sub={`${d.withholdings.length} retenciones`} />
          <Kpi label="Total a pagar DGI" value={`C$ ${num(d.total_dgi)}`} sub={`Vence ${fdate(d.due_date)} (verificar calendario)`} tone="rose" />
        </div>
        <Tabs tabs={[{ key: "summary", label: "Resumen" }, { key: "wh", label: "Retenciones (VET)" }, { key: "purchases", label: "Compras (crédito IVA)" }, { key: "sales", label: "Ventas (débito IVA)" }]} value={tab} onChange={setTab} />
        {tab === "summary" && <div className="grid gap-4 lg:grid-cols-2">
          <div className="card p-4"><h3 className="mb-2 font-semibold">Declaración del período: {d.period_label}</h3>
            <table className="w-full text-sm"><tbody>{d.summary.map((r: any, i: number) => <tr key={i} className={`border-b border-slate-100 dark:border-slate-800 ${r._bold ? "font-semibold" : ""}`}><td className="py-1.5">{r.concept}</td><td className="text-right tabular-nums">{num(r.amount)}</td></tr>)}</tbody></table></div>
          <div className="card p-4"><h3 className="mb-2 font-semibold">IVA por código</h3>
            <table className="w-full text-sm"><thead><tr><th className="th">Impuesto</th><th className="th text-right">Base</th><th className="th text-right">IVA</th></tr></thead>
              <tbody>{[...d.vat_sales, ...d.vat_purchases].map((r: any, i: number) => <tr key={i}><td className="td">{r.name}</td><td className="td num">{num(r.base)}</td><td className="td num">{num(r.tax)}</td></tr>)}</tbody></table>
            {d.municipal_withholdings.length > 0 && <p className="mt-3 text-xs text-slate-500">Retenciones municipales (IMI) del mes: {d.municipal_withholdings.map((m: any) => `${m.code} C$ ${num(m.amount)}`).join(", ")}. Se declaran en la alcaldía, no en la VET.</p>}
          </div></div>}
        {tab === "wh" && <DataTable rows={d.withholdings} columns={[
          { key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "ruc", label: "RUC", render: (r) => <span className={r.ruc.length !== 14 ? "text-rose-600" : ""}>{r.ruc}</span> },
          { key: "partner", label: "Proveedor" }, { key: "invoice", label: "Factura" }, { key: "code", label: "Código" },
          { key: "rate", label: "Alícuota", align: "right", render: (r) => `${Number(r.rate)}%` }, { key: "base", label: "Base", align: "right", render: (r) => num(r.base) },
          { key: "withheld", label: "Retenido", align: "right", render: (r) => num(r.withheld) }, { key: "renglon", label: "Renglón", render: (r) => r.renglon || <span className="text-rose-600">falta</span> }]} />}
        {tab === "purchases" && <DataTable rows={d.purchases} columns={[
          { key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "supplier_reference", label: "Factura proveedor", render: (r) => r.supplier_reference || r.number },
          { key: "ruc", label: "RUC" }, { key: "name", label: "Proveedor" }, { key: "base", label: "Base C$", align: "right", render: (r) => num(r.base) },
          { key: "vat", label: "IVA C$", align: "right", render: (r) => num(r.vat) }, { key: "total", label: "Total C$", align: "right", render: (r) => num(r.total) }]} />}
        {tab === "sales" && <DataTable rows={d.sales} columns={[
          { key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "number", label: "Factura" }, { key: "ruc", label: "RUC" }, { key: "name", label: "Cliente" },
          { key: "base", label: "Base C$", align: "right", render: (r) => num(r.base) }, { key: "vat", label: "IVA C$", align: "right", render: (r) => num(r.vat) },
          { key: "total", label: "Total C$", align: "right", render: (r) => num(r.total) }]} />}
        <p className="mt-4 text-xs text-slate-500">La hoja «VET Retenciones» del Excel sigue el formato publicado en las preguntas frecuentes de la DGI (RUC de 14 caracteres en la columna A, nombre sin signos en la B, alícuota en la H y renglón en la I, sin fórmulas ni totales). Valide las columnas y los códigos de renglón con la plantilla vigente de la VET antes de importar.</p>
      </>}
    </div>
  );
}

/** Datos fiscales DGI: autorización de facturación, rango de numeración y renglones VET por retención. */
export function DgiSettings() {
  const { can } = useAuth();
  const taxes = useTaxes();
  const q = useQuery({ queryKey: ["dgi-settings"], queryFn: () => api.get<any>("/dgi/settings") });
  const [f, setF] = useState<any>(null);
  useEffect(() => { if (q.data && !f) setF({ ...q.data, renglones: q.data.renglones || {} }); }, [q.data]);
  const save = useAction((x: any) => api.put("/dgi/settings", { ...x, range_from: x.range_from ? Number(x.range_from) : null, range_to: x.range_to ? Number(x.range_to) : null, auth_date: x.auth_date || null }),
    { ok: "Datos fiscales guardados", invalidate: ["dgi-settings", "company"] });
  const wh = [...(taxes.data || []).filter((t: any) => t.tax_kind === "withholding_ir" && t.scope !== "sale"), { code: "IR-SALARIOS", name: "IR rentas del trabajo (planilla)" }];
  const ro = !can("taxes.write");
  if (!f) return <Spinner />;
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  return (
    <div className="max-w-3xl">
      <PageHeader title="Datos fiscales DGI" subtitle="Autorización de facturación, numeración y códigos de renglón de la VET" icon={<Landmark size={20} />}
        actions={!ro && <button className="btn-primary" onClick={() => save.mutate(f)}><Save size={15} /> Guardar</button>} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2">
        <h3 className="font-semibold sm:col-span-2">Facturación autorizada</h3>
        <Field label="N.º de autorización DGI"><input className="input" disabled={ro} value={f.auth_number || ""} onChange={(e) => set("auth_number", e.target.value)} /></Field>
        <Field label="Fecha de autorización"><input type="date" className="input" disabled={ro} value={f.auth_date || ""} onChange={(e) => set("auth_date", e.target.value)} /></Field>
        <Field label="Serie"><input className="input" disabled={ro} value={f.series || ""} onChange={(e) => set("series", e.target.value)} /></Field>
        <div className="grid grid-cols-2 gap-2"><Field label="Rango desde"><input className="input" disabled={ro} value={f.range_from || ""} onChange={(e) => set("range_from", e.target.value)} /></Field>
          <Field label="Rango hasta"><input className="input" disabled={ro} value={f.range_to || ""} onChange={(e) => set("range_to", e.target.value)} /></Field></div>
        <Field label="Imprenta / proveedor del sistema"><input className="input" disabled={ro} value={f.printer || ""} onChange={(e) => set("printer", e.target.value)} /></Field>
        <Field label="RUC de la imprenta / proveedor"><input className="input" disabled={ro} value={f.printer_ruc || ""} onChange={(e) => set("printer_ruc", e.target.value)} /></Field>
        <Field label="Régimen"><input className="input" disabled={ro} value={f.regime || ""} onChange={(e) => set("regime", e.target.value)} /></Field>
        <Field label="Actividad económica"><input className="input" disabled={ro} value={f.economic_activity || ""} onChange={(e) => set("economic_activity", e.target.value)} /></Field>
        <p className="text-xs text-slate-500 sm:col-span-2">Con el rango configurado, cada factura de venta validada recibe un número fiscal correlativo (serie + número) que se imprime en la factura junto con la autorización. Próximo número: <b>{f.next_number || f.range_from || "—"}</b>. Al agotarse el rango, el sistema bloquea la validación hasta registrar una nueva autorización.</p>
      </div>
      <div className="card p-4">
        <h3 className="mb-1 font-semibold">Renglones de la VET por retención</h3>
        <p className="mb-3 text-xs text-slate-500">Escriba el código de renglón que corresponde a cada retención según la plantilla vigente de la DGI. Se usa en la columna I del archivo de retenciones.</p>
        <div className="grid gap-3 sm:grid-cols-2">{wh.map((t: any) => <Field key={t.code} label={`${t.code} — ${t.name}`}><input className="input" disabled={ro} value={f.renglones[t.code] || ""} onChange={(e) => setF({ ...f, renglones: { ...f.renglones, [t.code]: e.target.value } })} /></Field>)}</div>
      </div>
    </div>
  );
}
