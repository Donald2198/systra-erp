import { useQuery } from "@tanstack/react-query";
import { Barcode, Camera, CheckCircle2, Factory, PackageSearch, Play, Plus, Printer, Route, ShieldCheck, Trash2, Truck, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fdate, money, num, today } from "../../lib/format";
import { useAction } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import { DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, Tabs } from "../../components/ui";
import { BarcodeSvg, OpsBadge, prodLabel, useProducts, useWarehouses } from "./common";
import { ProductDetail } from "./Inventory";

// ------------------------------------------------------------------ control de compras
export function PurchaseControl() {
  const { can } = useAuth();
  const [tab, setTab] = useState("pending");
  const pending = useQuery({ queryKey: ["/purchase-orders", "pending"], queryFn: () => api.get<any[]>("/purchase-control/pending") });
  const settings = useQuery({ queryKey: ["purchase-control"], queryFn: () => api.get<any>("/purchase-control/settings") });
  const tenders = useQuery({ queryKey: ["tenders"], queryFn: () => api.get<any[]>("/purchase-control/tenders"), enabled: tab === "compare" });
  const [ref, setRef] = useState("");
  const cmp = useQuery({ queryKey: ["compare", ref], queryFn: () => api.get<any>(`/purchase-control/compare/${encodeURIComponent(ref)}`), enabled: !!ref });
  const [decide, setDecide] = useState<any>(null);
  const [cfg, setCfg] = useState<any>(null);
  useEffect(() => { if (settings.data) setCfg({ approval_limit: settings.data.approval_limit, min_quotes_over: settings.data.min_quotes_over, buyer_limits: settings.data.buyer_limits || {} }); }, [settings.data]);
  const act = useAction(() => api.post(`/purchase-control/${decide.id}/decide`, decide), { ok: (r) => `Orden ${r.number} ${r.state === "approved" ? "aprobada" : "rechazada"}`, invalidate: ["/purchase-orders", "compare"], onDone: () => setDecide(null) });
  const save = useAction(() => api.put("/purchase-control/settings", { ...cfg, approval_limit: Number(cfg.approval_limit), min_quotes_over: Number(cfg.min_quotes_over || 0) }), { ok: "Políticas de compra guardadas", invalidate: ["purchase-control"] });
  return (
    <div>
      <PageHeader title="Control de compras" subtitle="Aprobaciones por monto, límites por comprador y cuadros comparativos de cotizaciones" icon={<ShieldCheck size={20} />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "pending", label: `Por aprobar (${pending.data?.length ?? 0})` }, { key: "compare", label: "Comparar cotizaciones" }, { key: "settings", label: "Políticas" }]} />
      {tab === "pending" && (pending.isLoading ? <Spinner /> : <DataTable rows={pending.data || []} empty="No hay órdenes pendientes de aprobación" columns={[
        { key: "number", label: "Orden", render: (o) => <Link className="font-mono text-xs text-brand-600 hover:underline" to={`/compras/orden/${o.id}`}>{o.number}</Link> },
        { key: "date", label: "Fecha", render: (o) => fdate(o.date) }, { key: "partner_name", label: "Proveedor" }, { key: "buyer_name", label: "Solicitó" },
        { key: "amount_nio", label: "Monto sin IVA C$", align: "right", render: (o) => num(o.amount_nio) }, { key: "tender_ref", label: "Concurso" },
        { key: "x", label: "", render: (o) => can("purchases.approve") && <div className="flex gap-1"><button className="btn-primary btn-sm" onClick={() => setDecide({ id: o.id, approve: true, note: "" })}><CheckCircle2 size={13} /> Aprobar</button>
          <button className="btn-secondary btn-sm" onClick={() => setDecide({ id: o.id, approve: false, note: "" })}><XCircle size={13} /> Rechazar</button></div> }]} />)}
      {tab === "compare" && <div className="grid gap-4 lg:grid-cols-4">
        <div className="card p-3"><h4 className="mb-2 text-sm font-semibold">Concursos</h4>{(tenders.data || []).map((t) => <button key={t.tender_ref} onClick={() => setRef(t.tender_ref)}
          className={`block w-full rounded px-2 py-1.5 text-left text-sm ${ref === t.tender_ref ? "bg-brand-50 text-brand-700 dark:bg-brand-900/40" : "hover:bg-slate-50 dark:hover:bg-slate-800"}`}>{t.tender_ref} <span className="text-xs text-slate-500">({t.quotes})</span></button>)}
          {!tenders.data?.length && <p className="text-xs text-slate-500">Use el campo «Referencia de concurso» en las solicitudes para agruparlas.</p>}</div>
        <div className="lg:col-span-3">{!ref ? <p className="text-sm text-slate-500">Seleccione un concurso.</p> : cmp.isLoading ? <Spinner /> : cmp.data && <div className="card overflow-x-auto p-4">
          <table className="min-w-full text-sm"><thead><tr><th className="th">Producto</th>{cmp.data.orders.map((o: any) => <th key={o.id} className="th text-right"><Link to={`/compras/orden/${o.id}`} className="text-brand-600 hover:underline">{o.partner}</Link><br /><span className="font-mono text-[10px]">{o.number}</span> <OpsBadge state={o.state} /></th>)}</tr></thead>
            <tbody>{cmp.data.products.map((p: any) => <tr key={p.product_id}><td className="td">{p.description}</td>{cmp.data.orders.map((o: any) => { const x = p.offers[o.id]; return <td key={o.id} className={`td num ${p.best_order_id === o.id ? "bg-emerald-50 font-semibold text-emerald-700 dark:bg-emerald-900/20" : ""}`}>{x ? `${num(x.unit_price_nio)} × ${num(x.quantity)}` : "—"}</td>; })}</tr>)}
              <tr className="font-semibold"><td className="td">Total sin IVA C$</td>{cmp.data.orders.map((o: any) => <td key={o.id} className={`td num ${o.best ? "text-emerald-700" : ""}`}>{num(o.total_nio)}{o.best && " ★"}</td>)}</tr></tbody></table>
          <p className="mt-2 text-xs text-slate-500">Al aprobar una cotización del concurso, las demás quedan descartadas automáticamente.</p></div>}</div>
      </div>}
      {tab === "settings" && cfg && <div className="card max-w-2xl space-y-4 p-4">
        <p className="text-sm text-slate-500">{settings.data?.active ? "El control está activo: las órdenes que superan el límite quedan «por aprobar» y quien las solicita no puede aprobarlas." : "La aplicación Control de compras está inactiva: las órdenes se aprueban al confirmarse."}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Límite general sin aprobación (C$ sin IVA)"><input className="input text-right" disabled={!can("apps.manage")} value={cfg.approval_limit} onChange={(e) => setCfg({ ...cfg, approval_limit: e.target.value })} /></Field>
          <Field label="Exigir 3 cotizaciones sobre (C$, 0 = no exigir)"><input className="input text-right" disabled={!can("apps.manage")} value={cfg.min_quotes_over} onChange={(e) => setCfg({ ...cfg, min_quotes_over: e.target.value })} /></Field>
        </div>
        <div><h4 className="mb-2 text-sm font-semibold">Límite por comprador (vacío = límite general)</h4>
          {settings.data.users.map((u: any) => <div key={u.id} className="mb-1 flex items-center gap-2 text-sm"><span className="flex-1">{u.full_name} <span className="text-xs text-slate-500">{u.email}</span></span>
            <input className="input w-40 text-right" disabled={!can("apps.manage")} value={cfg.buyer_limits[u.id] ?? ""} onChange={(e) => setCfg({ ...cfg, buyer_limits: { ...cfg.buyer_limits, [u.id]: e.target.value === "" ? null : e.target.value } })} /></div>)}</div>
        {can("apps.manage") && <button className="btn-primary" onClick={() => save.mutate(undefined)}>Guardar políticas</button>}
      </div>}
      <Modal open={!!decide} onClose={() => setDecide(null)} title={decide?.approve ? "Aprobar orden" : "Rechazar orden"} size="sm"
        footer={<><button className="btn-secondary" onClick={() => setDecide(null)}>Cancelar</button><button className={decide?.approve ? "btn-primary" : "btn-danger"} onClick={() => act.mutate(undefined)}>Confirmar</button></>}>
        {decide && <Field label="Comentario"><input className="input" value={decide.note} onChange={(e) => setDecide({ ...decide, note: e.target.value })} /></Field>}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ lotes
