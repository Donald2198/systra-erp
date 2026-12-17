import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { Badge } from "../../components/ui";

export type Product = {
  id: number; code: string; name: string; barcode?: string | null; kind: "product" | "consumable" | "service"; kind_label: string;
  category?: string; uom: string; sale_price: string; purchase_price: string; qty_on_hand: string; avg_cost: string; stock_value: string;
  sale_tax_codes: string[]; purchase_tax_codes: string[]; tracking: "none" | "lot"; use_expiry: boolean; min_stock: string; reorder_qty: string;
  supplier_id?: number | null; weight_kg: string; active: boolean; low: boolean; [k: string]: any;
};

export const useProducts = (params: Record<string, any> = {}) =>
  useQuery({ queryKey: ["products", params], queryFn: () => api.get<Product[]>("/products", params), staleTime: 15_000 });
export const useWarehouses = () => useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<any[]>("/warehouses"), staleTime: 30_000 });
export const prodLabel = (p: Product) => `${p.code} · ${p.name}`;

export const STATES: Record<string, [string, "slate" | "brand" | "amber" | "emerald" | "rose" | "sky"]> = {
  draft: ["Borrador", "slate"], sent: ["Cotización enviada", "sky"], confirmed: ["Confirmado", "brand"], done: ["Completado", "emerald"],
  cancelled: ["Anulado", "rose"], to_approve: ["Por aprobar", "amber"], approved: ["Aprobada", "brand"], rejected: ["Rechazada", "rose"],
  none: ["Pendiente", "amber"], partial: ["Parcial", "sky"], full: ["Completo", "emerald"], no: ["Sin facturar", "amber"],
  invoiced: ["Facturado", "emerald"], billed: ["Facturado", "emerald"], pending: ["Por despachar", "amber"], in_route: ["En ruta", "sky"],
  delivered: ["Entregado", "emerald"], failed: ["No entregado", "rose"], planned: ["Planificada", "slate"], in_transit: ["En tránsito", "sky"],
  open: ["Abierta", "emerald"], closed: ["Cerrada", "slate"], paid: ["Pagado", "emerald"], new: ["Nuevo", "slate"], qualified: ["Calificado", "sky"],
  proposal: ["Propuesta", "brand"], negotiation: ["Negociación", "amber"], won: ["Ganado", "emerald"], lost: ["Perdido", "rose"],
  expired: ["Vencido", "rose"], soon: ["Vence pronto", "amber"], ok: ["Vigente", "emerald"],
};

export function OpsBadge({ state, label }: { state: string; label?: string }) {
  const [l, c] = STATES[state] || [state, "slate"];
  return <Badge color={c}>{label || l}</Badge>;
}

// ------------------------------------------------------------------ códigos de barras (EAN-13 y Code 128-B) en SVG
const EAN_L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"];
const EAN_G = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"];
const EAN_R = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"];
const EAN_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"];
const C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 " +
  "223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 " +
  "132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 " +
  "331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 " +
  "241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 " +
  "131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112").split(" ");

const isEan13 = (c: string) => {
  if (!/^\d{13}$/.test(c)) return false;
  const s = c.slice(0, 12).split("").reduce((a, d, i) => a + Number(d) * (i % 2 ? 3 : 1), 0);
  return (10 - (s % 10)) % 10 === Number(c[12]);
};

function bits(code: string): string {
  if (isEan13(code)) {
    const par = EAN_PARITY[Number(code[0])];
    let b = "101";
    for (let i = 1; i <= 6; i++) b += (par[i - 1] === "L" ? EAN_L : EAN_G)[Number(code[i])];
    b += "01010";
    for (let i = 7; i <= 12; i++) b += EAN_R[Number(code[i])];
    return b + "101";
  }
  const vals = [104, ...code.split("").map((ch) => Math.min(Math.max(ch.charCodeAt(0) - 32, 0), 94))];
  const check = vals.reduce((s, v, i) => s + v * (i || 1), 0) % 103;
  return [...vals, check, 106].map((v) => C128[v].split("").map((w, i) => (i % 2 ? "0" : "1").repeat(Number(w))).join("")).join("");
}

export function BarcodeSvg({ code, height = 48, module = 1.6, showText = true }: { code: string; height?: number; module?: number; showText?: boolean }) {
  if (!code) return null;
  const b = bits(code);
  const quiet = 10;
  const w = (b.length + quiet * 2) * module;
  return (
    <svg width={w} height={height + (showText ? 14 : 0)} viewBox={`0 0 ${w} ${height + (showText ? 14 : 0)}`} className="bg-white">
      {b.split("").map((x, i) => x === "1" && <rect key={i} x={(i + quiet) * module} y={0} width={module} height={height} fill="#000" />)}
      {showText && <text x={w / 2} y={height + 12} fontSize={11} textAnchor="middle" fontFamily="monospace" fill="#000">{code}</text>}
    </svg>
  );
}
