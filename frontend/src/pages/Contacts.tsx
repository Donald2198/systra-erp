import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileSpreadsheet, LayoutGrid, List, Mail, Pencil, Phone, Plus, Upload } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import Attachments from "../components/Attachments";
import { Badge, DataTable, Kpi, PageHeader, Spinner, StateBadge, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num } from "../lib/format";
import { useAction, usePartners } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { OpsBadge } from "./ops/common";
import { Avatar, PartnerModal } from "./Partners";

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const FILTERS = [{ key: "all", label: "Todos" }, { key: "customer", label: "Clientes" }, { key: "supplier", label: "Proveedores" }, { key: "employee", label: "Empleados" }];

function RoleBadges({ p }: { p: any }) {
  return <span className="flex flex-wrap gap-1">{p.is_customer && <Badge color="brand">Cliente</Badge>}{p.is_supplier && <Badge color="amber">Proveedor</Badge>}{p.is_employee && <Badge color="sky">Empleado</Badge>}</span>;
}

/** Contactos: vista de tarjetas (predeterminada) o de lista, filtros por tipo y acceso al expediente de cada contacto. */
export default function Contacts() {
  const { can } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [filter, setFilter] = useState(localStorage.getItem("systra.contacts.filter") || "all");
  const [view, setView] = useState<"cards" | "list">((localStorage.getItem("systra.contacts.view") as any) || "cards");
  const [q, setQ] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const partners = usePartners(filter === "all" ? undefined : filter);
  const [edit, setEdit] = useState<any>(null);
  const file = useRef<HTMLInputElement>(null);
  const save = useAction((p: any) => (p.id ? api.put(`/partners/${p.id}`, p) : api.post("/partners", p)), { ok: "Contacto guardado", invalidate: ["partners", "dossier"], onDone: () => setEdit(null) });
  const imp = useAction((f: File) => { const fd = new FormData(); fd.append("file", f); return api.upload("/partners/import", fd); },
    { invalidate: ["partners"], onDone: (r) => (r.ok ? toast.ok(`Importación: ${r.created} nuevos, ${r.updated} actualizados`) : toast.error({ message: r.errors.join("; ") })) });
  const t = norm(q.trim());
  const rows = useMemo(() => (partners.data || []).filter((p) => (showInactive || p.active) &&
    (!t || norm(`${p.name} ${p.trade_name || ""} ${p.ruc || ""} ${p.code} ${p.email || ""} ${p.phone || ""}`).includes(t))), [partners.data, t, showInactive]);
  const setF = (k: string) => { setFilter(k); localStorage.setItem("systra.contacts.filter", k); };
  const setV = (v: "cards" | "list") => { setView(v); localStorage.setItem("systra.contacts.view", v); };
  return (
    <div>
      <PageHeader title="Contactos" subtitle="Clientes, proveedores y empleados de la empresa"
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/partners/export").catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>}
          {can("data.import") && <><input ref={file} type="file" accept=".xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && imp.mutate(e.target.files[0])} />
            <button className="btn-secondary" onClick={() => file.current?.click()}><Upload size={15} /> Importar</button></>}
          {can("partners.write") && <button className="btn-primary" onClick={() => setEdit({ is_customer: filter !== "supplier" && filter !== "employee", is_supplier: filter === "supplier", is_employee: filter === "employee",
            person_type: "juridica", country: "NI", payment_terms_days: filter === "supplier" ? 0 : 30, credit_limit: 0, active: true })}><Plus size={15} /> Nuevo contacto</button>}
        </>} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Tabs tabs={FILTERS} value={filter} onChange={setF} />
        <input className="input ml-auto w-full sm:w-72" placeholder="Buscar por nombre, RUC, correo o teléfono" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="flex items-center gap-1.5 text-xs text-slate-500"><input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Inactivos</label>
        <div className="flex rounded-lg border border-slate-200 p-0.5 dark:border-slate-700">
          <button title="Tarjetas" className={`rounded-md p-1.5 ${view === "cards" ? "bg-brand-50 text-brand-700 dark:bg-slate-800" : "text-slate-400"}`} onClick={() => setV("cards")}><LayoutGrid size={15} /></button>
          <button title="Lista" className={`rounded-md p-1.5 ${view === "list" ? "bg-brand-50 text-brand-700 dark:bg-slate-800" : "text-slate-400"}`} onClick={() => setV("list")}><List size={15} /></button>
        </div>
      </div>
      {partners.isLoading ? <Spinner /> : view === "cards" ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {rows.slice(0, 300).map((p) => (
              <button key={p.id} onClick={() => nav(`/contactos/${p.id}`)} className={`card flex gap-3 p-4 text-left transition hover:-translate-y-0.5 hover:shadow-md ${p.active ? "" : "opacity-60"}`}>
                <Avatar p={p} size={52} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold">{p.trade_name || p.name}</span>
                  {p.trade_name && p.trade_name !== p.name && <span className="block truncate text-xs text-slate-500">{p.name}</span>}
                  <span className="mt-1 block"><RoleBadges p={p} /></span>
                  {p.ruc && <span className="mt-1 block truncate text-xs text-slate-500">RUC {p.ruc}</span>}
                  {p.phone && <span className="flex items-center gap-1 truncate text-xs text-slate-500"><Phone size={11} /> {p.phone}</span>}
                  {p.email && <span className="flex items-center gap-1 truncate text-xs text-slate-500"><Mail size={11} /> {p.email}</span>}
                  {(p.receivable > 0 || p.payable > 0) && <span className="mt-1 block text-xs">
                    {p.receivable > 0 && <span className="mr-2 text-brand-700">CxC {money(p.receivable)}</span>}{p.payable > 0 && <span className="text-amber-700">CxP {money(p.payable)}</span>}</span>}
                  {!p.active && <span className="text-xs text-rose-600">Inactivo</span>}
                </span>
              </button>
            ))}
          </div>
          {rows.length > 300 && <p className="mt-3 text-center text-xs text-slate-500">Se muestran 300 de {rows.length}. Afine la búsqueda o use la vista de lista.</p>}
          {!rows.length && <p className="mt-10 text-center text-sm text-slate-500">No hay contactos que coincidan.</p>}
        </>
      ) : (
        <DataTable rows={rows} searchable={false} onRowClick={(p) => nav(`/contactos/${p.id}`)} pageSize={50}
          columns={[
            { key: "code", label: "Código", render: (p) => <span className="font-mono text-xs">{p.code}</span> },
            { key: "name", label: "Nombre", render: (p) => <span className="flex items-center gap-2"><Avatar p={p} size={26} />{p.trade_name || p.name}</span> },
            { key: "ruc", label: "RUC / Cédula" },
            { key: "roles", label: "Tipo", sortable: false, render: (p) => <RoleBadges p={p} /> },
            { key: "phone", label: "Teléfono" },
            { key: "email", label: "Correo" },
            { key: "receivable", label: "CxC", align: "right", render: (p) => (p.receivable ? money(p.receivable) : "") },
            { key: "payable", label: "CxP", align: "right", render: (p) => (p.payable ? money(p.payable) : "") },
            { key: "active", label: "Estado", render: (p) => (p.active ? <Badge color="emerald">Activo</Badge> : <Badge color="slate">Inactivo</Badge>) },
          ]} />
      )}
      <PartnerModal edit={edit} setEdit={setEdit} onSave={(p) => save.mutate(p)} saving={save.isPending} />
    </div>
  );
}