export function Lots() {
  const [q, setQ] = useState("");
  const [withStock, setWithStock] = useState(true);
  const lots = useQuery({ queryKey: ["lots", withStock], queryFn: () => api.get<any[]>("/lots", { with_stock: withStock || undefined }) });
  const [trace, setTrace] = useState<number | null>(null);
  const t = useQuery({ queryKey: ["lot-trace", trace], queryFn: () => api.get<any>(`/lots/${trace}/trace`), enabled: !!trace });
  const rows = (lots.data || []).filter((l) => !q || `${l.name} ${l.code} ${l.product}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div>
      <PageHeader title="Lotes y vencimientos" subtitle="Trazabilidad por lote desde el proveedor hasta el cliente; consumo FEFO" icon={<PackageSearch size={20} />} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Kpi label="Lotes con existencia" value={(lots.data || []).filter((l) => Number(l.quantity) > 0).length} />
        <Kpi label="Vencen en 60 días" value={(lots.data || []).filter((l) => l.status === "soon" && Number(l.quantity) > 0).length} tone="amber" />
        <Kpi label="Vencidos con existencia" value={(lots.data || []).filter((l) => l.status === "expired" && Number(l.quantity) > 0).length} tone="rose" />
      </div>
      {lots.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(l) => setTrace(l.id)} searchable={false}
        toolbar={<div className="flex gap-2"><input className="input w-64" placeholder="Buscar lote o producto…" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={withStock} onChange={(e) => setWithStock(e.target.checked)} /> Solo con existencia</label></div>}
        columns={[{ key: "name", label: "Lote", render: (l) => <span className="font-mono">{l.name}</span> }, { key: "code", label: "Código" }, { key: "product", label: "Producto" },
          { key: "expiry_date", label: "Vence", render: (l) => fdate(l.expiry_date) }, { key: "days_left", label: "Días", align: "right" },
          { key: "quantity", label: "Existencia", align: "right", render: (l) => num(l.quantity) }, { key: "value", label: "Valor C$", align: "right", render: (l) => num(l.value) },
          { key: "status", label: "Estado", render: (l) => l.expiry_date ? <OpsBadge state={l.status} /> : "" }]} />}
      <Modal open={!!trace} onClose={() => setTrace(null)} title={t.data ? `Lote ${t.data.lot.name} · ${t.data.product.name}` : "Lote"} size="lg">
        {!t.data ? <Spinner /> : <>
          <p className="mb-2 text-sm">Vence: <b>{fdate(t.data.lot.expiry_date) || "—"}</b> · Existencia: {t.data.stock.map((s: any) => `${s.warehouse} ${num(s.quantity)}`).join(", ") || "0"}</p>
          <table className="min-w-full text-sm"><thead><tr><th className="th">Fecha</th><th className="th">Movimiento</th><th className="th">Referencia</th><th className="th">Tercero</th><th className="th">Bodega</th><th className="th text-right">Cantidad</th></tr></thead>
            <tbody>{t.data.moves.map((m: any) => <tr key={m.id}><td className="td">{fdate(m.date)}</td><td className="td">{m.type_label}</td><td className="td font-mono text-xs">{m.reference}</td><td className="td">{m.partner}</td><td className="td">{m.warehouse}</td>
              <td className={`td num ${Number(m.quantity) < 0 ? "text-rose-600" : "text-emerald-700"}`}>{num(m.quantity)}</td></tr>)}</tbody></table></>}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ código de barras
export function BarcodePage() {
  const { can } = useAuth();
  const toast = useToast();
  const whs = useWarehouses();
  const [code, setCode] = useState("");
  const [found, setFound] = useState<any>(null);
  const [counting, setCounting] = useState(false);
  const [counts, setCounts] = useState<Record<string, { label: string; qty: number }>>({});
  const [wh, setWh] = useState<number | null>(null);
  const [camera, setCamera] = useState(false);
  const [view, setView] = useState<number | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const lookup = async (c: string) => {
    try {
      const r = await api.get<any>("/barcode/lookup", { code: c });
      setFound(r);
      if (counting) {
        const key = r.lot ? r.lot.name : r.product.barcode || r.product.code;
        setCounts((x) => ({ ...x, [key]: { label: `${r.product.code} · ${r.product.name}${r.lot ? ` · lote ${r.lot.name}` : ""}`, qty: (x[key]?.qty || 0) + 1 } }));
      }
    } catch (e) { toast.error(e); setFound(null); }
    setCode("");
    input.current?.focus();
  };
  useEffect(() => {
    if (!camera) return;
    const BD = (window as any).BarcodeDetector;
    if (!BD) { toast.error(new Error("Este navegador no permite leer códigos con la cámara; use un lector USB o escriba el código")); setCamera(false); return; }
    let stream: MediaStream | null = null, stop = false, last = "";
    const det = new BD({ formats: ["ean_13", "code_128", "ean_8", "upc_a", "qr_code"] });
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }).then((s) => {
      stream = s;
      if (video.current) { video.current.srcObject = s; video.current.play(); }
      const tick = async () => {
        if (stop || !video.current) return;
        try { const r = await det.detect(video.current); if (r[0] && r[0].rawValue !== last) { last = r[0].rawValue; lookup(last); setTimeout(() => (last = ""), 1500); } } catch { /* cuadro sin código */ }
        setTimeout(tick, 300);
      };
      tick();
    }).catch((e) => { toast.error(e); setCamera(false); });
    return () => { stop = true; stream?.getTracks().forEach((t) => t.stop()); };
  }, [camera]); // eslint-disable-line
  const submit = useAction(() => api.post("/barcode/count", { warehouse_id: wh, date: today(), counts: Object.fromEntries(Object.entries(counts).map(([k, v]) => [k, v.qty])) }),
    { ok: (r) => `Conteo aplicado: ${r.moves} ajustes (${r.reference})`, invalidate: ["products"], onDone: () => { setCounts({}); setCounting(false); } });
  const assign = useAction(() => api.post("/barcode/assign-missing"), { ok: (r) => `${r.assigned} productos recibieron código EAN-13`, invalidate: ["products"] });
  const p = found?.product;
  return (
    <div>
      <PageHeader title="Código de barras" subtitle="Consulta rápida, conteo físico por escaneo y etiquetas imprimibles" icon={<Barcode size={20} />}
        actions={<>
          <Link className="btn-secondary" to="/codigo-barras/etiquetas" target="_blank"><Printer size={15} /> Etiquetas</Link>
          {can("products.write") && <button className="btn-secondary" onClick={() => assign.mutate(undefined)}>Asignar códigos faltantes</button>}
        </>} />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-4">
          <div className="flex gap-2">
            <input ref={input} autoFocus className="input text-lg" placeholder="Escanee o escriba el código y presione Enter" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === "Enter" && code.trim() && lookup(code.trim())} />
            <button className={camera ? "btn-danger" : "btn-secondary"} onClick={() => setCamera(!camera)}><Camera size={16} /></button>
          </div>
          {camera && <video ref={video} className="mt-3 w-full rounded-lg bg-black" muted playsInline />}
          <div className="mt-3 flex items-center gap-3 text-sm">
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={counting} onChange={(e) => setCounting(e.target.checked)} /> Modo conteo físico</label>
            {counting && <select className="input w-56" value={wh || ""} onChange={(e) => setWh(Number(e.target.value) || null)}><option value="">Bodega contada…</option>{whs.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>}
          </div>
          {p && <div className="mt-4 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
            <div className="flex items-start justify-between gap-3"><div><p className="font-semibold">{p.name}</p><p className="text-xs text-slate-500">{p.code} · {p.category} {found.lot && `· lote ${found.lot.name} (vence ${fdate(found.lot.expiry_date)})`}</p>
              <p className="mt-1 text-sm">Precio {money(p.sale_price)} · Existencia <b>{num(p.qty_on_hand)} {p.uom}</b></p></div>{p.barcode && <BarcodeSvg code={p.barcode} height={36} module={1.2} />}</div>
            <div className="mt-2 flex flex-wrap gap-2">{p.stock.map((s: any, i: number) => <span key={i} className="rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800">{s.warehouse_code}{s.lot ? ` · ${s.lot}` : ""}: {num(s.quantity)}</span>)}</div>
            <button className="btn-ghost btn-sm mt-2" onClick={() => setView(p.id)}>Ver kardex</button>
          </div>}
        </div>
        {counting && <div className="card p-4">
          <h3 className="mb-2 font-semibold">Conteo en curso</h3>
          {!Object.keys(counts).length ? <p className="text-sm text-slate-500">Cada lectura suma 1 unidad. Puede corregir la cantidad.</p> :
            <table className="min-w-full text-sm"><tbody>{Object.entries(counts).map(([k, v]) => <tr key={k}><td className="py-1">{v.label}</td>
              <td className="w-24"><input className="input text-right" value={v.qty} onChange={(e) => setCounts({ ...counts, [k]: { ...v, qty: Number(e.target.value) || 0 } })} /></td>
              <td><button className="btn-ghost btn-sm text-rose-600" onClick={() => { const c = { ...counts }; delete c[k]; setCounts(c); }}><Trash2 size={13} /></button></td></tr>)}</tbody></table>}
          <p className="mt-2 text-xs text-slate-500">Al aplicar, la existencia de cada producto contado en la bodega se iguala a lo contado y se contabiliza la diferencia.</p>
          {can("stock.write") && <button className="btn-primary mt-3" disabled={!wh || !Object.keys(counts).length || submit.isPending} onClick={() => submit.mutate(undefined)}>Aplicar conteo</button>}
        </div>}
      </div>
      {view && <ProductDetail id={view} onClose={() => setView(null)} />}
    </div>
  );
}

export function BarcodeLabels() {
  const q = useProducts();
  const [sp] = useSearchParams();
  const [sel, setSel] = useState<Record<number, number>>({});
  const items = (q.data || []).filter((p) => p.barcode && p.kind !== "service");
  useEffect(() => { const id = Number(sp.get("id")); if (id) setSel({ [id]: 12 }); }, [sp]);
  const labels = Object.entries(sel).flatMap(([id, n]) => Array.from({ length: n }, () => items.find((p) => p.id === Number(id))).filter(Boolean)) as any[];
  return (
    <div className="p-6">
      <div className="mb-4 flex flex-wrap items-end gap-3 print:hidden">
        <h1 className="mr-auto text-xl font-semibold">Etiquetas de código de barras</h1>
        <button className="btn-primary" onClick={() => window.print()}><Printer size={15} /> Imprimir</button>
      </div>
      <div className="mb-4 max-h-64 overflow-y-auto rounded border border-slate-200 p-2 print:hidden">{items.map((p) => <div key={p.id} className="flex items-center gap-2 py-0.5 text-sm">
        <input type="number" min={0} className="input w-20" value={sel[p.id] || 0} onChange={(e) => setSel({ ...sel, [p.id]: Number(e.target.value) })} /> {p.code} · {p.name}</div>)}</div>
      <div className="grid grid-cols-3 gap-2 bg-white text-black">{labels.map((p, i) => <div key={i} className="flex flex-col items-center border border-dashed border-slate-300 p-2 text-center text-[10px]">
        <span className="line-clamp-1 font-semibold">{p.name}</span><BarcodeSvg code={p.barcode} height={34} module={1.1} /><span className="font-bold">C$ {num(p.sale_price)}</span></div>)}</div>
    </div>
  );
}

// ------------------------------------------------------------------ logística
export function Logistics() {
  const { can } = useAuth();
  const [tab, setTab] = useState("pending");
  const sum = useQuery({ queryKey: ["logistics-summary"], queryFn: () => api.get<any>("/logistics/summary") });
  const pend = useQuery({ queryKey: ["pickings", "pending"], queryFn: () => api.get<any[]>("/pickings", { kind: "out", shipping_state: "pending" }) });
  const failed = useQuery({ queryKey: ["pickings", "failed"], queryFn: () => api.get<any[]>("/pickings", { kind: "out", shipping_state: "failed" }) });
  const routes = useQuery({ queryKey: ["routes"], queryFn: () => api.get<any[]>("/routes") });
  const vehicles = useQuery({ queryKey: ["vehicles"], queryFn: () => api.get<any[]>("/vehicles") });
  const [sel, setSel] = useState<number[]>([]);
  const [newRoute, setNewRoute] = useState<any>(null);
  const [route, setRoute] = useState<number | null>(null);
  const [veh, setVeh] = useState<any>(null);
  const inv = ["routes", "pickings", "logistics-summary"];
  const create = useAction(() => api.post("/routes", { ...newRoute, vehicle_id: newRoute.vehicle_id || null, picking_ids: sel }), { ok: (r) => `Ruta ${r.number} planificada`, invalidate: inv, onDone: (r) => { setNewRoute(null); setSel([]); setRoute(r.id); } });
  const saveVeh = useAction(() => (veh.id ? api.put(`/vehicles/${veh.id}`, veh) : api.post("/vehicles", veh)), { ok: "Vehículo guardado", invalidate: ["vehicles"], onDone: () => setVeh(null) });
  const s = sum.data || {};
  const unassigned = [...(pend.data || []).filter((p) => !p.route_id), ...(failed.data || [])];
  return (
    <div>
      <PageHeader title="Logística" subtitle="Despachos por entregar, rutas de reparto y flota" icon={<Truck size={20} />}
        actions={can("logistics.write") && tab === "pending" && <button className="btn-primary" disabled={!sel.length} onClick={() => setNewRoute({ date: today(), vehicle_id: null, zone: "" })}><Route size={15} /> Crear ruta con {sel.length} despachos</button>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4"><Kpi label="Por asignar" value={s.pending ?? "—"} tone="amber" /><Kpi label="Planificados" value={s.planned ?? "—"} /><Kpi label="En ruta" value={s.in_route ?? "—"} tone="brand" /><Kpi label="Entregados" value={s.delivered ?? "—"} tone="emerald" /></div>
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "pending", label: "Despachos por asignar" }, { key: "routes", label: "Rutas" }, { key: "fleet", label: "Flota" }]} />
      {tab === "pending" && <DataTable rows={unassigned} empty="No hay despachos pendientes" columns={[
        { key: "sel", label: "", render: (p) => <input type="checkbox" checked={sel.includes(p.id)} onChange={(e) => setSel(e.target.checked ? [...sel, p.id] : sel.filter((x) => x !== p.id))} /> },
        { key: "number", label: "Despacho", render: (p) => <span className="font-mono text-xs">{p.number}</span> }, { key: "date", label: "Fecha", render: (p) => fdate(p.date) },
        { key: "origin_number", label: "Pedido" }, { key: "partner_name", label: "Cliente" }, { key: "address", label: "Dirección" },
        { key: "weight_kg", label: "Peso kg", align: "right", render: (p) => num(p.weight_kg) }, { key: "shipping_state", label: "Estado", render: (p) => <OpsBadge state={p.shipping_state} /> }]} />}
      {tab === "routes" && (routes.isLoading ? <Spinner /> : <DataTable rows={routes.data || []} onRowClick={(r) => setRoute(r.id)} columns={[
        { key: "number", label: "Ruta", render: (r) => <span className="font-mono text-xs">{r.number}</span> }, { key: "date", label: "Fecha", render: (r) => fdate(r.date) },
        { key: "vehicle", label: "Vehículo" }, { key: "driver_name", label: "Conductor" }, { key: "zone", label: "Zona" },
        { key: "stops", label: "Entregas", align: "right", render: (r) => `${r.delivered}/${r.stops}` }, { key: "weight_kg", label: "Carga kg", align: "right", render: (r) => `${num(r.weight_kg)}${r.capacity_kg ? ` / ${num(r.capacity_kg)}` : ""}` },
        { key: "state", label: "Estado", render: (r) => <OpsBadge state={r.state} /> }]} />)}
      {tab === "fleet" && <>
        {can("logistics.write") && <button className="btn-primary mb-3" onClick={() => setVeh({ plate: "", description: "", capacity_kg: 0, driver_name: "", active: true })}><Plus size={15} /> Nuevo vehículo</button>}
        <DataTable rows={vehicles.data || []} onRowClick={(v) => can("logistics.write") && setVeh(v)} columns={[{ key: "plate", label: "Placa" }, { key: "description", label: "Vehículo" }, { key: "driver_name", label: "Conductor habitual" },
          { key: "capacity_kg", label: "Capacidad kg", align: "right", render: (v) => num(v.capacity_kg) }, { key: "active", label: "Estado", render: (v) => <OpsBadge state={v.active ? "open" : "closed"} label={v.active ? "Activo" : "Inactivo"} /> }]} /></>}
      <Modal open={!!newRoute} onClose={() => setNewRoute(null)} title="Nueva ruta de entrega" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setNewRoute(null)}>Cancelar</button><button className="btn-primary" onClick={() => create.mutate(undefined)}>Crear</button></>}>
        {newRoute && <div className="space-y-3">
          <Field label="Fecha"><input type="date" className="input" value={newRoute.date} onChange={(e) => setNewRoute({ ...newRoute, date: e.target.value })} /></Field>
          <Field label="Vehículo"><select className="input" value={newRoute.vehicle_id || ""} onChange={(e) => setNewRoute({ ...newRoute, vehicle_id: Number(e.target.value) || null })}><option value="">—</option>{vehicles.data?.filter((v) => v.active).map((v) => <option key={v.id} value={v.id}>{v.plate} · {v.description}</option>)}</select></Field>
          <Field label="Conductor" hint="Vacío = conductor habitual del vehículo"><input className="input" value={newRoute.driver_name || ""} onChange={(e) => setNewRoute({ ...newRoute, driver_name: e.target.value })} /></Field>
          <Field label="Zona"><input className="input" value={newRoute.zone} onChange={(e) => setNewRoute({ ...newRoute, zone: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!veh} onClose={() => setVeh(null)} title="Vehículo" size="sm" footer={<><button className="btn-secondary" onClick={() => setVeh(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveVeh.mutate(undefined)}>Guardar</button></>}>
        {veh && <div className="space-y-3">
          <Field label="Placa"><input className="input" value={veh.plate} onChange={(e) => setVeh({ ...veh, plate: e.target.value })} /></Field>
          <Field label="Descripción"><input className="input" value={veh.description} onChange={(e) => setVeh({ ...veh, description: e.target.value })} /></Field>
          <Field label="Capacidad (kg)"><input className="input" value={veh.capacity_kg} onChange={(e) => setVeh({ ...veh, capacity_kg: e.target.value })} /></Field>
          <Field label="Conductor habitual"><input className="input" value={veh.driver_name || ""} onChange={(e) => setVeh({ ...veh, driver_name: e.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={veh.active} onChange={(e) => setVeh({ ...veh, active: e.target.checked })} /> Activo</label>
        </div>}
      </Modal>
      {route && <RouteModal id={route} onClose={() => setRoute(null)} />}
    </div>
  );
}

function RouteModal({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["routes", id], queryFn: () => api.get<any>(`/routes/${id}`) });
  const [conf, setConf] = useState<any>(null);
  const inv = ["routes", "pickings", "logistics-summary"];
  const start = useAction(() => api.post(`/routes/${id}/start`), { ok: "Ruta en tránsito", invalidate: inv });
  const cancel = useAction(() => api.post(`/routes/${id}/cancel`), { ok: "Ruta anulada", invalidate: inv, onDone: onClose });
  const deliver = useAction(() => api.post(`/deliveries/${conf.id}/confirm`, conf), { ok: "Entrega registrada", invalidate: inv, onDone: () => setConf(null) });
  const r = q.data;
  return (
    <Modal open onClose={onClose} title={r ? `Ruta ${r.number}` : "Ruta"} size="lg"
      footer={r && can("logistics.write") && <>{r.state === "planned" && <><button className="btn-secondary mr-auto" onClick={() => cancel.mutate(undefined)}>Anular</button><button className="btn-primary" onClick={() => start.mutate(undefined)}><Play size={15} /> Iniciar ruta</button></>}<button className="btn-secondary" onClick={() => window.print()}><Printer size={15} /> Hoja de ruta</button></>}>
      {!r ? <Spinner /> : <>
        <p className="mb-3 text-sm">{fdate(r.date)} · {r.vehicle || "Sin vehículo"} · {r.driver_name} · {r.zone} · <OpsBadge state={r.state} /></p>
        <table className="min-w-full text-sm"><thead><tr><th className="th">#</th><th className="th">Despacho</th><th className="th">Cliente</th><th className="th">Dirección</th><th className="th text-right">kg</th><th className="th">Estado</th><th className="th" /></tr></thead>
          <tbody>{r.pickings.map((p: any, i: number) => <tr key={p.id}><td className="td">{i + 1}</td><td className="td font-mono text-xs">{p.number}<br /><span className="text-slate-500">{p.origin_number}</span></td><td className="td">{p.partner_name}</td><td className="td text-xs">{p.address}</td>
            <td className="td num">{num(p.weight_kg)}</td><td className="td"><OpsBadge state={p.shipping_state} />{p.received_by && <p className="text-[11px] text-slate-500">Recibió: {p.received_by}</p>}</td>
            <td className="td">{r.state === "in_transit" && p.shipping_state === "in_route" && can("logistics.write") && <button className="btn-secondary btn-sm" onClick={() => setConf({ id: p.id, delivered: true, received_by: "", notes: "" })}>Confirmar</button>}</td></tr>)}</tbody></table>
      </>}
      <Modal open={!!conf} onClose={() => setConf(null)} title="Resultado de la entrega" size="sm" footer={<><button className="btn-secondary" onClick={() => setConf(null)}>Cancelar</button><button className="btn-primary" onClick={() => deliver.mutate(undefined)}>Registrar</button></>}>
        {conf && <div className="space-y-3">
          <div className="flex gap-3 text-sm"><label className="flex items-center gap-1.5"><input type="radio" checked={conf.delivered} onChange={() => setConf({ ...conf, delivered: true })} /> Entregado</label><label className="flex items-center gap-1.5"><input type="radio" checked={!conf.delivered} onChange={() => setConf({ ...conf, delivered: false })} /> No entregado</label></div>
          {conf.delivered && <Field label="Recibido por"><input className="input" value={conf.received_by} onChange={(e) => setConf({ ...conf, received_by: e.target.value })} /></Field>}
          <Field label="Observaciones"><input className="input" value={conf.notes} onChange={(e) => setConf({ ...conf, notes: e.target.value })} /></Field>
        </div>}
      </Modal>
    </Modal>
  );
}

// ------------------------------------------------------------------ producción
export function Production() {
  const { can } = useAuth();
  const [tab, setTab] = useState("orders");
  const products = useProducts();
  const whs = useWarehouses();
  const boms = useQuery({ queryKey: ["boms"], queryFn: () => api.get<any[]>("/boms") });
  const mos = useQuery({ queryKey: ["mos"], queryFn: () => api.get<any[]>("/production-orders") });
  const [bom, setBom] = useState<any>(null);
  const [mo, setMo] = useState<any>(null);
  const [view, setView] = useState<number | null>(null);
  const detail = useQuery({ queryKey: ["mos", view], queryFn: () => api.get<any>(`/production-orders/${view}`), enabled: !!view });
  const inv = ["boms", "mos", "products"];
  const saveBom = useAction(() => (bom.id ? api.put(`/boms/${bom.id}`, bom) : api.post("/boms", bom)), { ok: "Lista de materiales guardada", invalidate: inv, onDone: () => setBom(null) });
  const createMo = useAction((produce: boolean) => api.post("/production-orders", { ...mo, produce, warehouse_id: mo.warehouse_id || null, lot_name: mo.lot_name || null, expiry_date: mo.expiry_date || null }),
    { ok: (r) => r.state === "done" ? `${r.number} producida: costo unitario C$ ${num(r.unit_cost)}` : `${r.number} creada`, invalidate: inv, onDone: () => setMo(null) });
  const produce = useAction((id: number) => api.post(`/production-orders/${id}/produce`), { ok: (r) => `Producción registrada a C$ ${num(r.unit_cost)} por unidad`, invalidate: inv });
  const cancel = useAction((id: number) => api.post(`/production-orders/${id}/cancel`), { ok: "Orden anulada", invalidate: inv, onDone: () => setView(null) });
  const stockable = (products.data || []).filter((p) => p.kind !== "service");
  return (
    <div>
      <PageHeader title="Producción" subtitle="Listas de materiales y órdenes de fabricación con costeo y asiento automático" icon={<Factory size={20} />}
        actions={can("production.write") && <>
          <button className="btn-secondary" onClick={() => setBom({ product_id: null, quantity: 1, labor_cost: 0, components: [{ product_id: null, quantity: 1 }] })}><Plus size={15} /> Lista de materiales</button>
          <button className="btn-primary" disabled={!boms.data?.length} onClick={() => setMo({ bom_id: boms.data?.[0]?.id, quantity: 1, date: today() })}><Plus size={15} /> Orden de producción</button></>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "orders", label: "Órdenes de producción" }, { key: "boms", label: "Listas de materiales" }]} />
      {tab === "orders" && (mos.isLoading ? <Spinner /> : <DataTable rows={mos.data || []} onRowClick={(o) => setView(o.id)} columns={[
        { key: "number", label: "Orden", render: (o) => <span className="font-mono text-xs">{o.number}</span> }, { key: "date", label: "Fecha", render: (o) => fdate(o.date) },
        { key: "product_name", label: "Producto" }, { key: "quantity", label: "Cantidad", align: "right", render: (o) => `${num(o.quantity)} ${o.uom}` }, { key: "warehouse", label: "Bodega" },
        { key: "total_cost", label: "Costo total", align: "right", render: (o) => o.state === "done" ? num(o.total_cost) : "" }, { key: "unit_cost", label: "Costo u.", align: "right", render: (o) => o.state === "done" ? num(o.unit_cost) : "" },
        { key: "state", label: "Estado", render: (o) => <OpsBadge state={o.state} label={o.state === "done" ? "Producida" : undefined} /> }]} />)}
      {tab === "boms" && (boms.isLoading ? <Spinner /> : <DataTable rows={boms.data || []} onRowClick={(b) => can("production.write") && setBom({ ...b, components: b.lines.map((l: any) => ({ product_id: l.product_id, quantity: l.required })) })} columns={[
        { key: "name", label: "Lista" }, { key: "product_name", label: "Producto" }, { key: "quantity", label: "Produce", align: "right", render: (b) => `${num(b.quantity)} ${b.uom}` },
        { key: "lines", label: "Componentes", render: (b) => b.lines.map((l: any) => `${num(l.required)} ${l.code}`).join(", ") },
        { key: "unit_cost_estimate", label: "Costo u. estimado", align: "right", render: (b) => num(b.unit_cost_estimate) }]} />)}
      <Modal open={!!bom} onClose={() => setBom(null)} title="Lista de materiales" size="lg" footer={<><button className="btn-secondary" onClick={() => setBom(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveBom.mutate(undefined)}>Guardar</button></>}>
        {bom && <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Producto terminado" className="sm:col-span-2"><SearchSelect items={stockable.filter((p) => p.kind === "product")} value={bom.product_id} label={prodLabel} onChange={(v) => setBom({ ...bom, product_id: v })} /></Field>
            <Field label="Cantidad que produce"><input className="input text-right" value={bom.quantity} onChange={(e) => setBom({ ...bom, quantity: e.target.value })} /></Field>
            <Field label="Nombre"><input className="input" value={bom.name || ""} onChange={(e) => setBom({ ...bom, name: e.target.value })} /></Field>
            <Field label="Mano de obra y CIF por lote C$"><input className="input text-right" value={bom.labor_cost} onChange={(e) => setBom({ ...bom, labor_cost: e.target.value })} /></Field>
          </div>
          <h4 className="text-sm font-semibold">Componentes</h4>
          {bom.components.map((c: any, i: number) => <div key={i} className="flex gap-2"><div className="flex-1"><SearchSelect items={stockable} value={c.product_id} label={prodLabel} onChange={(v) => setBom({ ...bom, components: bom.components.map((x: any, j: number) => (j === i ? { ...x, product_id: v } : x)) })} /></div>
            <input className="input w-28 text-right" value={c.quantity} onChange={(e) => setBom({ ...bom, components: bom.components.map((x: any, j: number) => (j === i ? { ...x, quantity: e.target.value } : x)) })} />
            <button className="btn-ghost btn-sm text-rose-600" onClick={() => setBom({ ...bom, components: bom.components.filter((_: any, j: number) => j !== i) })}><Trash2 size={13} /></button></div>)}
          <button className="btn-ghost btn-sm" onClick={() => setBom({ ...bom, components: [...bom.components, { product_id: null, quantity: 1 }] })}><Plus size={13} /> Componente</button>
        </div>}
      </Modal>
      <Modal open={!!mo} onClose={() => setMo(null)} title="Orden de producción" size="md"
        footer={<><button className="btn-secondary" onClick={() => setMo(null)}>Cancelar</button><button className="btn-secondary" onClick={() => createMo.mutate(false)}>Guardar borrador</button><button className="btn-primary" onClick={() => createMo.mutate(true)}>Producir ahora</button></>}>
        {mo && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Lista de materiales" className="sm:col-span-2"><select className="input" value={mo.bom_id} onChange={(e) => setMo({ ...mo, bom_id: Number(e.target.value) })}>{boms.data?.map((b) => <option key={b.id} value={b.id}>{b.name} → {b.product_name}</option>)}</select></Field>
          <Field label="Cantidad a producir"><input className="input text-right" value={mo.quantity} onChange={(e) => setMo({ ...mo, quantity: e.target.value })} /></Field>
          <Field label="Fecha"><input type="date" className="input" value={mo.date} onChange={(e) => setMo({ ...mo, date: e.target.value })} /></Field>
          <Field label="Bodega"><select className="input" value={mo.warehouse_id || ""} onChange={(e) => setMo({ ...mo, warehouse_id: Number(e.target.value) || null })}><option value="">Bodega principal</option>{whs.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
          <Field label="Lote del producto (si aplica)"><input className="input" value={mo.lot_name || ""} onChange={(e) => setMo({ ...mo, lot_name: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!view} onClose={() => setView(null)} title={detail.data ? `${detail.data.number} · ${detail.data.product_name}` : "Orden"} size="lg"
        footer={detail.data?.state === "draft" && can("production.write") && <><button className="btn-secondary mr-auto" onClick={() => cancel.mutate(view!)}>Anular</button><button className="btn-primary" onClick={() => produce.mutate(view!)}><Factory size={15} /> Producir</button></>}>
        {!detail.data ? <Spinner /> : <>
          <p className="mb-3 text-sm">{num(detail.data.quantity)} {detail.data.uom} · {fdate(detail.data.date)} · {detail.data.warehouse} · <OpsBadge state={detail.data.state} label={detail.data.state === "done" ? "Producida" : undefined} /></p>
          <table className="min-w-full text-sm"><thead><tr><th className="th">Componente</th><th className="th text-right">Requerido</th><th className="th text-right">Disponible</th><th className="th text-right">Costo est.</th></tr></thead>
            <tbody>{detail.data.requirements.map((r: any) => <tr key={r.product_id}><td className="td">{r.code} · {r.name}</td><td className="td num">{num(r.required)}</td><td className={`td num ${r.short && detail.data.state === "draft" ? "text-rose-600 font-semibold" : ""}`}>{num(r.available)}</td><td className="td num">{num(r.cost)}</td></tr>)}</tbody></table>
          {detail.data.state === "done" && <div className="mt-3 grid grid-cols-3 gap-3 text-sm"><div>Materiales: <b>{money(detail.data.material_cost)}</b></div><div>Mano de obra/CIF: <b>{money(detail.data.labor_cost)}</b></div><div>Costo unitario: <b>{money(detail.data.unit_cost)}</b></div></div>}
          {detail.data.entry_id && <Link className="mt-2 inline-block text-xs text-brand-600 hover:underline" to={`/asientos/${detail.data.entry_id}`}>Ver asiento contable →</Link>}
        </>}
      </Modal>
    </div>
  );
}
