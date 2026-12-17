import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, MessagesSquare, Search, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useAction } from "../lib/hooks";

const time = (v: string) => {
  const d = new Date(v);
  const sameDay = d.toDateString() === new Date().toDateString();
  return sameDay ? d.toLocaleTimeString("es-NI", { hour: "2-digit", minute: "2-digit" }) : d.toLocaleDateString("es-NI", { day: "2-digit", month: "short" });
};

export default function Conversations() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [sp, setSp] = useSearchParams();
  const sel = Number(sp.get("con")) || null;
  const [q, setQ] = useState("");
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const cons = useQuery({ queryKey: ["conversations"], queryFn: () => api.get<any[]>("/messages/conversations"), refetchInterval: 20_000 });
  const thread = useQuery({ queryKey: ["thread", sel], queryFn: () => api.get<any[]>(`/messages/with/${sel}`), enabled: !!sel, refetchInterval: 10_000 });
  useEffect(() => {
    if (thread.data) { qc.invalidateQueries({ queryKey: ["messages-unread"] }); qc.invalidateQueries({ queryKey: ["activities"] }); }
    end.current?.scrollIntoView({ block: "end" });
  }, [thread.data]); // eslint-disable-line
  const send = useAction(() => api.post("/messages", { recipient_id: sel, body: text }), { invalidate: ["thread", "conversations"], onDone: () => setText("") });
  const peer = cons.data?.find((c) => c.user_id === sel);
  const list = (cons.data || []).filter((c) => !q || `${c.name} ${c.role}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <div className="card flex h-[calc(100vh-7.5rem)] min-h-[420px] overflow-hidden">
      <aside className={`${sel ? "hidden md:flex" : "flex"} w-full flex-col border-r border-slate-200 dark:border-slate-800 md:w-80`}>
        <div className="border-b border-slate-200 p-3 dark:border-slate-800">
          <p className="mb-2 flex items-center gap-2 font-semibold"><MessagesSquare size={17} className="text-emerald-600" /> Conversaciones</p>
          <label className="flex items-center gap-2 rounded-lg bg-slate-100 px-2.5 dark:bg-slate-800"><Search size={14} className="text-slate-400" />
            <input className="h-8 flex-1 bg-transparent text-sm outline-none" placeholder="Buscar usuario" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        </div>
        <div className="flex-1 overflow-y-auto">
          {cons.isLoading && <Spinner />}
          {!cons.isLoading && !list.length && <Empty text="No hay otros usuarios en esta empresa" />}
          {list.map((c) => (
            <button key={c.user_id} onClick={() => setSp({ con: String(c.user_id) })}
                    className={`flex w-full items-center gap-3 px-3 py-2.5 text-left transition hover:bg-slate-50 dark:hover:bg-slate-800 ${c.user_id === sel ? "bg-emerald-50 dark:bg-emerald-900/20" : ""}`}>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-sm font-semibold text-white">{c.name[0]}</span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2"><span className="truncate text-sm font-medium">{c.name}</span>{c.last && <span className="ml-auto shrink-0 text-[11px] text-slate-400">{time(c.last.created_at)}</span>}</span>
                <span className="flex items-center gap-2"><span className="truncate text-xs text-slate-500">{c.last ? (c.last.sender_id === me?.id ? "Usted: " : "") + c.last.body : c.role}</span>
                  {c.unread > 0 && <span className="ml-auto rounded-full bg-emerald-600 px-1.5 text-[10px] font-semibold text-white">{c.unread}</span>}</span>
              </span>
            </button>
          ))}
        </div>
      </aside>
      <section className={`${sel ? "flex" : "hidden md:flex"} min-w-0 flex-1 flex-col`}>
        {!sel ? <div className="m-auto text-center text-sm text-slate-400"><MessagesSquare className="mx-auto mb-2" size={32} />Seleccione un usuario para conversar.</div> : (
          <>
            <div className="flex items-center gap-3 border-b border-slate-200 px-4 py-2.5 dark:border-slate-800">
              <button className="btn-ghost btn-sm md:hidden" onClick={() => setSp({})} aria-label="Volver"><ArrowLeft size={16} /></button>
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-emerald-600 text-xs font-semibold text-white">{peer?.name?.[0]}</span>
              <div><p className="text-sm font-semibold">{peer?.name}</p><p className="text-xs text-slate-500">{peer?.role}</p></div>
            </div>
            <div className="flex-1 space-y-2 overflow-y-auto bg-slate-50 p-4 dark:bg-slate-950/40">
              {thread.isLoading && <Spinner />}
              {thread.data?.length === 0 && <p className="mt-10 text-center text-sm text-slate-400">Aún no hay mensajes. Escriba el primero.</p>}
              {thread.data?.map((m) => {
                const mine = m.sender_id === me?.id;
                return (
                  <div key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
                    <div className={`max-w-[75%] rounded-2xl px-3.5 py-2 text-sm shadow-sm ${mine ? "rounded-br-md bg-brand-600 text-white" : "rounded-bl-md bg-white dark:bg-slate-800"}`}>
                      <p className="whitespace-pre-wrap break-words">{m.body}</p>
                      <p className={`mt-0.5 text-right text-[10px] ${mine ? "text-brand-100" : "text-slate-400"}`}>{time(m.created_at)}{mine && m.read_at ? " · leído" : ""}</p>
                    </div>
                  </div>
                );
              })}
              <div ref={end} />
            </div>
            <form className="flex items-end gap-2 border-t border-slate-200 p-3 dark:border-slate-800" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send.mutate(undefined); }}>
              <textarea rows={1} className="input max-h-32 min-h-[40px] resize-y" placeholder="Escriba un mensaje…" value={text} maxLength={4000}
                        onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (text.trim()) send.mutate(undefined); } }} />
              <button className="btn-primary h-10" disabled={!text.trim() || send.isPending} aria-label="Enviar"><Send size={16} /></button>
            </form>
          </>
        )}
      </section>
    </div>
  );
}
