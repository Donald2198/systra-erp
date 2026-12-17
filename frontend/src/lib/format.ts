const nf = new Intl.NumberFormat("es-NI", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf0 = new Intl.NumberFormat("es-NI", { maximumFractionDigits: 0 });

export const num = (v: any) => (v === null || v === undefined || v === "" ? "" : nf.format(Number(v)));
export const money = (v: any, cur = "NIO") => (v === null || v === undefined ? "" : `${cur === "USD" ? "US$" : "C$"} ${nf.format(Number(v))}`);
export const compact = (v: any) => {
  const n = Number(v || 0);
  if (Math.abs(n) >= 1e6) return `C$ ${(n / 1e6).toFixed(2)} M`;
  if (Math.abs(n) >= 1e3) return `C$ ${nf0.format(n / 1e3)} K`;
  return `C$ ${nf0.format(n)}`;
};
export const pct = (v: any) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(1)}%`);
export const fdate = (v?: string | null) => {
  if (!v) return "";
  const [y, m, d] = v.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
};
export const fdatetime = (v?: string | null) => (v ? new Date(v).toLocaleString("es-NI") : "");
export const today = () => new Date().toISOString().slice(0, 10);
export const yearStart = () => `${new Date().getFullYear()}-01-01`;
export const monthName = (m: number) => ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"][m - 1];

export const STATE_LABELS: Record<string, [string, string]> = {
  draft: ["Borrador", "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"],
  posted: ["Contabilizado", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
  cancelled: ["Anulado", "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"],
  open: ["Abierto", "bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300"],
  closed: ["Cerrado", "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200"],
  paid: ["Pagada", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
  partial: ["Pago parcial", "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"],
  not_paid: ["Pendiente", "bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300"],
  running: ["En depreciación", "bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300"],
  fully_depreciated: ["Depreciado", "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200"],
  disposed: ["De baja", "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"],
  approved: ["Aprobado", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
  active: ["Vigente", "bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300"],
  to_sign: ["En firma", "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"],
  signed: ["Firmado", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
  rejected: ["Rechazado", "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"],
  archived: ["Archivado", "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200"],
  pending: ["Pendiente", "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"],
  reconciled: ["Conciliado", "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"],
};