const PAY_METHOD: Record<string, string> = { cash: "Efectivo", transfer: "Transferencia", check: "Cheque", card: "Tarjeta" };

export function ContactDossier() {
  const { id } = useParams();
  const { can } = useAuth();
  const nav = useNavigate();
  const [range, setRange] = useState({ date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["dossier", id, range], queryFn: () => api.get<any>(`/partners/${id}/dossier`, range) });
  const [tab, setTab] = useState("general");
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((p: any) => api.put(`/partners/${p.id}`, p), { ok: "Contacto guardado", invalidate: ["partners", "dossier"], onDone: () => setEdit(null) });
  if (q.isLoading) return <Spinner />;
  const d = q.data;
  if (!d) return <p>Contacto no encontrado.</p>;
  const p = d.partner, s = d.summary;
  const has = (k: string) => d.sections.includes(k);
  const tabs = [{ key: "general", label: "Información general" },
    ...(has("statement") ? [{ key: "statement", label: "Estado de cuenta" }] : []),
    ...(has("invoices") ? [{ key: "invoices", label: `Facturas (${d.invoices.length})` }, { key: "notes", label: `Notas (${d.notes.length})` }] : []),
    ...(has("payments") ? [{ key: "payments", label: `Cobros y pagos (${d.payments.length})` }] : []),
    ...(has("sales") && p.is_customer ? [{ key: "sales", label: "Ventas" }] : []),
    ...(has("purchases") && p.is_supplier ? [{ key: "purchases", label: "Compras" }] : []),
    ...(d.returns ? [{ key: "returns", label: `Devoluciones (${d.returns.length})` }] : []),
    { key: "attachments", label: "Adjuntos" }];
  const invCols = [
    { key: "date", label: "Fecha", render: (r: any) => fdate(r.date) },
    { key: "number", label: "Número", render: (r: any) => <span className="font-mono text-xs">{r.number || "(borrador)"}</span> },
    { key: "type_label", label: "Tipo" },
    { key: "due_date", label: "Vence", render: (r: any) => fdate(r.due_date) },
    { key: "amount_total", label: "Total", align: "right" as const, render: (r: any) => money(r.amount_total, r.currency_code) },
    { key: "amount_residual", label: "Saldo", align: "right" as const, render: (r: any) => (r.state === "posted" ? money(r.amount_residual, r.currency_code) : "") },
    { key: "state", label: "Estado", render: (r: any) => <span className="flex gap-1"><StateBadge state={r.state} />{r.state === "posted" && <StateBadge state={r.payment_state} />}</span> },
  ];
  return (
    <div>
      <div className="mb-4 flex flex-wrap items-start gap-4">
        <Avatar p={p} size={72} />
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-semibold">{p.trade_name || p.name}</h1>
          {p.trade_name && p.trade_name !== p.name && <p className="text-sm text-slate-500">{p.name}</p>}
          <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-500"><RoleBadges p={p} />{p.ruc && <span>RUC {p.ruc}</span>}<span className="font-mono text-xs">{p.code}</span>
            {!p.active && <Badge color="slate">Inactivo</Badge>}</div>
        </div>
        <div className="flex gap-2">
          <Link to="/contactos" className="btn-secondary"><ArrowLeft size={15} /> Contactos</Link>
          {can("partners.write") && <button className="btn-secondary" onClick={() => setEdit(p)}><Pencil size={15} /> Editar</button>}
          {can("invoices.write") && p.is_customer && <button className="btn-primary" onClick={() => nav("/facturas/nueva?tipo=out_invoice")}><Plus size={15} /> Factura</button>}
        </div>
      </div>
      {s && <div className="mb-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {p.is_customer && <Kpi label="Por cobrar" value={money(s.receivable_nio)} tone="brand" />}
        {p.is_supplier && <Kpi label="Por pagar" value={money(s.payable_nio)} tone="amber" />}
        <Kpi label="Vencido" value={money(s.overdue_nio)} tone="rose" />
        {p.is_customer && <Kpi label="Ventas (sin IVA)" value={money(s.sales_nio)} tone="accent" />}
        {p.is_supplier && <Kpi label="Compras (sin IVA)" value={money(s.purchases_nio)} tone="slate" />}
      </div>}
      <div className="mb-3 overflow-x-auto"><Tabs tabs={tabs} value={tab} onChange={setTab} /></div>
      {tab === "general" && (
        <div className="card grid gap-4 p-4 text-sm sm:grid-cols-3">
          {[["Razón social", p.name], ["Nombre comercial", p.trade_name], ["RUC / Cédula", p.ruc], ["Tipo de persona", p.person_type === "natural" ? "Natural" : "Jurídica"],
            ["Correo", p.email], ["Teléfono", p.phone], ["Dirección", p.address], ["Ciudad", p.city], ["País", p.country],
            ["Días de crédito", `${p.payment_terms_days} días`], ["Límite de crédito", money(p.credit_limit)], ["Agente retenedor", p.is_withholding_agent ? "Sí" : "No"],
            ["Exento de IVA", p.vat_exempt ? "Sí" : "No"], ...(p.is_employee ? [["Cargo", p.job_title]] : []), ["Notas", p.notes]].map(([k, v]) => (
            <p key={k as string}><span className="block text-xs text-slate-500">{k}</span>{v || "—"}</p>
          ))}
        </div>
      )}
      {tab === "statement" && d.statement && (
        <div className="card p-4">
          <div className="mb-3 flex flex-wrap items-end gap-2 text-sm">
            <label>Desde <input type="date" className="input" value={range.date_from || d.statement.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} /></label>
            <label>Hasta <input type="date" className="input" value={range.date_to || d.statement.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} /></label>
            <span className="ml-auto">Saldo inicial <b>{money(d.statement.opening)}</b> · Saldo final <b>{money(d.statement.closing)}</b></span>
          </div>
          <DataTable rows={d.statement.lines} searchable={false} pageSize={50}
            columns={[
              { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
              { key: "number", label: "Asiento", render: (r) => r.entry_id ? <Link className="font-mono text-xs text-brand-600" to={`/asientos/${r.entry_id}`}>{r.number}</Link> : <span className="font-mono text-xs">{r.number}</span> },
              { key: "description", label: "Concepto", className: "max-w-sm truncate" },
              { key: "account", label: "Cuenta", className: "text-xs" },
              { key: "debit", label: "Débito", align: "right", render: (r) => (Number(r.debit) ? num(r.debit) : "") },
              { key: "credit", label: "Crédito", align: "right", render: (r) => (Number(r.credit) ? num(r.credit) : "") },
              { key: "running", label: "Saldo", align: "right", render: (r) => num(r.running) },
            ]} />
        </div>
      )}
      {tab === "invoices" && <DataTable rows={d.invoices} onRowClick={(r) => nav(`/facturas/${r.id}`)} columns={invCols} />}
      {tab === "notes" && <DataTable rows={d.notes} onRowClick={(r) => nav(`/facturas/${r.id}`)} columns={[...invCols.slice(0, 3), { key: "reason_label", label: "Motivo" }, ...invCols.slice(4)]} />}
      {tab === "payments" && <DataTable rows={d.payments} onRowClick={(r) => nav(`/tesoreria/recibos/payment/${r.id}`)}
        columns={[
          { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
          { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
          { key: "payment_type", label: "Tipo", render: (r) => (r.payment_type === "inbound" ? "Cobro" : "Pago") },
          { key: "method", label: "Forma", render: (r) => PAY_METHOD[r.method] || r.method },
          { key: "amount", label: "Monto", align: "right", render: (r) => money(r.amount, r.currency_code) },
          { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> },
        ]} />}
      {tab === "sales" && <DataTable rows={d.sale_orders} onRowClick={(r) => nav(`/ventas/pedido/${r.id}`)}
        columns={[{ key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
          { key: "amount_total", label: "Total", align: "right", render: (r) => money(r.amount_total, r.currency_code) }, { key: "state", label: "Estado", render: (r) => <OpsBadge state={r.state} /> }]} />}
      {tab === "purchases" && <DataTable rows={d.purchase_orders} onRowClick={(r) => nav(`/compras/orden/${r.id}`)}
        columns={[{ key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
          { key: "amount_total", label: "Total", align: "right", render: (r) => money(r.amount_total, r.currency_code) }, { key: "state", label: "Estado", render: (r) => <OpsBadge state={r.state} /> }]} />}
      {tab === "returns" && <DataTable rows={d.returns} onRowClick={(r) => nav(`/devoluciones/${r.id}`)}
        columns={[{ key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> },
          { key: "kind", label: "Tipo", render: (r) => (r.kind === "sale" ? "Devolución de venta" : "Devolución de compra") }, { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state === "done" ? "posted" : r.state} /> }]} />}
      {tab === "attachments" && <Attachments model="Partner" id={p.id} />}
      <PartnerModal edit={edit} setEdit={setEdit} onSave={(x) => save.mutate(x)} saving={save.isPending} />
    </div>
  );
}
