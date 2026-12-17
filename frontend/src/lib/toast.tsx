import { createContext, ReactNode, useCallback, useContext, useState } from "react";
import { CheckCircle2, AlertTriangle, Info, X } from "lucide-react";

type Toast = { id: number; kind: "ok" | "error" | "info"; text: string };
const ToastCtx = createContext<(kind: Toast["kind"], text: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, kind, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "error" ? 9000 : 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[100] flex flex-col gap-2 w-[min(420px,calc(100vw-2rem))]">
        {items.map((t) => (
          <div key={t.id} className={`card flex items-start gap-3 p-3 shadow-lg border-l-4 ${t.kind === "ok" ? "border-l-emerald-500" : t.kind === "error" ? "border-l-rose-500" : "border-l-brand-500"}`}>
            {t.kind === "ok" ? <CheckCircle2 className="text-emerald-500 shrink-0" size={18} /> : t.kind === "error" ? <AlertTriangle className="text-rose-500 shrink-0" size={18} /> : <Info className="text-brand-500 shrink-0" size={18} />}
            <p className="text-sm flex-1">{t.text}</p>
            <button onClick={() => setItems((x) => x.filter((i) => i.id !== t.id))}><X size={14} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => {
  const push = useContext(ToastCtx);
  return {
    ok: (t: string) => push("ok", t),
    error: (e: any) => push("error", e?.message || String(e)),
    info: (t: string) => push("info", t),
  };
};
