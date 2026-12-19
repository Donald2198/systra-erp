import { CornerDownLeft, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { flatItems, menusFor, rememberApp, ui, useApps } from "../lib/apps";
import { useAuth } from "../lib/auth";
import AppIcon from "./AppIcon";

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

type Hit = { key: string; app: string; title: string; sub: string; path?: string; soon?: boolean };

/** Buscador global: aplicaciones habilitadas y sus pantallas, más los próximos módulos (sin enlace). */
export default function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { portal: enabled, coming, isOn } = useApps();
  const { can } = useAuth();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (open) { setQ(""); setSel(0); setTimeout(() => input.current?.focus(), 10); } }, [open]);

  const hits = useMemo<Hit[]>(() => {
    const out: Hit[] = [];
    for (const a of enabled) {
      out.push({ key: a.code, app: a.code, title: a.label, sub: a.description, path: ui(a.code).home });
      for (const i of flatItems(menusFor(a.code, isOn))) {
        if (i.perm && !can(i.perm)) continue;
        out.push({ key: `${a.code}${i.path}`, app: a.code, title: i.label, sub: `${a.label} › ${i.label}`, path: i.path });
      }
    }
    for (const a of coming) out.push({ key: a.code, app: a.code, title: a.label, sub: "Próximamente · " + a.description, soon: true });
    const t = norm(q.trim());
    if (!t) return out.filter((h) => !h.path || h.key === h.app).slice(0, 40);
    return out.filter((h) => norm(`${h.title} ${h.sub}`).includes(t)).slice(0, 40);
  }, [q, enabled, coming, can, isOn]);

  if (!open) return null;
  const go = (h?: Hit) => {
    if (!h || h.soon || !h.path) return;
    rememberApp(h.app);
    onClose();
    nav(h.path);
  };
  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center bg-slate-950/40 p-4 pt-[12vh] backdrop-blur-sm" onMouseDown={onClose}>
      <div className="pop-in w-full max-w-xl card overflow-hidden shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-slate-200 px-4 dark:border-slate-800">
          <Search size={18} className="text-slate-400" />
          <input ref={input} value={q} placeholder="Buscar aplicaciones y pantallas…" className="h-12 flex-1 bg-transparent text-[15px] outline-none"
                 onChange={(e) => { setQ(e.target.value); setSel(0); }}
                 onKeyDown={(e) => {
                   if (e.key === "Escape") onClose();
                   if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, hits.length - 1)); }
                   if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
                   if (e.key === "Enter") go(hits[sel]);
                 }} />
          <kbd className="rounded border border-slate-200 px-1.5 text-[10px] text-slate-400 dark:border-slate-700">Esc</kbd>
        </div>
        <div className="max-h-[55vh] overflow-y-auto p-1.5">
          {!hits.length && <p className="p-6 text-center text-sm text-slate-400">Sin resultados para «{q}».</p>}
          {hits.map((h, i) => (
            <button key={h.key} onMouseEnter={() => setSel(i)} onClick={() => go(h)} disabled={h.soon}
                    className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left ${i === sel ? "bg-brand-50 dark:bg-white/10" : ""} ${h.soon ? "cursor-default" : ""}`}>
              <AppIcon code={h.app} size={30} muted={h.soon} />
              <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{h.title}</span><span className="block truncate text-xs text-slate-500">{h.sub}</span></span>
              {h.soon ? <span className="badge bg-slate-100 text-slate-500 dark:bg-slate-800">Próximamente</span>
                : i === sel && <CornerDownLeft size={14} className="text-slate-400" />}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
