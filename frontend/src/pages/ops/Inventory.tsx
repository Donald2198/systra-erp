import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, Barcode, Boxes, ClipboardCheck, Download, PackagePlus, Plus, Truck, Upload, Warehouse as WhIcon } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fdate, money, num, today } from "../../lib/format";
import { accLabel, useAccounts, useAction, usePartners, useTaxes } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import { DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, Tabs } from "../../components/ui";
import { BarcodeSvg, OpsBadge, Product, prodLabel, useProducts, useWarehouses } from "./common";

const EMPTY = { code: "", name: "", barcode: "", kind: "product", category: "", uom: "Unidad", sale_price: "0", purchase_price: "0",
  sale_tax_codes: ["IVA-15"], purchase_tax_codes: ["IVA-15-C"], tracking: "none", use_expiry: false, min_stock: "0", reorder_qty: "0",
  weight_kg: "0", active: true, supplier_id: null, income_account_id: null, expense_account_id: null, inventory_account_id: null, cogs_account_id: null };

export function ProductForm({ value, onClose }: { value: any; onClose: () => void }) {
  const [p, setP] = useState<any>({ ...EMPTY, ...value });
  const taxes = useTaxes();
  const accounts = useAccounts();
  const suppliers = usePartners("supplier");
  const postable = (accounts.data || []).filter((a) => !a.is_group && a.active);
  const vat = (scope: string) => (taxes.data || []).filter((t: any) => !t.is_withholding && (t.scope === scope || t.scope === "both"));
  const save = useAction((d: any) => (d.id ? api.put(`/products/${d.id}`, d) : api.post("/products", d)), { ok: "Producto guardado", invalidate: ["products", "product"], onDone: onClose });
  const set = (k: string, v: any) => setP({ ...p, [k]: v });
  return (
    <Modal open onClose={onClose} title={p.id ? `Editar ${p.code}` : "Nuevo producto"} size="xl"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate({ ...p, supplier_id: p.supplier_id || null })}>Guardar</button></>}>
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label="Código" hint="Vacío = automático"><input className="input" value={p.code} onChange={(e) => set("code", e.target.value)} /></Field>
        <Field label="Nombre" className="sm:col-span-3"><input className="input" value={p.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Tipo"><select className="input" value={p.kind} onChange={(e) => set("kind", e.target.value)}>
          <option value="product">Almacenable (con kardex)</option><option value="consumable">Consumible</option><option value="service">Servicio</option></select></Field>
        <Field label="Categoría"><input className="input" value={p.category || ""} onChange={(e) => set("category", e.target.value)} /></Field>
        <Field label="Unidad de medida"><input className="input" value={p.uom} onChange={(e) => set("uom", e.target.value)} /></Field>
        <Field label="Código de barras" hint="Vacío: puede generarse un EAN-13 interno"><input className="input font-mono" value={p.barcode || ""} onChange={(e) => set("barcode", e.target.value)} /></Field>
        <Field label="Precio de venta C$"><input className="input text-right" value={p.sale_price} onChange={(e) => set("sale_price", e.target.value)} /></Field>
        <Field label="Costo de compra de referencia"><input className="input text-right" value={p.purchase_price} onChange={(e) => set("purchase_price", e.target.value)} /></Field>
        <Field label="IVA en ventas"><select className="input" value={p.sale_tax_codes[0] || ""} onChange={(e) => set("sale_tax_codes", e.target.value ? [e.target.value] : [])}>
          <option value="">Sin impuesto</option>{vat("sale").map((t: any) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></Field>
        <Field label="IVA en compras"><select className="input" value={p.purchase_tax_codes[0] || ""} onChange={(e) => set("purchase_tax_codes", e.target.value ? [e.target.value] : [])}>
          <option value="">Sin impuesto</option>{vat("purchase").map((t: any) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></Field>
        {p.kind === "product" && <>
          <Field label="Control por lote"><select className="input" value={p.tracking} onChange={(e) => set("tracking", e.target.value)}><option value="none">Sin lote</option><option value="lot">Por lote</option></select></Field>
          <Field label="Fecha de vencimiento"><label className="flex items-center gap-2 pt-2 text-sm"><input type="checkbox" disabled={p.tracking !== "lot"} checked={p.use_expiry} onChange={(e) => set("use_expiry", e.target.checked)} /> Exigir vencimiento por lote</label></Field>
          <Field label="Existencia mínima"><input className="input text-right" value={p.min_stock} onChange={(e) => set("min_stock", e.target.value)} /></Field>
          <Field label="Cantidad a reponer"><input className="input text-right" value={p.reorder_qty} onChange={(e) => set("reorder_qty", e.target.value)} /></Field>
          <Field label="Peso (kg)"><input className="input text-right" value={p.weight_kg} onChange={(e) => set("weight_kg", e.target.value)} /></Field>
        </>}
        <Field label="Proveedor habitual" className="sm:col-span-2"><SearchSelect items={suppliers.data || []} value={p.supplier_id} label={(s) => s.name} onChange={(v) => set("supplier_id", v)} /></Field>
        <Field label="Activo"><label className="flex items-center gap-2 pt-2 text-sm"><input type="checkbox" checked={p.active} onChange={(e) => set("active", e.target.checked)} /> Disponible para operar</label></Field>
      </div>
      <details className="mt-4 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
        <summary className="cursor-pointer font-medium">Cuentas contables (opcional: vacío usa las de la empresa)</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label="Ingreso por ventas"><SearchSelect items={postable.filter((a) => a.account_class === "income")} value={p.income_account_id} label={accLabel} onChange={(v) => set("income_account_id", v)} /></Field>
          <Field label="Gasto (servicios / consumibles comprados)"><SearchSelect items={postable.filter((a) => a.account_class === "expense")} value={p.expense_account_id} label={accLabel} onChange={(v) => set("expense_account_id", v)} /></Field>
          <Field label="Inventario"><SearchSelect items={postable.filter((a) => a.account_type === "asset_inventory")} value={p.inventory_account_id} label={accLabel} onChange={(v) => set("inventory_account_id", v)} /></Field>
          <Field label="Costo de ventas"><SearchSelect items={postable.filter((a) => a.account_class === "expense")} value={p.cogs_account_id} label={accLabel} onChange={(v) => set("cogs_account_id", v)} /></Field>
        </div>
      </details>
    </Modal>
  );
}

export function ProductDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const [range, setRange] = useState({ date_from: "", date_to: "", warehouse_id: "" });
  const [edit, setEdit] = useState<any>(null);
  const q = useQuery({ queryKey: ["product", id], queryFn: () => api.get<any>(`/products/${id}`) });
  const k = useQuery({ queryKey: ["kardex", id, range], queryFn: () => api.get<any>(`/kardex/${id}`, range), enabled: q.data?.kind === "product" });
  const whs = useWarehouses();
  const bc = useAction(() => api.post(`/products/${id}/barcode`), { ok: "Código de barras asignado", invalidate: ["product", "products"] });
  const p = q.data;
  return (
    <Modal open onClose={onClose} title={p ? `${p.code} · ${p.name}` : "Producto"} size="xl"
      footer={p && can("products.write") ? <button className="btn-secondary" onClick={() => setEdit(p)}>Editar producto</button> : undefined}>
      {!p ? <Spinner /> : <>
        <div className="grid gap-3 sm:grid-cols-4">
          <Kpi label="Existencia" value={`${num(p.qty_on_hand)} ${p.uom}`} sub={p.low ? "Bajo el mínimo" : undefined} tone={p.low ? "rose" : "brand"} />
          <Kpi label="Costo promedio" value={money(p.avg_cost)} />
          <Kpi label="Valor en inventario" value={money(p.stock_value)} tone="emerald" />
          <div className="card flex flex-col items-center justify-center gap-2 p-3">
            {p.barcode ? <BarcodeSvg code={p.barcode} height={40} module={1.3} /> : can("products.write") ? <button className="btn-secondary btn-sm" onClick={() => bc.mutate(undefined)}><Barcode size={14} /> Generar código</button> : <span className="text-xs text-slate-400">Sin código de barras</span>}
          </div>
        </div>
        {p.stock?.length > 0 && <div className="mt-4"><h4 className="mb-2 text-sm font-semibold">Existencias por bodega{p.tracking === "lot" ? " y lote" : ""}</h4>
          <div className="flex flex-wrap gap-2">{p.stock.map((s: any, i: number) => <div key={i} className="rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-slate-800">
            <b>{s.warehouse_code}</b>{s.lot && <> · lote <span className="font-mono">{s.lot}</span>{s.expiry_date && <span className="text-xs text-slate-500"> (vence {fdate(s.expiry_date)})</span>}</>}: <span className="tabular-nums">{num(s.quantity)}</span></div>)}</div></div>}
        {p.kind === "product" && <div className="mt-4">
          <div className="mb-2 flex flex-wrap items-end gap-2">
            <h4 className="mr-auto text-sm font-semibold">Kardex · {k.data?.method}</h4>
            <input type="date" className="input w-40" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} />
            <input type="date" className="input w-40" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} />
            <select className="input w-44" value={range.warehouse_id} onChange={(e) => setRange({ ...range, warehouse_id: e.target.value })}><option value="">Todas las bodegas</option>{whs.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
            <button className="btn-secondary" onClick={() => api.download(`/kardex/${id}`, { ...range, format: "xlsx" }).catch(toast.error)}><Download size={15} /> Excel</button>
          </div>
          {k.isLoading ? <Spinner /> : k.data && <div className="max-h-96 overflow-auto rounded-lg border border-slate-200 dark:border-slate-800">
            <table className="min-w-full text-xs"><thead className="sticky top-0"><tr><th className="th">Fecha</th><th className="th">Referencia</th><th className="th">Movimiento</th><th className="th">Bod.</th><th className="th">Lote</th>
              <th className="th text-right">Entrada</th><th className="th text-right">Salida</th><th className="th text-right">Costo u.</th><th className="th text-right">Valor</th><th className="th text-right">Saldo</th><th className="th text-right">Promedio</th><th className="th text-right">Saldo C$</th></tr></thead>
              <tbody>
                <tr className="bg-slate-50 dark:bg-slate-900"><td className="td" colSpan={9}>Saldo inicial</td><td className="td num">{num(k.data.opening_qty)}</td><td className="td" /><td className="td num">{num(k.data.opening_value)}</td></tr>
                {k.data.rows.map((r: any) => <tr key={r.id}><td className="td">{fdate(r.date)}</td><td className="td font-mono">{r.entry_id ? <Link className="text-brand-600 hover:underline" to={`/asientos/${r.entry_id}`}>{r.reference}</Link> : r.reference}</td>
                  <td className="td">{r.type_label}</td><td className="td">{r.warehouse}</td><td className="td font-mono">{r.lot}</td>
                  <td className="td num text-emerald-700">{Number(r.qty_in) ? num(r.qty_in) : ""}</td><td className="td num text-rose-700">{Number(r.qty_out) ? num(r.qty_out) : ""}</td>
                  <td className="td num">{num(r.unit_cost)}</td><td className="td num">{num(Number(r.value_in) || -Number(r.value_out))}</td>
                  <td className="td num font-medium">{num(r.balance_qty)}</td><td className="td num">{num(r.avg_cost)}</td><td className="td num font-medium">{num(r.balance_value)}</td></tr>)}
              </tbody></table></div>}
        </div>}
      </>}
      {edit && <ProductForm value={edit} onClose={() => { setEdit(null); q.refetch(); }} />}
    </Modal>
  );
}

export function Products() {
  const { can } = useAuth();
  const toast = useToast();
  const [filter, setFilter] = useState({ kind: "", low: false });
  const q = useProducts({ kind: filter.kind || undefined, low: filter.low || undefined, active: "" });
  const [edit, setEdit] = useState<any>(null);
  const [view, setView] = useState<number | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const imp = useAction((f: File) => { const fd = new FormData(); fd.append("file", f); return api.upload("/products/import", fd); },
    { ok: (r) => `Importación: ${r.created} nuevos, ${r.updated} actualizados${r.errors.length ? `, ${r.errors.length} con error` : ""}`, invalidate: ["products"] });
  const rows = q.data || [];
  const value = rows.reduce((s, p) => s + Number(p.stock_value || 0), 0);
  return (
    <div>
      <PageHeader title="Productos" subtitle="Catálogo de productos y servicios con existencias y costo promedio" icon={<Boxes size={20} />}
        actions={<>
          <button className="btn-secondary" onClick={() => api.download("/products", { format: "xlsx" }).catch(toast.error)}><Download size={15} /> Exportar</button>
          {can("products.write") && <><button className="btn-secondary" onClick={() => file.current?.click()}><Upload size={15} /> Importar Excel</button>
            <input ref={file} type="file" accept=".xlsx" hidden onChange={(e) => e.target.files?.[0] && imp.mutate(e.target.files[0])} />
            <button className="btn-primary" onClick={() => setEdit({})}><Plus size={15} /> Nuevo producto</button></>}
        </>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Kpi label="Productos" value={rows.length} />
        <Kpi label="Valor del inventario" value={money(value)} tone="emerald" />
        <Kpi label="Bajo el mínimo" value={rows.filter((p) => p.low).length} tone="rose" />
      </div>
      {q.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(p) => setView(p.id)} rowClass={(p) => (p.active ? "" : "opacity-50")}
        toolbar={<div className="flex gap-2"><select className="input w-40" value={filter.kind} onChange={(e) => setFilter({ ...filter, kind: e.target.value })}><option value="">Todos los tipos</option><option value="product">Almacenables</option><option value="consumable">Consumibles</option><option value="service">Servicios</option></select>
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={filter.low} onChange={(e) => setFilter({ ...filter, low: e.target.checked })} /> Bajo mínimo</label></div>}
        columns={[
          { key: "code", label: "Código", render: (p) => <span className="font-mono text-xs">{p.code}</span> }, { key: "name", label: "Producto" },
          { key: "category", label: "Categoría" }, { key: "kind_label", label: "Tipo" },
          { key: "barcode", label: "Cód. barras", render: (p) => <span className="font-mono text-xs">{p.barcode}</span> },
          { key: "sale_price", label: "Precio", align: "right", render: (p) => num(p.sale_price) },
          { key: "qty_on_hand", label: "Existencia", align: "right", render: (p) => p.kind === "product" ? <span className={p.low ? "font-semibold text-rose-600" : ""}>{num(p.qty_on_hand)} {p.uom}</span> : "—" },
          { key: "avg_cost", label: "Costo prom.", align: "right", render: (p) => p.kind === "product" ? num(p.avg_cost) : "" },
          { key: "stock_value", label: "Valor C$", align: "right", render: (p) => p.kind === "product" ? num(p.stock_value) : "" },
        ]} />}
      {edit && <ProductForm value={edit} onClose={() => setEdit(null)} />}
      {view && <ProductDetail id={view} onClose={() => setView(null)} />}
    </div>
  );
}

type Item = { product_id: number | null; quantity: string; unit_cost?: string; lot_name?: string; expiry_date?: string; counted_qty?: string };

function ItemsEditor({ items, setItems, mode, products }: { items: Item[]; setItems: (i: Item[]) => void; mode: "initial" | "adjust" | "transfer"; products: Product[] }) {
  const set = (i: number, p: Partial<Item>) => setItems(items.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const byId = Object.fromEntries(products.map((p) => [p.id, p]));
  return (
    <div className="space-y-2">
      {items.map((it, i) => {
        const p = it.product_id ? byId[it.product_id] : null;
        return <div key={i} className="grid gap-2 rounded-lg border border-slate-200 p-2 sm:grid-cols-12 dark:border-slate-800">
          <div className="sm:col-span-5"><SearchSelect items={products.filter((x) => x.kind === "product")} value={it.product_id} label={prodLabel} onChange={(v) => set(i, { product_id: v })} /></div>
          {mode === "adjust" ? <input className="input text-right sm:col-span-2" placeholder="Contado" value={it.counted_qty || ""} onChange={(e) => set(i, { counted_qty: e.target.value })} />
            : <input className="input text-right sm:col-span-2" placeholder="Cantidad" value={it.quantity} onChange={(e) => set(i, { quantity: e.target.value })} />}
          {mode === "initial" && <input className="input text-right sm:col-span-2" placeholder="Costo unitario" value={it.unit_cost || ""} onChange={(e) => set(i, { unit_cost: e.target.value })} />}
          {p?.tracking === "lot" && mode !== "transfer" && <><input className="input sm:col-span-2" placeholder="Lote" value={it.lot_name || ""} onChange={(e) => set(i, { lot_name: e.target.value })} />
            {p.use_expiry && <input type="date" className="input sm:col-span-2" value={it.expiry_date || ""} onChange={(e) => set(i, { expiry_date: e.target.value })} />}</>}
          {mode === "adjust" && p && <span className="self-center text-xs text-slate-500 sm:col-span-2">Sistema: {num(p.qty_on_hand)} (todas las bodegas)</span>}
          <button className="btn-ghost btn-sm text-rose-600 sm:col-span-1" onClick={() => setItems(items.filter((_, j) => j !== i))}>Quitar</button>
        </div>;
      })}
      <button className="btn-ghost btn-sm" onClick={() => setItems([...items, { product_id: null, quantity: "" }])}><Plus size={13} /> Agregar producto</button>
    </div>
  );
}

function StockOperation({ mode, onClose }: { mode: "initial" | "adjust" | "transfer"; onClose: () => void }) {
  const whs = useWarehouses();
  const products = useProducts();
  const accounts = useAccounts();
  const [h, setH] = useState<any>({ warehouse_id: null, to_warehouse_id: null, date: today(), reason: "", counterpart_account_id: null });
  const [items, setItems] = useState<Item[]>([{ product_id: null, quantity: "" }]);
  const clean = items.filter((i) => i.product_id);
  const run = useAction(() => {
    if (mode === "transfer") return api.post("/stock/transfer", { from_warehouse_id: h.warehouse_id, to_warehouse_id: h.to_warehouse_id, date: h.date, items: clean.map((i) => ({ product_id: i.product_id, quantity: Number(i.quantity) })) });
    if (mode === "adjust") return api.post("/stock/adjust", { warehouse_id: h.warehouse_id, date: h.date, reason: h.reason, counterpart_account_id: h.counterpart_account_id,
      items: clean.map((i) => ({ product_id: i.product_id, counted_qty: Number(i.counted_qty || 0), lot_name: i.lot_name || null, expiry_date: i.expiry_date || null })) });
    return api.post("/stock/initial", { warehouse_id: h.warehouse_id, date: h.date, counterpart_account_id: h.counterpart_account_id,
      items: clean.map((i) => ({ product_id: i.product_id, quantity: Number(i.quantity), unit_cost: Number(i.unit_cost || 0), lot_name: i.lot_name || null, expiry_date: i.expiry_date || null })) });
  }, { ok: (r) => `${r.reference}: ${r.moves} movimientos${r.entry_id ? " y su asiento contable" : ""}`, invalidate: ["products", "stock", "warehouses", "valuation", "moves"], onDone: onClose });
  const titles = { initial: "Inventario inicial", adjust: "Ajuste por conteo físico", transfer: "Traslado entre bodegas" };
  const postable = (accounts.data || []).filter((a) => !a.is_group && a.active);
  return (
    <Modal open onClose={onClose} title={titles[mode]} size="xl"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={run.isPending || !h.warehouse_id || !clean.length} onClick={() => run.mutate(undefined)}>Registrar</button></>}>
      <div className="mb-3 grid gap-3 sm:grid-cols-3">
        <Field label={mode === "transfer" ? "Bodega de origen" : "Bodega"}><select className="input" value={h.warehouse_id || ""} onChange={(e) => setH({ ...h, warehouse_id: Number(e.target.value) || null })}><option value="">Seleccione…</option>{whs.data?.filter((w) => w.active).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
        {mode === "transfer" && <Field label="Bodega de destino"><select className="input" value={h.to_warehouse_id || ""} onChange={(e) => setH({ ...h, to_warehouse_id: Number(e.target.value) || null })}><option value="">Seleccione…</option>{whs.data?.filter((w) => w.active).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>}
        <Field label="Fecha"><input type="date" className="input" value={h.date} onChange={(e) => setH({ ...h, date: e.target.value })} /></Field>
        {mode === "adjust" && <Field label="Motivo"><input className="input" value={h.reason} onChange={(e) => setH({ ...h, reason: e.target.value })} /></Field>}
        {mode !== "transfer" && <Field label={mode === "initial" ? "Contrapartida contable" : "Contrapartida (opcional)"} className="sm:col-span-3"
          hint={mode === "initial" ? "Vacío = solo kardex (el saldo ya está en el asiento de apertura). Con cuenta: asiento Inventario / contrapartida." : "Vacío = Pérdida por ajustes (faltantes) u Otros ingresos (sobrantes)"}>
          <SearchSelect items={postable} value={h.counterpart_account_id} label={accLabel} onChange={(v) => setH({ ...h, counterpart_account_id: v })} /></Field>}
      </div>
      <ItemsEditor items={items} setItems={setItems} mode={mode} products={products.data || []} />
      {mode === "transfer" && <p className="mt-2 text-xs text-slate-500">Los productos con lote salen por FEFO (primero en vencer). El traslado no genera asiento: el inventario sigue en la misma cuenta.</p>}
    </Modal>
  );
}

export function Stock() {
  const { can } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useState("stock");
  const [wh, setWh] = useState("");
  const [asOf, setAsOf] = useState("");
  const [op, setOp] = useState<"initial" | "adjust" | "transfer" | null>(null);
  const whs = useWarehouses();
  const stock = useQuery({ queryKey: ["stock", wh], queryFn: () => api.get<any[]>("/stock", { warehouse_id: wh }), enabled: tab === "stock" });
  const val = useQuery({ queryKey: ["valuation", asOf, wh], queryFn: () => api.get<any>("/stock/valuation", { as_of: asOf, warehouse_id: wh }), enabled: tab === "valuation" });
  const alerts = useQuery({ queryKey: ["stock-alerts"], queryFn: () => api.get<any>("/stock/alerts"), enabled: tab === "alerts" });
  const [view, setView] = useState<number | null>(null);
  return (
    <div>
      <PageHeader title="Existencias y valoración" subtitle="Inventario perpetuo por bodega y lote, integrado a la contabilidad" icon={<WhIcon size={20} />}
        actions={can("stock.write") && <>
          <button className="btn-secondary" onClick={() => setOp("initial")}><PackagePlus size={15} /> Inventario inicial</button>
          <button className="btn-secondary" onClick={() => setOp("transfer")}><ArrowLeftRight size={15} /> Traslado</button>
          <button className="btn-primary" onClick={() => setOp("adjust")}><ClipboardCheck size={15} /> Ajuste por conteo</button></>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "stock", label: "Existencias" }, { key: "valuation", label: "Valoración y conciliación" }, { key: "alerts", label: "Alertas" }]} />
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-56" value={wh} onChange={(e) => setWh(e.target.value)}><option value="">Todas las bodegas</option>{whs.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
        {tab === "valuation" && <><input type="date" className="input w-44" value={asOf} onChange={(e) => setAsOf(e.target.value)} title="Al (vacío = hoy)" />
          <button className="btn-secondary" onClick={() => api.download("/stock/valuation", { as_of: asOf, warehouse_id: wh, format: "xlsx" }).catch(toast.error)}><Download size={15} /> Excel</button></>}
      </div>
      {tab === "stock" && (stock.isLoading ? <Spinner /> : <DataTable rows={stock.data || []} onRowClick={(r) => setView(r.product_id)} columns={[
        { key: "code", label: "Código", render: (r) => <span className="font-mono text-xs">{r.code}</span> }, { key: "name", label: "Producto" },
        { key: "warehouse", label: "Bodega" }, { key: "lot", label: "Lote", render: (r) => <span className="font-mono text-xs">{r.lot}</span> },
        { key: "expiry_date", label: "Vence", render: (r) => fdate(r.expiry_date) },
        { key: "quantity", label: "Cantidad", align: "right", render: (r) => `${num(r.quantity)} ${r.uom}` },
        { key: "avg_cost", label: "Costo prom.", align: "right", render: (r) => num(r.avg_cost) }, { key: "value", label: "Valor C$", align: "right", render: (r) => num(r.value) }]} />)}
      {tab === "valuation" && (val.isLoading ? <Spinner /> : val.data && <>
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <Kpi label="Valor según kardex" value={money(val.data.total_value)} tone="emerald" />
          {val.data.gl_balance !== null && <Kpi label="Saldo contable de inventarios" value={money(val.data.gl_balance)} />}
          {val.data.difference !== null && <Kpi label="Diferencia" value={money(val.data.difference)} tone={Math.abs(Number(val.data.difference)) < 1 ? "emerald" : "rose"}
            sub={Math.abs(Number(val.data.difference)) < 1 ? "Kardex conciliado con contabilidad" : "Revise movimientos registrados fuera del módulo"} />}
        </div>
        <DataTable rows={val.data.rows} onRowClick={(r) => setView(r.product_id)} columns={[
          { key: "code", label: "Código", render: (r) => <span className="font-mono text-xs">{r.code}</span> }, { key: "name", label: "Producto" }, { key: "category", label: "Categoría" },
          { key: "quantity", label: "Existencia", align: "right", render: (r) => <span className={r.low ? "text-rose-600 font-semibold" : ""}>{num(r.quantity)} {r.uom}</span> },
          { key: "avg_cost", label: "Costo prom.", align: "right", render: (r) => num(r.avg_cost) }, { key: "value", label: "Valor C$", align: "right", render: (r) => num(r.value) }]} />
      </>)}
      {tab === "alerts" && (alerts.isLoading ? <Spinner /> : alerts.data && <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-4"><h3 className="mb-2 font-semibold">Bajo existencia mínima</h3>
          {alerts.data.low_stock.length ? <table className="min-w-full text-sm"><tbody>{alerts.data.low_stock.map((p: any) => <tr key={p.id} className="cursor-pointer" onClick={() => setView(p.id)}>
            <td className="py-1 font-mono text-xs">{p.code}</td><td>{p.name}</td><td className="num text-rose-600">{num(p.qty_on_hand)}</td><td className="num text-xs text-slate-500">mín. {num(p.min_stock)}</td></tr>)}</tbody></table>
            : <p className="text-sm text-slate-500">Todos los productos están sobre su mínimo.</p>}
          <Link to="/compras/reabastecer" className="mt-3 inline-block text-xs text-brand-600 hover:underline">Ver sugerencia de compra →</Link></div>
        <div className="card p-4"><h3 className="mb-2 font-semibold">Lotes por vencer (60 días)</h3>
          {alerts.data.expiring.length ? <table className="min-w-full text-sm"><tbody>{alerts.data.expiring.map((l: any) => <tr key={l.lot_id}>
            <td className="py-1 font-mono text-xs">{l.lot}</td><td>{l.name}</td><td>{fdate(l.expiry_date)}</td><td><OpsBadge state={l.expired ? "expired" : "soon"} label={l.expired ? "Vencido" : `${l.days_left} días`} /></td><td className="num">{num(l.quantity)}</td></tr>)}</tbody></table>
            : <p className="text-sm text-slate-500">No hay lotes próximos a vencer.</p>}</div>
      </div>)}
      {op && <StockOperation mode={op} onClose={() => setOp(null)} />}
      {view && <ProductDetail id={view} onClose={() => setView(null)} />}
    </div>
  );
}

export function Moves() {
  const [f, setF] = useState({ q: "", move_type: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["moves", f], queryFn: () => api.get<any[]>("/stock/moves", f) });
  return (
    <div>
      <PageHeader title="Movimientos de inventario" subtitle="Todas las entradas y salidas registradas en el kardex" icon={<ArrowLeftRight size={20} />} />
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-52" value={f.move_type} onChange={(e) => setF({ ...f, move_type: e.target.value })}><option value="">Todos los movimientos</option>
          {[["in", "Recepciones"], ["out", "Despachos"], ["adjust", "Ajustes"], ["initial", "Existencia inicial"], ["transfer_out", "Traslados (salida)"], ["transfer_in", "Traslados (entrada)"], ["production_in", "Producción"], ["production_out", "Consumos de producción"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <input type="date" className="input w-44" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input w-44" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} columns={[
        { key: "date", label: "Fecha", render: (m) => fdate(m.date) }, { key: "reference", label: "Referencia", render: (m) => <span className="font-mono text-xs">{m.reference}</span> },
        { key: "type_label", label: "Movimiento" }, { key: "code", label: "Código", render: (m) => <span className="font-mono text-xs">{m.code}</span> }, { key: "name", label: "Producto" },
        { key: "warehouse", label: "Bodega" }, { key: "lot", label: "Lote" },
        { key: "quantity", label: "Cantidad", align: "right", render: (m) => <span className={Number(m.quantity) < 0 ? "text-rose-600" : "text-emerald-700"}>{num(m.quantity)}</span> },
        { key: "value", label: "Valor C$", align: "right", render: (m) => num(m.value) },
        { key: "entry_id", label: "Asiento", render: (m) => m.entry_id ? <Link className="text-xs text-brand-600 hover:underline" to={`/asientos/${m.entry_id}`}>Ver</Link> : "" }]} />}
    </div>
  );
}

export function Warehouses() {
  const { can } = useAuth();
  const q = useWarehouses();
  const company = useQuery({ queryKey: ["company"], queryFn: () => api.get<any>("/company") });
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((w: any) => (w.id ? api.put(`/warehouses/${w.id}`, w) : api.post("/warehouses", w)), { ok: "Bodega guardada", invalidate: ["warehouses"], onDone: () => setEdit(null) });
  return (
    <div>
      <PageHeader title="Bodegas" subtitle="Almacenes por sucursal" icon={<WhIcon size={20} />}
        actions={can("products.write") && <button className="btn-primary" onClick={() => setEdit({ code: "", name: "", active: true })}><Plus size={15} /> Nueva bodega</button>} />
      {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} onRowClick={(w) => can("products.write") && setEdit(w)} columns={[
        { key: "code", label: "Código" }, { key: "name", label: "Bodega" }, { key: "branch_name", label: "Sucursal" }, { key: "products", label: "Productos con existencia", align: "right" },
        { key: "value", label: "Valor C$", align: "right", render: (w) => num(w.value) }, { key: "active", label: "Estado", render: (w) => <OpsBadge state={w.active ? "open" : "closed"} label={w.active ? "Activa" : "Inactiva"} /> }]} />}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar bodega" : "Nueva bodega"} size="sm"
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && <div className="space-y-3">
          <Field label="Código"><input className="input" disabled={!!edit.id} value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Nombre"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Sucursal"><select className="input" value={edit.branch_id || ""} onChange={(e) => setEdit({ ...edit, branch_id: Number(e.target.value) || null })}><option value="">—</option>{company.data?.branches?.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Dirección"><input className="input" value={edit.address || ""} onChange={(e) => setEdit({ ...edit, address: e.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activa</label>
        </div>}
      </Modal>
    </div>
  );
}

