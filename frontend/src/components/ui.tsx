import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, ChevronsUpDown, Loader2, Search, X, Inbox } from "lucide-react";
import { STATE_LABELS } from "../lib/format";

/** Encabezado de pantalla. v0.7: sin icono del módulo (la barra superior ya identifica la aplicación); `icon` se
 *  conserva en la firma por compatibilidad pero no se dibuja, para evitar encabezados duplicados. */
export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between mb-5">
      <div className="flex items-center gap-3">
        <div>
          <h1 className="text-xl md:text-2xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export const Spinner = ({ label = "Cargando…" }: { label?: string }) => (
  <div className="flex items-center justify-center gap-2 py-16 text-slate-500"><Loader2 className="animate-spin" size={18} />{label}</div>
);

export const Empty = ({ text = "Sin registros" }: { text?: string }) => (
  <div className="flex flex-col items-center justify-center gap-2 py-14 text-slate-400"><Inbox size={28} /><span className="text-sm">{text}</span></div>
);

export function StateBadge({ state }: { state: string }) {
  const [label, cls] = STATE_LABELS[state] || [state, "bg-slate-100 text-slate-700"];
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function Badge({ children, color = "slate" }: { children: ReactNode; color?: "slate" | "brand" | "amber" | "emerald" | "rose" | "sky" }) {
  const map = {
    slate: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
    brand: "bg-brand-100 text-brand-700 dark:bg-brand-900/40 dark:text-brand-300",
    amber: "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300",
    emerald: "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300",
    rose: "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300",
    sky: "bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300",
  };
  return <span className={`badge ${map[color]}`}>{children}</span>;
}

export function Modal({ open, onClose, title, children, footer, size = "md" }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; size?: "sm" | "md" | "lg" | "xl";
}) {
  useEffect(() => {
    const f = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, [open, onClose]);
  if (!open) return null;
  const w = { sm: "max-w-md", md: "max-w-2xl", lg: "max-w-4xl", xl: "max-w-6xl" }[size];
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 backdrop-blur-sm p-2 sm:p-6" onMouseDown={onClose}>
      <div className={`card w-full ${w} mt-4 sm:mt-10`} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-5 py-3">
          <h3 className="font-semibold">{title}</h3>
          <button className="btn-ghost btn-sm" onClick={onClose} aria-label="Cerrar"><X size={16} /></button>
        </div>
        <div className="p-5">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-slate-200 dark:border-slate-800 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function Field({ label, children, className = "", hint }: { label: string; children: ReactNode; className?: string; hint?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-slate-400">{hint}</span>}
    </label>
  );
}

export function Kpi({ label, value, sub, icon, tone = "brand" }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; tone?: string }) {
  const tones: Record<string, string> = {
    brand: "bg-brand-50 text-brand-600 dark:bg-brand-900/40 dark:text-brand-300",
    accent: "bg-teal-50 text-teal-600 dark:bg-teal-900/40 dark:text-teal-300",
    amber: "bg-amber-50 text-amber-600 dark:bg-amber-900/40 dark:text-amber-300",
    rose: "bg-rose-50 text-rose-600 dark:bg-rose-900/40 dark:text-rose-300",
    emerald: "bg-emerald-50 text-emerald-600 dark:bg-emerald-900/40 dark:text-emerald-300",
  };
  return (
    <div className="card p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
          <p className="mt-1.5 text-xl font-semibold tabular-nums truncate">{value}</p>
          {sub && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
        </div>
        {icon && <div className={`rounded-lg p-2 ${tones[tone]}`}>{icon}</div>}
      </div>
    </div>
  );
}

export type Column<T> = {
  key: string; label: string; render?: (row: T) => ReactNode; align?: "right" | "center"; sortable?: boolean;
  className?: string; value?: (row: T) => any;
};

export function DataTable<T extends Record<string, any>>({ columns, rows, searchable = true, pageSize = 25, onRowClick, toolbar,
  placeholder = "Buscar…", empty, footer, rowClass, dense }: {
  columns: Column<T>[]; rows: T[]; searchable?: boolean; pageSize?: number; onRowClick?: (r: T) => void; toolbar?: ReactNode;
  placeholder?: string; empty?: string; footer?: ReactNode; rowClass?: (r: T) => string; dense?: boolean;
}) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [page, setPage] = useState(0);
  const filtered = useMemo(() => {
    let r = rows;
    if (q) {
      const s = q.toLowerCase();
      r = r.filter((row) => columns.some((c) => String(c.value ? c.value(row) : row[c.key] ?? "").toLowerCase().includes(s)));
    }
    if (sort) {
      const col = columns.find((c) => c.key === sort.key);
      r = [...r].sort((a, b) => {
        const va = col?.value ? col.value(a) : a[sort.key];
        const vb = col?.value ? col.value(b) : b[sort.key];
        const na = Number(va), nb = Number(vb);
        if (!isNaN(na) && !isNaN(nb) && va !== "" && vb !== "") return (na - nb) * sort.dir;
        return String(va ?? "").localeCompare(String(vb ?? "")) * sort.dir;
      });
    }
    return r;
  }, [rows, q, sort, columns]);
  useEffect(() => setPage(0), [q, rows]);
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const slice = filtered.slice(page * pageSize, page * pageSize + pageSize);
  return (
    <div className="card overflow-hidden">
      {(searchable || toolbar) && (
        <div className="flex flex-col gap-2 border-b border-slate-200 dark:border-slate-800 p-3 sm:flex-row sm:items-center">
          {searchable && (
            <div className="relative sm:w-72">
              <Search size={15} className="absolute left-2.5 top-2.5 text-slate-400" />
              <input className="input pl-8" placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          )}
          <div className="flex flex-1 flex-wrap items-center gap-2 sm:justify-end">{toolbar}</div>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="min-w-full">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} className={`th ${c.align === "right" ? "text-right" : ""} ${c.sortable !== false ? "cursor-pointer select-none" : ""}`}
                    onClick={() => c.sortable !== false && setSort((s) => (s?.key === c.key ? { key: c.key, dir: s.dir === 1 ? -1 : 1 } : { key: c.key, dir: 1 }))}>
                  <span className="inline-flex items-center gap-1">{c.label}
                    {c.sortable !== false && (sort?.key === c.key ? (sort.dir === 1 ? <ChevronUp size={12} /> : <ChevronDown size={12} />) : <ChevronsUpDown size={12} className="opacity-30" />)}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {slice.map((r, i) => (
              <tr key={r.id ?? i} onClick={() => onRowClick?.(r)}
                  className={`${onRowClick ? "cursor-pointer" : ""} hover:bg-slate-50 dark:hover:bg-slate-800/40 ${rowClass?.(r) || ""}`}>
                {columns.map((c) => (
                  <td key={c.key} className={`td ${dense ? "py-1.5" : ""} ${c.align === "right" ? "num" : ""} ${c.className || ""}`}>{c.render ? c.render(r) : r[c.key]}</td>
                ))}
              </tr>
            ))}
          </tbody>
          {footer}
        </table>
        {!filtered.length && <Empty text={empty} />}
      </div>
      {filtered.length > pageSize && (
        <div className="flex items-center justify-between border-t border-slate-200 dark:border-slate-800 px-3 py-2 text-sm">
          <span className="text-slate-500">{filtered.length} registros</span>
          <div className="flex items-center gap-2">
            <button className="btn-secondary btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Anterior</button>
            <span>{page + 1} / {pages}</span>
            <button className="btn-secondary btn-sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Siguiente</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Selector con búsqueda (cuentas, terceros, etc.) */
export function SearchSelect<T extends { id: number }>({ items, value, onChange, label, placeholder = "Seleccionar…", disabled, className = "" }: {
  items: T[]; value: number | null | undefined; onChange: (id: number | null, item?: T) => void; label: (t: T) => string;
  placeholder?: string; disabled?: boolean; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const current = items.find((i) => i.id === value);
  useEffect(() => {
    const f = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", f);
    return () => document.removeEventListener("mousedown", f);
  }, []);
  const list = useMemo(() => {
    const s = q.toLowerCase();
    return (s ? items.filter((i) => label(i).toLowerCase().includes(s)) : items).slice(0, 80);
  }, [items, q, label]);
  return (
    <div ref={ref} className={`relative ${className}`}>
      <button type="button" disabled={disabled} className="input flex items-center justify-between text-left" onClick={() => { setOpen(!open); setQ(""); }}>
        <span className={`truncate ${current ? "" : "text-slate-400"}`}>{current ? label(current) : placeholder}</span>
        <ChevronDown size={14} className="shrink-0 text-slate-400" />
      </button>
      {open && (
        <div className="absolute z-40 mt-1 w-full min-w-[280px] card shadow-xl">
          <input autoFocus className="input rounded-b-none border-0 border-b" placeholder="Escriba para buscar…" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="max-h-64 overflow-y-auto py-1">
            {value != null && <button type="button" className="w-full px-3 py-1.5 text-left text-xs text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800" onClick={() => { onChange(null); setOpen(false); }}>— Quitar selección —</button>}
            {list.map((i) => (
              <button type="button" key={i.id} className={`w-full px-3 py-1.5 text-left text-sm hover:bg-brand-50 dark:hover:bg-slate-800 ${i.id === value ? "bg-brand-50 dark:bg-slate-800 font-medium" : ""}`}
                      onClick={() => { onChange(i.id, i); setOpen(false); }}>{label(i)}</button>
            ))}
            {!list.length && <p className="px-3 py-2 text-sm text-slate-400">Sin resultados</p>}
          </div>
        </div>
      )}
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: string }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200 dark:border-slate-800">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
                className={`whitespace-nowrap px-3 py-2 text-sm font-medium border-b-2 -mb-px ${value === t.key ? "border-brand-600 text-brand-700 dark:text-brand-300" : "border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"}`}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Confirm({ open, title, text, onConfirm, onClose, danger, children }: {
  open: boolean; title: string; text: string; onConfirm: () => void; onClose: () => void; danger?: boolean; children?: ReactNode;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title} size="sm"
           footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className={danger ? "btn-danger" : "btn-primary"} onClick={onConfirm}>Confirmar</button></>}>
      <p className="text-sm text-slate-600 dark:text-slate-300">{text}</p>
      {children}
    </Modal>
  );
}
