import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Package, Search, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { num } from "../lib/format";

export type PickedProduct = {
  id: number; code: string; name: string; barcode?: string | null; category?: string | null; kind: "product" | "consumable" | "service";
  uom: string; sale_price: string; purchase_price: string; sale_tax_codes: string[]; purchase_tax_codes: string[]; qty_on_hand: string;
  qty_in_warehouse: string | null; stock: { warehouse_id: number; warehouse: string; branch?: string | null; quantity: string }[];
  income_account_id: number | null;
};

const KIND: Record<string, string> = { product: "Almacenable", consumable: "Consumible", service: "Servicio" };

/** Buscador de productos y servicios del catálogo de Inventarios: código, nombre, código de barras, categoría, tipo y existencias. */
export default function ProductPicker({ value, label, onSelect, onClear, warehouseId, disabled, sale = true }: {
  value: number | null; label?: string; onSelect: (p: PickedProduct) => void; onClear?: () => void; warehouseId?: number | null;
  disabled?: boolean; sale?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  const [kind, setKind] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setTimeout(() => setDq(q), 220); return () => clearTimeout(t); }, [q]);
  useEffect(() => {
    const f = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, []);
  const res = useQuery({
    queryKey: ["inv-products", dq, kind, warehouseId],
    queryFn: () => api.get<PickedProduct[]>("/invoices/products", { q: dq, kind, warehouse_id: warehouseId || undefined, limit: 40 }),
    enabled: open, staleTime: 10_000,
  });
  const pick = (p: PickedProduct) => { onSelect(p); setOpen(false); setQ(""); };
  return (
    <div ref={ref} className="relative">
      <button type="button" disabled={disabled} onClick={() => { setOpen(!open); setQ(""); }}
              className="input flex items-center justify-between gap-1 text-left">
        <span className={`truncate ${value ? "" : "text-slate-400"}`}>{value ? label : "Concepto manual / buscar…"}</span>
        <ChevronDown size={14} className="shrink-0 text-slate-400" />
      </button>
      {open && (
        <div className="absolute z-40 mt-1 w-[440px] max-w-[90vw] card shadow-xl">
          <div className="flex items-center gap-2 border-b border-slate-100 p-2 dark:border-slate-800">
            <Search size={14} className="text-slate-400" />
            <input autoFocus className="flex-1 bg-transparent text-sm outline-none" placeholder="Código, nombre, código de barras o categoría"
                   value={q} onChange={(e) => setQ(e.target.value)}
                   onKeyDown={(e) => { if (e.key === "Enter" && res.data?.length) { e.preventDefault(); pick(res.data[0]); } if (e.key === "Escape") setOpen(false); }} />
            <select className="rounded border border-slate-200 bg-transparent px-1 py-0.5 text-xs dark:border-slate-700" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Todos</option><option value="product">Almacenables</option><option value="consumable">Consumibles</option><option value="service">Servicios</option>
            </select>
          </div>
          <div className="max-h-80 overflow-y-auto py-1">
            {value != null && onClear && <button type="button" className="w-full px-3 py-1.5 text-left text-xs text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800" onClick={() => { onClear(); setOpen(false); }}>— Quitar producto (concepto manual) —</button>}
            {res.isLoading && <p className="px-3 py-2 text-sm text-slate-400">Buscando…</p>}
            {res.data?.map((p) => {
              const wh = p.qty_in_warehouse != null ? Number(p.qty_in_warehouse) : null;
              return (
                <button type="button" key={p.id} onClick={() => pick(p)}
                        className={`flex w-full items-start gap-2 px-3 py-2 text-left text-sm hover:bg-brand-50 dark:hover:bg-slate-800 ${p.id === value ? "bg-brand-50 dark:bg-slate-800" : ""}`}>
                  {p.kind === "service" ? <Wrench size={15} className="mt-0.5 text-slate-400" /> : <Package size={15} className="mt-0.5 text-slate-400" />}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{p.name}</span>
                    <span className="block truncate text-[11px] text-slate-500">
                      {p.code}{p.barcode ? ` · ${p.barcode}` : ""}{p.category ? ` · ${p.category}` : ""} · {KIND[p.kind]} · {p.uom}
                    </span>
                    {p.kind === "product" && p.stock.length > 0 && (
                      <span className="block truncate text-[11px] text-slate-400">{p.stock.map((s) => `${s.warehouse}${s.branch ? ` (${s.branch})` : ""}: ${num(s.quantity)}`).join(" · ")}</span>
                    )}
                  </span>
                  <span className="shrink-0 text-right">
                    <span className="block tabular-nums">{num(sale ? p.sale_price : p.purchase_price)}</span>
                    {p.kind === "product" && <span className={`block text-[11px] ${(wh ?? Number(p.qty_on_hand)) > 0 ? "text-emerald-600" : "text-rose-600"}`}>
                      {wh != null ? `Bodega: ${num(wh)}` : `Existencia: ${num(p.qty_on_hand)}`}</span>}
                  </span>
                </button>
              );
            })}
            {res.data && !res.data.length && <p className="px-3 py-2 text-sm text-slate-400">Sin resultados. Puede escribir un concepto manual en la descripción.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