export function Pickings() {
  const { can } = useAuth();
  const [kind, setKind] = useState("out");
  const q = useQuery({ queryKey: ["pickings", kind], queryFn: () => api.get<any[]>("/pickings", { kind }) });
  const [view, setView] = useState<any>(null);
  const cancel = useAction((id: number) => api.post(`/pickings/${id}/cancel`), { ok: "Movimiento anulado: mercadería y asiento revertidos", invalidate: ["pickings", "products"], onDone: () => setView(null) });
  const origin = (p: any) => p.origin_model === "SaleOrder" ? `/ventas/pedido/${p.origin_id}` : p.origin_model === "PurchaseOrder" ? `/compras/orden/${p.origin_id}` : null;
  return (
    <div>
      <PageHeader title="Recepciones y despachos" subtitle="Documentos de bodega generados por compras, ventas y punto de venta" icon={<Truck size={20} />} />
      <Tabs value={kind} onChange={setKind} tabs={[{ key: "out", label: "Despachos" }, { key: "in", label: "Recepciones" }]} />
      {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} onRowClick={setView} columns={[
        { key: "number", label: "Número", render: (p) => <span className="font-mono text-xs">{p.number}</span> }, { key: "date", label: "Fecha", render: (p) => fdate(p.date) },
        { key: "origin_number", label: "Origen" }, { key: "partner_name", label: kind === "out" ? "Cliente" : "Proveedor" }, { key: "warehouse", label: "Bodega" },
        { key: "value", label: "Valor C$", align: "right", render: (p) => num(p.value) },
        { key: "state", label: "Estado", render: (p) => p.state === "cancelled" ? <OpsBadge state="cancelled" /> : kind === "out" ? <OpsBadge state={p.shipping_state} /> : <OpsBadge state="done" label="Recibido" /> }]} />}
      <Modal open={!!view} onClose={() => setView(null)} title={view?.number || ""} size="lg"
        footer={view && view.state === "done" && can("stock.write") && view.origin_model !== "PosOrder" && !["in_route", "delivered"].includes(view.shipping_state) ?
          <button className="btn-danger" onClick={() => cancel.mutate(view.id)}>Anular y revertir</button> : undefined}>
        {view && <div className="text-sm">
          <p className="mb-2">{view.partner_name} · {fdate(view.date)} · {view.warehouse} {origin(view) && <Link className="ml-2 text-brand-600 hover:underline" to={origin(view)!}>{view.origin_number}</Link>}</p>
          <table className="min-w-full"><thead><tr><th className="th">Código</th><th className="th">Producto</th><th className="th">Lote</th><th className="th text-right">Cantidad</th></tr></thead>
            <tbody>{view.lines.map((l: any, i: number) => <tr key={i}><td className="td font-mono text-xs">{l.code}</td><td className="td">{l.name}</td><td className="td font-mono text-xs">{l.lot}</td><td className="td num">{num(l.quantity)}</td></tr>)}</tbody></table>
          {view.received_by && <p className="mt-2 text-slate-500">Recibió: {view.received_by} {view.delivered_at && `· ${new Date(view.delivered_at).toLocaleString("es-NI")}`}</p>}
          {view.entry_id && <Link className="mt-2 inline-block text-xs text-brand-600 hover:underline" to={`/asientos/${view.entry_id}`}>Ver asiento contable →</Link>}
        </div>}
      </Modal>
    </div>
  );
}

export const useProductMap = () => {
  const q = useProducts();
  return useMemo(() => Object.fromEntries((q.data || []).map((p) => [p.id, p])), [q.data]) as Record<number, Product>;
};
