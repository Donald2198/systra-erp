import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell, CalendarDays, Mail, Repeat, Send, CalendarPlus, Check, ChevronLeft, ChevronRight, Clock, Copy, Download, ExternalLink, HelpCircle, Link2,
  MapPin, Pencil, Plus, Trash2, Unplug, Users, Video, X, XCircle,
} from "lucide-react";
import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Badge, Confirm, Empty, Field, Modal, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useAction } from "../lib/hooks";
import { useToast } from "../lib/toast";

// ------------------------------------------------------------------ tipos y utilidades de fecha
export type CalEvent = {
  id: number; title: string; description?: string | null; location?: string | null; kind: string; kind_label: string;
  start_at: string; end_at: string; all_day: boolean; organizer_id: number | null; organizer_name?: string | null;
  visibility: "public" | "private"; state: "confirmed" | "cancelled"; reminder_minutes: number | null;
  meet_link?: string | null; meet_provider?: "google" | "manual" | null; google_event_id?: string | null; google_html_link?: string | null;
  is_demo: boolean; can_edit: boolean; my_response: string | null; warning?: string;
  reminder_email?: boolean; series_id?: number | null; recurrence?: Recurrence | null; recurrence_label?: string | null;
  attendees: { id: number; user_id: number | null; partner_id: number | null; name: string; email: string | null; response: string; response_label: string }[];
};
type Recurrence = { freq: "daily" | "weekly" | "monthly"; interval: number; until?: string | null; count?: number | null; weekdays?: number[]; occurrences?: number };
type MailStatus = { configured: boolean; host: string | null; from: string | null; public_url: string | null };
type Meta = { kinds: Record<string, string>; google: { configured: boolean; connected: boolean; email: string | null }; mail?: MailStatus };
type View = "month" | "week" | "day" | "agenda";

const DAY = 86_400_000;
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, d.getHours(), d.getMinutes());
const startOfWeek = (d: Date) => addDays(startOfDay(d), -((d.getDay() + 6) % 7)); // semana inicia lunes
const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const hm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const fmtTime = (d: Date) => d.toLocaleTimeString("es-NI", { hour: "numeric", minute: "2-digit" });
const fmtDay = (d: Date, o: Intl.DateTimeFormatOptions = { weekday: "long", day: "numeric", month: "long" }) => d.toLocaleDateString("es-NI", o);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const HOUR_PX = 48;

const KIND_STYLE: Record<string, { chip: string; dot: string }> = {
  meeting: { chip: "bg-brand-100 text-brand-800 border-brand-500 dark:bg-brand-900/50 dark:text-brand-100", dot: "bg-brand-500" },
  call: { chip: "bg-emerald-100 text-emerald-800 border-emerald-500 dark:bg-emerald-900/40 dark:text-emerald-100", dot: "bg-emerald-500" },
  deadline: { chip: "bg-rose-100 text-rose-800 border-rose-500 dark:bg-rose-900/40 dark:text-rose-100", dot: "bg-rose-500" },
  task: { chip: "bg-amber-100 text-amber-900 border-amber-500 dark:bg-amber-900/40 dark:text-amber-100", dot: "bg-amber-500" },
  other: { chip: "bg-slate-100 text-slate-700 border-slate-400 dark:bg-slate-800 dark:text-slate-200", dot: "bg-slate-400" },
};
const kindStyle = (k: string) => KIND_STYLE[k] || KIND_STYLE.other;
const REMINDERS: [string, number | null][] = [["Sin recordatorio", null], ["Al iniciar", 0], ["5 minutos antes", 5], ["10 minutos antes", 10],
  ["15 minutos antes", 15], ["30 minutos antes", 30], ["1 hora antes", 60], ["2 horas antes", 120], ["1 día antes", 1440], ["2 días antes", 2880]];
const RESP_COLOR: Record<string, "emerald" | "rose" | "amber" | "slate"> = { accepted: "emerald", declined: "rose", tentative: "amber", pending: "slate" };

function range(view: View, cursor: Date): [Date, Date] {
  if (view === "day") return [startOfDay(cursor), addDays(startOfDay(cursor), 1)];
  if (view === "week") { const s = startOfWeek(cursor); return [s, addDays(s, 7)]; }
  if (view === "agenda") { const s = startOfDay(cursor); return [s, addDays(s, 30)]; }
  const s = startOfWeek(new Date(cursor.getFullYear(), cursor.getMonth(), 1));
  return [s, addDays(s, 42)];
}

function title(view: View, cursor: Date) {
  if (view === "month") return cap(cursor.toLocaleDateString("es-NI", { month: "long", year: "numeric" }));
  if (view === "day") return cap(fmtDay(cursor, { weekday: "long", day: "numeric", month: "long", year: "numeric" }));
  const [s, e] = range(view, cursor);
  const last = addDays(e, -1);
  return `${s.getDate()} ${fmtDay(s, { month: "short" })} – ${last.getDate()} ${fmtDay(last, { month: "short", year: "numeric" })}`;
}

/** Enlace de plantilla de Google Calendar: abre el evento prellenado (desde allí Google permite añadir Meet e invitar). */
export function googleTemplateUrl(e: Pick<CalEvent, "title" | "description" | "location" | "start_at" | "end_at" | "all_day" | "attendees" | "meet_link">) {
  const z = (d: Date) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const s = new Date(e.start_at), en = new Date(e.end_at);
  const dates = e.all_day ? `${ymd(s).replace(/-/g, "")}/${ymd(addDays(startOfDay(en), 1)).replace(/-/g, "")}` : `${z(s)}/${z(en)}`;
  const p = new URLSearchParams({ action: "TEMPLATE", text: e.title, dates, details: [e.description, e.meet_link ? `Google Meet: ${e.meet_link}` : ""].filter(Boolean).join("\n\n"),
    location: e.location || "", ctz: "America/Managua" });
  const emails = e.attendees.map((a) => a.email).filter(Boolean).join(",");
  if (emails) p.set("add", emails);
  return `https://calendar.google.com/calendar/render?${p.toString()}`;
}

/** Distribuye eventos superpuestos de un día en columnas. */
function layout(evs: CalEvent[], day: Date) {
  const s0 = startOfDay(day).getTime();
  const items = evs.map((e) => {
    const s = Math.max(new Date(e.start_at).getTime(), s0), en = Math.min(new Date(e.end_at).getTime(), s0 + DAY);
    return { e, top: (s - s0) / 60000, end: Math.max((en - s0) / 60000, (s - s0) / 60000 + 20), col: 0, cols: 1 };
  }).sort((a, b) => a.top - b.top || b.end - a.end);
  let group: typeof items = [], groupEnd = -1;
  const flush = () => { const n = Math.max(...group.map((g) => g.col)) + 1; group.forEach((g) => (g.cols = n)); group = []; };
  for (const it of items) {
    if (it.top >= groupEnd && group.length) flush();
    const used = new Set(group.filter((g) => g.end > it.top).map((g) => g.col));
    let c = 0; while (used.has(c)) c++;
    it.col = c; group.push(it); groupEnd = Math.max(groupEnd, it.end);
  }
  if (group.length) flush();
  return items;
}

// ------------------------------------------------------------------ página
export default function CalendarPage() {
  const { me } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [sp, setSp] = useSearchParams();
  const [view, setView] = useState<View>(() => (localStorage.getItem("systra.cal.view") as View) || (window.innerWidth < 768 ? "agenda" : "month"));
  const [cursor, setCursor] = useState(() => new Date());
  const [mine, setMine] = useState(false);
  const [editing, setEditing] = useState<Partial<CalEvent> | null>(null);
  const [googleOpen, setGoogleOpen] = useState(false);
  const openId = Number(sp.get("evento")) || null;
  useEffect(() => localStorage.setItem("systra.cal.view", view), [view]);

  const [from, to] = range(view, cursor);
  const meta = useQuery({ queryKey: ["calendar-meta"], queryFn: () => api.get<Meta>("/calendar/meta"), staleTime: 60_000 });
  const evs = useQuery({ queryKey: ["calendar-events", from.toISOString(), to.toISOString(), mine],
    queryFn: () => api.get<CalEvent[]>("/calendar/events", { start: from.toISOString(), end: to.toISOString(), mine: mine || undefined }),
    refetchInterval: 60_000 });
  const upcoming = useQuery({ queryKey: ["calendar-upcoming"], queryFn: () => api.get<CalEvent[]>("/calendar/upcoming", { hours: 72 }), refetchInterval: 60_000 });

  // retorno de la autorización de Google
  useEffect(() => {
    const g = sp.get("google");
    if (!g) return;
    if (g === "ok") { toast.ok("Cuenta de Google conectada. Ya puede generar reuniones de Google Meet automáticamente."); qc.invalidateQueries({ queryKey: ["calendar-meta"] }); }
    else toast.error(sp.get("msg") || "No se pudo conectar la cuenta de Google");
    sp.delete("google"); sp.delete("msg"); setSp(sp, { replace: true });
  }, []); // eslint-disable-line

  const move = (dir: number) => setCursor((c) => view === "month" ? new Date(c.getFullYear(), c.getMonth() + dir, 1)
    : addDays(c, dir * (view === "week" ? 7 : view === "agenda" ? 30 : 1)));
  const openEvent = (id: number) => { sp.set("evento", String(id)); setSp(sp); };
  const closeEvent = () => { sp.delete("evento"); setSp(sp); };
  const newAt = (d: Date, hour = 9) => {
    const s = new Date(d.getFullYear(), d.getMonth(), d.getDate(), hour, 0);
    setEditing({ start_at: s.toISOString(), end_at: new Date(s.getTime() + 3600_000).toISOString() });
  };
  const list = (evs.data || []).filter((e) => e.state !== "cancelled" || view === "agenda");

  return (
    <div className="flex flex-col gap-4 xl:flex-row">
      <div className="min-w-0 flex-1">
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <div className="mr-2 flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-rose-50 text-rose-600 dark:bg-rose-900/30 dark:text-rose-300"><CalendarDays size={18} /></span>
            <h1 className="text-xl font-semibold tracking-tight">{title(view, cursor)}</h1>
          </div>
          <div className="flex items-center gap-1">
            <button className="btn-secondary btn-sm" onClick={() => setCursor(new Date())}>Hoy</button>
            <button className="btn-ghost btn-sm" onClick={() => move(-1)} aria-label="Anterior"><ChevronLeft size={16} /></button>
            <button className="btn-ghost btn-sm" onClick={() => move(1)} aria-label="Siguiente"><ChevronRight size={16} /></button>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <div className="flex rounded-lg border border-slate-300 p-0.5 dark:border-slate-700">
              {([["month", "Mes"], ["week", "Semana"], ["day", "Día"], ["agenda", "Agenda"]] as [View, string][]).map(([k, l]) => (
                <button key={k} onClick={() => setView(k)}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium ${view === k ? "bg-brand-600 text-white" : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"}`}>{l}</button>
              ))}
            </div>
            <label className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300">
              <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Solo mis eventos
            </label>
            <button className="btn-secondary btn-sm" onClick={() => setGoogleOpen(true)}><Video size={14} className="text-emerald-600" /> Google Meet</button>
            <button className="btn-primary" onClick={() => newAt(cursor, Math.min(new Date().getHours() + 1, 20))}><Plus size={16} /> Nueva reunión</button>
          </div>
        </div>
        {evs.isLoading ? <Spinner /> : evs.isError ? <div className="card p-6 text-sm text-rose-600">{String((evs.error as Error).message)}</div> : (
          <>
            {view === "month" && <MonthView from={from} cursor={cursor} events={list} onOpen={openEvent} onNew={(d) => newAt(d)}
                                            onDay={(d) => { setCursor(d); setView("day"); }} />}
            {(view === "week" || view === "day") && <TimeGrid days={view === "week" ? 7 : 1} from={from} events={list} onOpen={openEvent} onNew={newAt} />}
            {view === "agenda" && <AgendaView events={list} onOpen={openEvent} />}
          </>
        )}
      </div>
      <aside className="w-full shrink-0 space-y-4 xl:w-80">
        <UpcomingCard events={upcoming.data} loading={upcoming.isLoading} onOpen={openEvent} />
        <GoogleCard meta={meta.data} onOpen={() => setGoogleOpen(true)} />
        <MailCard status={meta.data?.mail} />
        <div className="card p-4 text-xs text-slate-500">
          <p className="mb-2 font-semibold text-slate-700 dark:text-slate-200">Tipos de evento</p>
          <div className="grid grid-cols-2 gap-1.5">
            {Object.entries(meta.data?.kinds || {}).map(([k, l]) => <span key={k} className="flex items-center gap-1.5"><span className={`h-2.5 w-2.5 rounded-full ${kindStyle(k).dot}`} />{l}</span>)}
          </div>
        </div>
      </aside>
      {editing && <EventForm initial={editing} meta={meta.data} meId={me?.id} onClose={() => setEditing(null)}
                             onSaved={(e) => { setEditing(null); openEvent(e.id); }} />}
      {openId && !editing && <EventDetail id={openId} meta={meta.data} onClose={closeEvent} onEdit={(e) => setEditing(e)} />}
      <GoogleModal open={googleOpen} meta={meta.data} onClose={() => setGoogleOpen(false)} />
    </div>
  );
}

// ------------------------------------------------------------------ vistas
function Chip({ e, onOpen, compact }: { e: CalEvent; onOpen: (id: number) => void; compact?: boolean }) {
  const s = new Date(e.start_at);
  return (
    <button onClick={(ev) => { ev.stopPropagation(); onOpen(e.id); }} title={e.title}
            className={`flex w-full items-center gap-1 truncate rounded border-l-2 px-1.5 py-0.5 text-left text-[11px] leading-tight hover:brightness-95 ${kindStyle(e.kind).chip} ${e.state === "cancelled" ? "line-through opacity-60" : ""}`}>
      {!e.all_day && !compact && <span className="hidden shrink-0 font-semibold sm:inline">{fmtTime(s)}</span>}
      {e.meet_link && <Video size={11} className="shrink-0" />}
      <span className="truncate">{e.title}</span>
    </button>
  );
}

function MonthView({ from, cursor, events, onOpen, onNew, onDay }: { from: Date; cursor: Date; events: CalEvent[]; onOpen: (id: number) => void;
  onNew: (d: Date) => void; onDay: (d: Date) => void }) {
  const days = Array.from({ length: 42 }, (_, i) => addDays(from, i));
  const today = new Date();
  return (
    <div className="card overflow-hidden">
      <div className="grid grid-cols-7 border-b border-slate-200 text-center text-xs font-semibold uppercase text-slate-500 dark:border-slate-800">
        {WEEKDAYS.map((d) => <div key={d} className="py-2">{d}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {days.map((d) => {
          const dayEvs = events.filter((e) => new Date(e.start_at) < addDays(d, 1) && new Date(e.end_at) > d);
          const out = d.getMonth() !== cursor.getMonth();
          return (
            <div key={d.toISOString()} onClick={() => onNew(d)}
                 className={`group min-h-[92px] cursor-pointer border-b border-r border-slate-100 p-1 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/40 sm:min-h-[110px] ${out ? "bg-slate-50/60 dark:bg-slate-950/40" : ""}`}>
              <div className="mb-1 flex items-center justify-between">
                <button onClick={(e) => { e.stopPropagation(); onDay(d); }}
                        className={`flex h-6 w-6 items-center justify-center rounded-full text-xs ${sameDay(d, today) ? "bg-brand-600 font-semibold text-white" : out ? "text-slate-400" : "text-slate-700 hover:bg-slate-200 dark:text-slate-300 dark:hover:bg-slate-700"}`}>{d.getDate()}</button>
                <Plus size={13} className="text-slate-300 opacity-0 group-hover:opacity-100" />
              </div>
              <div className="space-y-0.5">
                {dayEvs.slice(0, 3).map((e) => <Chip key={e.id} e={e} onOpen={onOpen} />)}
                {dayEvs.length > 3 && <button onClick={(e) => { e.stopPropagation(); onDay(d); }} className="px-1 text-[11px] font-medium text-slate-500 hover:underline">+{dayEvs.length - 3} más</button>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function TimeGrid({ days, from, events, onOpen, onNew }: { days: number; from: Date; events: CalEvent[]; onOpen: (id: number) => void; onNew: (d: Date, h: number) => void }) {
  const cols = Array.from({ length: days }, (_, i) => addDays(from, i));
  const scroller = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState(new Date());
  useEffect(() => { scroller.current?.scrollTo({ top: HOUR_PX * 7 }); const t = setInterval(() => setNow(new Date()), 60_000); return () => clearInterval(t); }, []);
  const timed = events.filter((e) => !e.all_day);
  const allDay = events.filter((e) => e.all_day);
  const gridCols = { gridTemplateColumns: `56px repeat(${days}, minmax(0, 1fr))` };
  return (
    <div className="card overflow-hidden">
      <div className="grid border-b border-slate-200 dark:border-slate-800" style={gridCols}>
        <div />
        {cols.map((d) => (
          <div key={d.toISOString()} className={`border-l border-slate-100 py-2 text-center dark:border-slate-800 ${sameDay(d, now) ? "text-brand-600" : ""}`}>
            <div className="text-[11px] uppercase text-slate-500">{WEEKDAYS[(d.getDay() + 6) % 7]}</div>
            <div className={`text-lg font-semibold ${sameDay(d, now) ? "text-brand-600" : ""}`}>{d.getDate()}</div>
          </div>
        ))}
      </div>
      {allDay.length > 0 && (
        <div className="grid border-b border-slate-200 dark:border-slate-800" style={gridCols}>
          <div className="px-1 py-1 text-[10px] text-slate-400">Todo el día</div>
          {cols.map((d) => (
            <div key={d.toISOString()} className="space-y-0.5 border-l border-slate-100 p-1 dark:border-slate-800">
              {allDay.filter((e) => new Date(e.start_at) < addDays(d, 1) && new Date(e.end_at) > d).map((e) => <Chip key={e.id} e={e} onOpen={onOpen} />)}
            </div>
          ))}
        </div>
      )}
      <div ref={scroller} className="relative max-h-[calc(100vh-17rem)] min-h-[420px] overflow-y-auto">
        <div className="grid" style={gridCols}>
          <div>{Array.from({ length: 24 }, (_, h) => <div key={h} style={{ height: HOUR_PX }} className="-mt-2 pr-1 text-right text-[10px] text-slate-400">{h ? `${h % 12 || 12} ${h < 12 ? "a. m." : "p. m."}` : ""}</div>)}</div>
          {cols.map((d) => {
            const items = layout(timed.filter((e) => new Date(e.start_at) < addDays(d, 1) && new Date(e.end_at) > d), d);
            return (
              <div key={d.toISOString()} className="relative border-l border-slate-100 dark:border-slate-800" style={{ height: HOUR_PX * 24 }}>
                {Array.from({ length: 24 }, (_, h) => (
                  <div key={h} onClick={() => onNew(d, h)} style={{ height: HOUR_PX }}
                       className="cursor-pointer border-t border-slate-100 hover:bg-brand-50/50 dark:border-slate-800 dark:hover:bg-slate-800/40" />
                ))}
                {sameDay(d, now) && <div className="pointer-events-none absolute left-0 right-0 z-10 border-t-2 border-rose-500" style={{ top: (now.getHours() * 60 + now.getMinutes()) * HOUR_PX / 60 }}>
                  <span className="absolute -left-1 -top-1.5 h-3 w-3 rounded-full bg-rose-500" /></div>}
                {items.map(({ e, top, end, col, cols: n }) => (
                  <button key={e.id} onClick={() => onOpen(e.id)} title={e.title}
                          className={`absolute overflow-hidden rounded-md border-l-[3px] px-1.5 py-0.5 text-left text-[11px] leading-tight shadow-sm hover:z-20 hover:brightness-95 ${kindStyle(e.kind).chip} ${e.state === "cancelled" ? "line-through opacity-60" : ""}`}
                          style={{ top: top * HOUR_PX / 60, height: Math.max((end - top) * HOUR_PX / 60 - 2, 18), left: `calc(${(col / n) * 100}% + 2px)`, width: `calc(${100 / n}% - 4px)` }}>
                    <span className="flex items-center gap-1 font-semibold">{e.meet_link && <Video size={11} />}<span className="truncate">{e.title}</span></span>
                    <span className="block truncate opacity-80">{fmtTime(new Date(e.start_at))} – {fmtTime(new Date(e.end_at))}</span>
                    {e.location && <span className="block truncate opacity-70">{e.location}</span>}
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function AgendaView({ events, onOpen }: { events: CalEvent[]; onOpen: (id: number) => void }) {
  if (!events.length) return <div className="card"><Empty text="No hay eventos en los próximos 30 días" /></div>;
  const groups: [string, CalEvent[]][] = [];
  events.forEach((e) => {
    const k = startOfDay(new Date(e.start_at)).toISOString();
    const g = groups.find((x) => x[0] === k);
    g ? g[1].push(e) : groups.push([k, [e]]);
  });
  return (
    <div className="card divide-y divide-slate-100 dark:divide-slate-800">
      {groups.map(([k, list]) => (
        <div key={k} className="flex flex-col gap-2 p-3 sm:flex-row">
          <div className={`w-40 shrink-0 text-sm font-semibold ${sameDay(new Date(k), new Date()) ? "text-brand-600" : ""}`}>{cap(fmtDay(new Date(k)))}</div>
          <div className="flex-1 space-y-1.5">
            {list.map((e) => (
              <button key={e.id} onClick={() => onOpen(e.id)} className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left hover:bg-slate-50 dark:hover:bg-slate-800">
                <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${kindStyle(e.kind).dot}`} />
                <span className="w-32 shrink-0 text-xs text-slate-500">{e.all_day ? "Todo el día" : `${fmtTime(new Date(e.start_at))} – ${fmtTime(new Date(e.end_at))}`}</span>
                <span className={`min-w-0 flex-1 truncate text-sm ${e.state === "cancelled" ? "line-through text-slate-400" : ""}`}>{e.title}</span>
                {e.meet_link && <Badge color="emerald"><Video size={11} className="mr-1" />Meet</Badge>}
                <span className="hidden items-center gap-1 text-xs text-slate-400 sm:flex"><Users size={12} />{e.attendees.length}</span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function UpcomingCard({ events, loading, onOpen }: { events?: CalEvent[]; loading: boolean; onOpen: (id: number) => void }) {
  const now = Date.now();
  return (
    <div className="card p-4">
      <p className="mb-3 flex items-center gap-2 text-sm font-semibold"><Clock size={15} className="text-rose-500" /> Mis próximas reuniones</p>
      {loading ? <Spinner /> : !events?.length ? <p className="py-4 text-center text-xs text-slate-400">Nada programado en las próximas 72 horas.</p> : (
        <div className="space-y-2">
          {events.slice(0, 6).map((e) => {
            const s = new Date(e.start_at), live = s.getTime() <= now && new Date(e.end_at).getTime() > now;
            const soon = !live && s.getTime() - now < 15 * 60_000;
            return (
              <div key={e.id} className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-800">
                <button onClick={() => onOpen(e.id)} className="w-full text-left">
                  <p className="truncate text-sm font-medium">{e.title}</p>
                  <p className="text-xs text-slate-500">{live ? <span className="font-semibold text-rose-600">En curso</span> : cap(fmtDay(s, { weekday: "short", day: "numeric", month: "short" }))}{!e.all_day && ` · ${fmtTime(s)}`}</p>
                </button>
                {e.meet_link && (live || soon || s.getTime() - now < 3 * 3600_000) &&
                  <a href={e.meet_link} target="_blank" rel="noreferrer" className="btn-accent btn-sm mt-2 w-full"><Video size={13} /> Unirse a Google Meet</a>}
              </div>
            );
          })}
        </div>
      )}
      <BrowserAlertsToggle />
    </div>
  );
}

function BrowserAlertsToggle() {
  const supported = typeof window !== "undefined" && "Notification" in window;
  const [perm, setPerm] = useState(supported ? Notification.permission : "denied");
  if (!supported || perm === "granted") return null;
  return (
    <button className="btn-ghost btn-sm mt-3 w-full text-xs" disabled={perm === "denied"}
            onClick={() => Notification.requestPermission().then(setPerm)}>
      <Bell size={13} /> {perm === "denied" ? "Avisos del navegador bloqueados" : "Activar avisos emergentes del navegador"}
    </button>
  );
}

function MailCard({ status }: { status?: MailStatus }) {
  const { can, me } = useAuth();
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState(me?.email && !me.email.endsWith(".local") ? me.email : "");
  const box = useQuery({ queryKey: ["calendar-outbox"], queryFn: () => api.get<{ items: any[] }>("/calendar/mail/outbox"), enabled: open });
  const refresh = () => box.refetch();
  const send = useAction(() => api.post<any>("/calendar/mail/send-now"), { ok: "Bandeja procesada", onDone: refresh });
  const test = useAction(() => api.post<any>("/calendar/mail/test", { to }), { onDone: (r: any) => refresh() });
  const pending = (box.data?.items || []).filter((i) => i.state === "pending").length;
  return (
    <div className="card p-4">
      <p className="mb-1 flex items-center gap-2 text-sm font-semibold"><Mail size={15} /> Correo de invitaciones y recordatorios</p>
      <p className="text-xs text-slate-500">{status?.configured ? `Activo: se envía desde ${status.from}.` :
        "Pendiente de configurar: falta un servidor de correo (SMTP). Mientras tanto los correos se guardan en la bandeja de salida."}</p>
      <button className="btn-ghost btn-sm mt-2" onClick={() => setOpen(true)}>Ver bandeja de salida</button>
      <Modal open={open} onClose={() => setOpen(false)} title="Bandeja de salida de correo" size="lg">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Badge color={status?.configured ? "emerald" : "amber"}>{status?.configured ? "SMTP configurado" : "SMTP sin configurar"}</Badge>
          <span className="text-xs text-slate-500">{pending} pendiente(s) en la vista</span>
          <span className="flex-1" />
          <button className="btn-secondary btn-sm" disabled={!status?.configured || send.isPending} onClick={() => send.mutate(undefined)}><Send size={13} /> Enviar ahora</button>
        </div>
        {(me?.is_superadmin || can("settings.manage")) && (
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <input className="input h-8 max-w-xs text-sm" placeholder="correo@empresa.com" value={to} onChange={(e) => setTo(e.target.value)} />
            <button className="btn-secondary btn-sm" disabled={!to || test.isPending} onClick={() => test.mutate(undefined)}>Enviar correo de prueba</button>
          </div>
        )}
        {box.isLoading ? <Spinner /> : !(box.data?.items || []).length ? <Empty text="Sin correos. Aquí aparecen las invitaciones, cancelaciones y recordatorios enviados por correo." /> : (
          <div className="max-h-[50vh] overflow-auto">
            <table className="w-full text-sm"><thead><tr className="text-left text-xs text-slate-500"><th className="py-1">Para</th><th>Asunto</th><th>Estado</th></tr></thead>
              <tbody>{box.data!.items.map((m) => (
                <tr key={m.id} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-1.5 pr-2">{m.to}</td><td className="pr-2">{m.subject}{m.error && <span className="block text-[11px] text-rose-600">{m.error}</span>}</td>
                  <td><Badge color={m.state === "sent" ? "emerald" : m.state === "failed" ? "rose" : "amber"}>{m.state_label}</Badge></td>
                </tr>))}</tbody></table>
          </div>
        )}
      </Modal>
    </div>
  );
}

function GoogleCard({ meta, onOpen }: { meta?: Meta; onOpen: () => void }) {
  const g = meta?.google;
  return (
    <div className="card p-4">
      <p className="mb-1 flex items-center gap-2 text-sm font-semibold"><Video size={15} className="text-emerald-600" /> Google Meet</p>
      {g?.connected ? <p className="text-xs text-slate-500">Conectado como <b>{g.email}</b>. Las reuniones pueden generar su sala de Meet automáticamente y Google envía las invitaciones.</p>
        : <p className="text-xs text-slate-500">Cree una sala de Meet al instante y péguela en la reunión{g?.configured ? ", o conecte su cuenta de Google para generarla automáticamente." : "."}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <a href="https://meet.google.com/new" target="_blank" rel="noreferrer" className="btn-secondary btn-sm"><Video size={13} /> Nueva sala de Meet</a>
        <button className="btn-ghost btn-sm" onClick={onOpen}>{g?.connected ? "Administrar" : g?.configured ? "Conectar Google" : "Opciones"}</button>
      </div>
    </div>
  );
}

function GoogleModal({ open, meta, onClose }: { open: boolean; meta?: Meta; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const g = meta?.google;
  const connect = async () => {
    try { const r = await api.get<{ url: string }>("/calendar/google/connect"); window.location.href = r.url; } catch (e) { toast.error(e); }
  };
  const disconnect = useAction(() => api.post("/calendar/google/disconnect"), { ok: "Cuenta de Google desconectada",
    onDone: () => qc.invalidateQueries({ queryKey: ["calendar-meta"] }) });
  return (
    <Modal open={open} onClose={onClose} title="Google Meet y Google Calendar" size="sm">
      <div className="space-y-4 text-sm">
        <div className="rounded-lg bg-emerald-50 p-3 dark:bg-emerald-900/20">
          <p className="font-medium">Sala instantánea (siempre disponible)</p>
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">Abre Google Meet con su cuenta de Google y crea una sala nueva. Copie el enlace y péguelo en la reunión.</p>
          <a href="https://meet.google.com/new" target="_blank" rel="noreferrer" className="btn-accent btn-sm mt-2"><Video size={13} /> Crear sala en Google Meet</a>
        </div>
        <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
          <p className="font-medium">Creación automática con su cuenta de Google</p>
          {!g?.configured && <p className="mt-1 text-xs text-slate-500">El administrador del sistema aún no configuró las credenciales de Google (SYSTRA_GOOGLE_CLIENT_ID y SYSTRA_GOOGLE_CLIENT_SECRET). Mientras tanto use la sala instantánea.</p>}
          {g?.configured && !g.connected && <>
            <p className="mt-1 text-xs text-slate-500">Al conectar su cuenta, cada reunión puede crear su enlace de Meet sola, quedar en su Google Calendar y enviar las invitaciones por correo a los participantes.</p>
            <button className="btn-primary btn-sm mt-2" onClick={connect}><Link2 size={13} /> Conectar mi cuenta de Google</button>
          </>}
          {g?.connected && <>
            <p className="mt-1 text-xs text-slate-500">Conectado como <b>{g.email}</b>.</p>
            <button className="btn-secondary btn-sm mt-2" onClick={() => disconnect.mutate(undefined)} disabled={disconnect.isPending}><Unplug size={13} /> Desconectar</button>
          </>}
        </div>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ detalle
function EventDetail({ id, meta, onClose, onEdit }: { id: number; meta?: Meta; onClose: () => void; onEdit: (e: CalEvent) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState<"cancel" | "delete" | null>(null);
  const [scope, setScope] = useState<"this" | "following">("this");
  const q = useQuery({ queryKey: ["calendar-event", id], queryFn: () => api.get<CalEvent>(`/calendar/events/${id}`), retry: false });
  const refresh = () => ["calendar-events", "calendar-upcoming", "calendar-event"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const warn = (r: any) => r?.warning && toast.info(r.warning);
  const respond = useAction((response: string) => api.post(`/calendar/events/${id}/respond`, { response }), { ok: "Respuesta enviada", onDone: refresh });
  const meet = useAction(() => api.post(`/calendar/events/${id}/meet`), { ok: "Sala de Google Meet creada", onDone: refresh });
  const cancel = useAction(() => api.post(`/calendar/events/${id}/cancel?scope=${scope}`), { ok: "Reunión cancelada", onDone: (r) => { warn(r); refresh(); setConfirm(null); } });
  const del = useAction(() => api.del(`/calendar/events/${id}?scope=${scope}`), { ok: "Evento eliminado", onDone: () => { refresh(); onClose(); } });
  const e = q.data;
  if (q.isError) return <Modal open onClose={onClose} title="Evento" size="sm"><p className="text-sm text-slate-500">{String((q.error as Error).message)}</p></Modal>;
  const s = e ? new Date(e.start_at) : null, en = e ? new Date(e.end_at) : null;
  const copy = () => e?.meet_link && navigator.clipboard.writeText(e.meet_link).then(() => toast.ok("Enlace copiado"));
  return (
    <Modal open onClose={onClose} title={e ? e.kind_label : "Evento"} size="md">
      {!e || !s || !en ? <Spinner /> : (
        <div className="space-y-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`h-3 w-3 rounded-full ${kindStyle(e.kind).dot}`} />
              <h2 className={`text-lg font-semibold ${e.state === "cancelled" ? "line-through text-slate-400" : ""}`}>{e.title}</h2>
              {e.state === "cancelled" && <Badge color="rose">Cancelada</Badge>}
              {e.visibility === "private" && <Badge>Privado</Badge>}
              {e.is_demo && <Badge color="amber">DEMO</Badge>}
            </div>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{cap(fmtDay(s, { weekday: "long", day: "numeric", month: "long", year: "numeric" }))}
              {e.all_day ? " · Todo el día" : ` · ${fmtTime(s)} – ${fmtTime(en)}`}{!sameDay(s, en) && !e.all_day ? ` (${fmtDay(en, { day: "numeric", month: "short" })})` : ""}</p>
            {e.organizer_name && <p className="text-xs text-slate-500">Organiza: {e.organizer_name}</p>}
            {e.recurrence_label && <p className="mt-1 flex items-center gap-1.5 text-xs text-brand-700 dark:text-brand-300"><Repeat size={12} /> Reunión recurrente: {e.recurrence_label}</p>}
          </div>

          {e.state !== "cancelled" && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3 dark:border-emerald-900 dark:bg-emerald-900/20">
              {e.meet_link ? (
                <div className="flex flex-wrap items-center gap-2">
                  <a href={e.meet_link} target="_blank" rel="noreferrer" className="btn-accent"><Video size={16} /> Unirse con Google Meet</a>
                  <button className="btn-ghost btn-sm" onClick={copy}><Copy size={13} /> Copiar enlace</button>
                  <span className="w-full truncate text-xs text-slate-500">{e.meet_link} · {e.meet_provider === "google" ? "generado con Google Calendar" : "enlace agregado manualmente"}</span>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="text-sm font-medium">Esta reunión aún no tiene videollamada</p>
                  <div className="flex flex-wrap gap-2">
                    {e.can_edit && meta?.google.connected && <button className="btn-accent btn-sm" onClick={() => meet.mutate(undefined)} disabled={meet.isPending}><Video size={13} /> {meet.isPending ? "Creando…" : "Generar sala de Google Meet"}</button>}
                    {e.can_edit && <button className="btn-secondary btn-sm" onClick={() => onEdit(e)}><Link2 size={13} /> Agregar enlace de Meet</button>}
                    <a href="https://meet.google.com/new" target="_blank" rel="noreferrer" className="btn-ghost btn-sm"><ExternalLink size={13} /> Abrir Google Meet</a>
                  </div>
                </div>
              )}
            </div>
          )}

          {(e.location || e.description) && (
            <div className="space-y-2 text-sm">
              {e.location && <p className="flex items-center gap-2"><MapPin size={14} className="text-slate-400" />{e.location}</p>}
              {e.description && <p className="whitespace-pre-wrap text-slate-600 dark:text-slate-300">{e.description}</p>}
            </div>
          )}
          <div>
            <p className="mb-1.5 flex items-center gap-2 text-sm font-semibold"><Users size={14} /> Participantes ({e.attendees.length})</p>
            <div className="max-h-48 space-y-1 overflow-y-auto">
              {e.attendees.map((a) => (
                <div key={a.id} className="flex items-center gap-2 text-sm">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold dark:bg-slate-700">{a.name[0]?.toUpperCase()}</span>
                  <span className="min-w-0 flex-1"><span className="block truncate">{a.name}{a.user_id === e.organizer_id ? " · organizador" : ""}</span>
                    {a.email && <span className="block truncate text-xs text-slate-400">{a.email}{!a.user_id ? (a.partner_id ? " · contacto" : " · externo") : ""}</span>}</span>
                  <Badge color={RESP_COLOR[a.response] || "slate"}>{a.response_label}</Badge>
                </div>
              ))}
            </div>
          </div>
          <p className="flex items-center gap-2 text-xs text-slate-500"><Bell size={13} />{REMINDERS.find((r) => r[1] === e.reminder_minutes)?.[0] || `${e.reminder_minutes} minutos antes`}
            {e.reminder_minutes !== null && e.reminder_email && <span className="flex items-center gap-1"><Mail size={12} /> también por correo</span>}</p>

          {e.my_response && e.state !== "cancelled" && !e.can_edit && (
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
              <span className="text-sm">¿Asistirá?</span>
              {([["accepted", "Sí", Check], ["tentative", "Tal vez", HelpCircle], ["declined", "No", XCircle]] as const).map(([k, l, I]) => (
                <button key={k} onClick={() => respond.mutate(k)} className={e.my_response === k ? "btn-primary btn-sm" : "btn-secondary btn-sm"}><I size={13} /> {l}</button>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
            {e.can_edit && e.state !== "cancelled" && <button className="btn-secondary btn-sm" onClick={() => onEdit(e)}><Pencil size={13} /> Editar</button>}
            <button className="btn-ghost btn-sm" onClick={() => api.download(`/calendar/events/${e.id}/ics`, undefined, "reunion.ics").catch(toast.error)}><Download size={13} /> .ics</button>
            <a className="btn-ghost btn-sm" target="_blank" rel="noreferrer" href={e.google_html_link || googleTemplateUrl(e)}><CalendarPlus size={13} /> {e.google_html_link ? "Ver en Google Calendar" : "Agregar a Google Calendar"}</a>
            <span className="flex-1" />
            {e.can_edit && e.state !== "cancelled" && <button className="btn-ghost btn-sm text-rose-600" onClick={() => setConfirm("cancel")}><X size={13} /> Cancelar reunión</button>}
            {e.can_edit && <button className="btn-ghost btn-sm text-rose-600" onClick={() => setConfirm("delete")}><Trash2 size={13} /> Eliminar</button>}
          </div>
        </div>
      )}
      <Confirm open={confirm === "cancel"} danger title="Cancelar reunión" text="Se avisará a los participantes (notificación y correo). La reunión queda en el calendario marcada como cancelada."
               onClose={() => setConfirm(null)} onConfirm={() => cancel.mutate(undefined)}>
        {q.data?.series_id && <ScopePicker scope={scope} setScope={setScope} />}
      </Confirm>
      <Confirm open={confirm === "delete"} danger title="Eliminar evento" text="El evento se elimina definitivamente (si está por realizarse, primero se cancela y se avisa a los participantes)."
               onClose={() => setConfirm(null)} onConfirm={() => del.mutate(undefined)}>
        {q.data?.series_id && <ScopePicker scope={scope} setScope={setScope} />}
      </Confirm>
    </Modal>
  );
}

function ScopePicker({ scope, setScope }: { scope: "this" | "following"; setScope: (s: "this" | "following") => void }) {
  return (
    <div className="mt-3 space-y-1.5 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-700">
      <p className="text-xs font-semibold text-slate-500">Esta reunión es parte de una serie</p>
      <label className="flex items-center gap-2"><input type="radio" checked={scope === "this"} onChange={() => setScope("this")} /> Solo esta reunión</label>
      <label className="flex items-center gap-2"><input type="radio" checked={scope === "following"} onChange={() => setScope("following")} /> Esta y las siguientes de la serie</label>
    </div>
  );
}

// ------------------------------------------------------------------ formulario
type Att = { key: string; user_id?: number; partner_id?: number; email?: string; name: string; sub?: string };

function EventForm({ initial, meta, meId, onClose, onSaved }: { initial: Partial<CalEvent>; meta?: Meta; meId?: number; onClose: () => void; onSaved: (e: CalEvent) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const editing = !!initial.id;
  const s0 = new Date(initial.start_at || Date.now()), e0 = new Date(initial.end_at || Date.now() + 3600_000);
  const [f, setF] = useState({
    title: initial.title || "", kind: initial.kind || "meeting", description: initial.description || "", location: initial.location || "",
    date: ymd(s0), start: hm(s0), endDate: ymd(e0), end: hm(e0), all_day: !!initial.all_day, visibility: initial.visibility || "public",
    reminder: initial.reminder_minutes === undefined ? 15 : initial.reminder_minutes, meet_link: initial.meet_provider === "google" ? "" : initial.meet_link || "",
    create_meet: !editing && !!meta?.google.connected,
    reminder_email: initial.reminder_email ?? true, send_invitations: true,
    freq: "" as "" | Recurrence["freq"], interval: 1, weekdays: [((s0.getDay() + 6) % 7)] as number[], endMode: "count" as "count" | "until",
    count: 10, until: ymd(new Date(s0.getFullYear(), s0.getMonth() + 3, s0.getDate())), scope: "this" as "this" | "following",
  });
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const [atts, setAtts] = useState<Att[]>(() => (initial.attendees || []).filter((a) => a.user_id !== meId).map((a) => ({
    key: a.user_id ? `u${a.user_id}` : a.partner_id ? `p${a.partner_id}` : `e${a.email}`, user_id: a.user_id ?? undefined,
    partner_id: a.partner_id ?? undefined, email: a.email ?? undefined, name: a.name })));
  const people = useQuery({ queryKey: ["calendar-people"], queryFn: () => api.get<{ users: any[]; partners: any[] }>("/calendar/people"), staleTime: 60_000 });
  const [search, setSearch] = useState("");
  const options: Att[] = useMemo(() => {
    const p = people.data;
    if (!p) return [];
    return [...p.users.filter((u) => u.id !== meId).map((u) => ({ key: `u${u.id}`, user_id: u.id, name: u.name, sub: `${u.role} · usuario` })),
      ...p.partners.map((c) => ({ key: `p${c.id}`, partner_id: c.id, name: c.name, sub: `${c.kind}${c.email ? ` · ${c.email}` : " · sin correo"}` }))];
  }, [people.data, meId]);
  const matches = search.trim() ? options.filter((o) => !atts.some((a) => a.key === o.key) && `${o.name} ${o.sub}`.toLowerCase().includes(search.toLowerCase())).slice(0, 8) : [];
  const isEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(search.trim());
  const add = (a: Att) => { setAtts((x) => [...x, a]); setSearch(""); };

  const build = () => {
    const start = f.all_day ? new Date(`${f.date}T00:00`) : new Date(`${f.date}T${f.start}`);
    const end = f.all_day ? new Date(`${f.endDate}T23:59`) : new Date(`${f.endDate}T${f.end}`);
    return { title: f.title.trim(), kind: f.kind, description: f.description, location: f.location, all_day: f.all_day, visibility: f.visibility,
      start_at: start.toISOString(), end_at: end.toISOString(), reminder_minutes: f.reminder, meet_link: f.meet_link.trim() || (initial.meet_provider === "google" ? initial.meet_link : null),
      create_meet: f.create_meet && !(initial.meet_provider === "google" && initial.meet_link), sync_google: !!initial.google_event_id,
      attendees: atts.map((a) => (a.user_id ? { user_id: a.user_id } : a.partner_id ? { partner_id: a.partner_id } : { email: a.email, name: a.name })),
      reminder_email: f.reminder_email, send_invitations: f.send_invitations, scope: f.scope,
      recurrence: !editing && f.freq ? { freq: f.freq, interval: f.interval, weekdays: f.freq === "weekly" ? f.weekdays : [],
        count: f.endMode === "count" ? f.count : null, until: f.endMode === "until" ? f.until : null } : null };
  };
  const save = useAction(() => editing ? api.put<CalEvent>(`/calendar/events/${initial.id}`, build()) : api.post<CalEvent>("/calendar/events", build()), {
    ok: editing ? "Reunión actualizada" : "Reunión agendada",
    onDone: (r: CalEvent) => {
      if (r.warning) toast.info(r.warning);
      ["calendar-events", "calendar-upcoming", "calendar-event"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onSaved(r);
    },
  });
  // al cambiar la fecha de inicio, la de fin la sigue
  const setStartDate = (v: string) => setF((x) => ({ ...x, date: v, endDate: x.endDate < v || x.endDate === x.date ? v : x.endDate }));
  const setStart = (v: string) => setF((x) => {
    const [h, m] = v.split(":").map(Number); const [eh, em] = x.end.split(":").map(Number); const [sh, sm] = x.start.split(":").map(Number);
    const dur = Math.max(15, (eh * 60 + em) - (sh * 60 + sm)); const t = Math.min(h * 60 + m + dur, 23 * 60 + 59);
    return { ...x, start: v, end: x.endDate === x.date ? `${pad(Math.floor(t / 60))}:${pad(t % 60)}` : x.end };
  });
  const valid = f.title.trim() && (f.all_day ? f.endDate >= f.date : `${f.endDate}T${f.end}` > `${f.date}T${f.start}`);

  return (
    <Modal open onClose={onClose} title={editing ? "Editar reunión" : "Nueva reunión"} size="lg"
           footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button>
             <button className="btn-primary" disabled={!valid || save.isPending} onClick={() => save.mutate(undefined)}><Check size={15} /> {save.isPending ? "Guardando…" : "Guardar"}</button></>}>
      <div className="grid gap-4 md:grid-cols-5">
        <div className="space-y-3 md:col-span-3">
          <Field label="Título"><input autoFocus className="input" value={f.title} maxLength={200} placeholder="Ej.: Revisión del cierre mensual" onChange={(e) => set("title", e.target.value)} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tipo"><select className="input" value={f.kind} onChange={(e) => set("kind", e.target.value)}>
              {Object.entries(meta?.kinds || { meeting: "Reunión" }).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
            <Field label="Visibilidad"><select className="input" value={f.visibility} onChange={(e) => set("visibility", e.target.value)}>
              <option value="public">Visible para la empresa</option><option value="private">Privada (solo participantes)</option></select></Field>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Field label="Fecha" className="col-span-1"><input type="date" className="input" value={f.date} onChange={(e) => setStartDate(e.target.value)} /></Field>
            {!f.all_day && <Field label="Inicio"><input type="time" className="input" value={f.start} step={300} onChange={(e) => setStart(e.target.value)} /></Field>}
            <Field label="Fecha fin"><input type="date" className="input" value={f.endDate} min={f.date} onChange={(e) => set("endDate", e.target.value)} /></Field>
            {!f.all_day && <Field label="Fin"><input type="time" className="input" value={f.end} step={300} onChange={(e) => set("end", e.target.value)} /></Field>}
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.all_day} onChange={(e) => set("all_day", e.target.checked)} /> Todo el día</label>
            <label className="flex items-center gap-2 text-sm"><Bell size={14} className="text-slate-400" />
              <select className="input h-8 py-0 text-xs" value={f.reminder === null ? "" : String(f.reminder)} onChange={(e) => set("reminder", e.target.value === "" ? null : Number(e.target.value))}>
                {REMINDERS.map(([l, v]) => <option key={l} value={v === null ? "" : v}>{l}</option>)}</select></label>
          </div>
          {f.reminder !== null && (
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.reminder_email} onChange={(e) => set("reminder_email", e.target.checked)} />
              <Mail size={14} className="text-slate-400" /> Enviar el recordatorio también por correo a los participantes</label>
          )}
          {!editing ? (
            <div className="rounded-xl border border-slate-200 p-3 dark:border-slate-700">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Repeat size={14} className="text-slate-400" /> Repetir
                <select className="input h-8 w-auto py-0 text-xs" value={f.freq} onChange={(e) => set("freq", e.target.value)}>
                  <option value="">No se repite</option><option value="daily">Cada día</option><option value="weekly">Cada semana</option><option value="monthly">Cada mes</option>
                </select>
                {f.freq && <>cada <input type="number" min={1} max={12} className="input h-8 w-16 py-0 text-xs" value={f.interval}
                                          onChange={(e) => set("interval", Math.max(1, Math.min(12, Number(e.target.value) || 1)))} />
                  {f.freq === "daily" ? "día(s)" : f.freq === "weekly" ? "semana(s)" : "mes(es)"}</>}
              </div>
              {f.freq === "weekly" && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {WEEKDAYS.map((d, i) => (
                    <button type="button" key={d} onClick={() => set("weekdays", f.weekdays.includes(i) ? f.weekdays.filter((x) => x !== i) : [...f.weekdays, i].sort())}
                            className={`rounded-md px-2 py-1 text-xs ${f.weekdays.includes(i) ? "bg-brand-600 text-white" : "bg-slate-100 dark:bg-slate-800"}`}>{d}</button>
                  ))}
                </div>
              )}
              {f.freq && (
                <div className="mt-2 flex flex-wrap items-center gap-3 text-sm">
                  <label className="flex items-center gap-1.5"><input type="radio" checked={f.endMode === "count"} onChange={() => set("endMode", "count")} /> Termina después de
                    <input type="number" min={2} max={104} className="input h-8 w-16 py-0 text-xs" value={f.count} onChange={(e) => set("count", Math.max(2, Math.min(104, Number(e.target.value) || 2)))} /> veces</label>
                  <label className="flex items-center gap-1.5"><input type="radio" checked={f.endMode === "until"} onChange={() => set("endMode", "until")} /> Hasta el
                    <input type="date" className="input h-8 w-auto py-0 text-xs" value={f.until} min={f.date} onChange={(e) => set("until", e.target.value)} /></label>
                </div>
              )}
            </div>
          ) : initial.series_id ? (
            <div className="rounded-xl border border-slate-200 p-3 text-sm dark:border-slate-700">
              <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-500"><Repeat size={12} /> {initial.recurrence_label || "Reunión recurrente"}</p>
              <label className="mr-4 inline-flex items-center gap-2"><input type="radio" checked={f.scope === "this"} onChange={() => set("scope", "this")} /> Cambiar solo esta</label>
              <label className="inline-flex items-center gap-2"><input type="radio" checked={f.scope === "following"} onChange={() => set("scope", "following")} /> Esta y las siguientes</label>
            </div>
          ) : null}
          <Field label="Ubicación"><input className="input" value={f.location} maxLength={300} placeholder="Sala de juntas, dirección…" onChange={(e) => set("location", e.target.value)} /></Field>
          <Field label="Descripción / agenda"><textarea className="input min-h-[90px]" value={f.description} maxLength={5000} onChange={(e) => set("description", e.target.value)} /></Field>
        </div>
        <div className="space-y-4 md:col-span-2">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 dark:border-emerald-900 dark:bg-emerald-900/20">
            <p className="mb-2 flex items-center gap-2 text-sm font-semibold"><Video size={15} className="text-emerald-600" /> Google Meet</p>
            {initial.meet_provider === "google" && initial.meet_link ? (
              <p className="text-xs text-slate-600 dark:text-slate-300">Sala generada: <a className="text-brand-600 underline" href={initial.meet_link} target="_blank" rel="noreferrer">{initial.meet_link}</a></p>
            ) : <>
              {meta?.google.connected ? (
                <label className="mb-2 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={f.create_meet} onChange={(e) => set("create_meet", e.target.checked)} />
                  <span>Generar la sala automáticamente<span className="block text-xs text-slate-500">Con su cuenta {meta.google.email}. Google enviará la invitación a los participantes.</span></span></label>
              ) : null}
              {!f.create_meet && <>
                <a href="https://meet.google.com/new" target="_blank" rel="noreferrer" className="btn-accent btn-sm mb-2"><Video size={13} /> Crear sala en Google Meet</a>
                <input className="input" value={f.meet_link} placeholder="Pegue aquí el enlace https://meet.google.com/…" onChange={(e) => set("meet_link", e.target.value)} />
                <p className="mt-1 text-[11px] text-slate-500">Se abre Meet en otra pestaña: copie el enlace de la sala y péguelo aquí.{meta?.google.configured && !meta.google.connected ? " O conecte su cuenta de Google (botón «Google Meet») para generarla sola." : ""}</p>
              </>}
            </>}
          </div>
          <div>
            <p className="label flex items-center gap-1"><Users size={13} /> Participantes</p>
            <div className="relative">
              <input className="input" value={search} placeholder="Buscar usuario o contacto, o escribir un correo" onChange={(e) => setSearch(e.target.value)}
                     onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (matches[0]) add(matches[0]); else if (isEmail) add({ key: `e${search.trim().toLowerCase()}`, email: search.trim().toLowerCase(), name: search.trim() }); } }} />
              {(matches.length > 0 || isEmail) && (
                <div className="absolute z-30 mt-1 w-full card py-1 shadow-xl">
                  {matches.map((o) => <button type="button" key={o.key} onClick={() => add(o)} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-brand-50 dark:hover:bg-slate-800">{o.name}<span className="block text-xs text-slate-400">{o.sub}</span></button>)}
                  {isEmail && !atts.some((a) => a.email === search.trim().toLowerCase()) &&
                    <button type="button" onClick={() => add({ key: `e${search.trim().toLowerCase()}`, email: search.trim().toLowerCase(), name: search.trim() })} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-brand-50 dark:hover:bg-slate-800">Invitar a <b>{search.trim()}</b><span className="block text-xs text-slate-400">correo externo</span></button>}
                </div>
              )}
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <span className="badge bg-brand-100 text-brand-700 dark:bg-brand-900/40 dark:text-brand-200">Usted (organizador)</span>
              {atts.map((a) => (
                <span key={a.key} className="badge gap-1 bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200">{a.name}
                  <button type="button" onClick={() => setAtts((x) => x.filter((y) => y.key !== a.key))} aria-label="Quitar"><X size={11} /></button></span>
              ))}
            </div>
            <p className="mt-2 text-[11px] text-slate-500">Los usuarios de SyStra reciben la invitación y el recordatorio en la campana de notificaciones.</p>
            <label className="mt-2 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={f.send_invitations} onChange={(e) => set("send_invitations", e.target.checked)} />
              <span>Enviar invitación por correo (con archivo .ics){!meta?.mail?.configured && <span className="block text-[11px] text-amber-600">El correo saliente aún no está configurado: las invitaciones quedan en la bandeja de salida y se envían al configurarlo.</span>}</span></label>
          </div>
        </div>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ avisos emergentes globales
/** Se monta en el entorno de trabajo: muestra un aviso (y notificación del navegador) cuando una reunión está por iniciar. */
export function CalendarAlerts() {
  const toast = useToast();
  const q = useQuery({ queryKey: ["calendar-upcoming"], queryFn: () => api.get<CalEvent[]>("/calendar/upcoming", { hours: 72 }), refetchInterval: 60_000, retry: false });
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick((x) => x + 1), 30_000); return () => clearInterval(t); }, []);
  useEffect(() => {
    const now = Date.now();
    const seen: number[] = JSON.parse(localStorage.getItem("systra.cal.alerted") || "[]");
    for (const e of q.data || []) {
      if (e.reminder_minutes === null || e.all_day || e.my_response === "declined" || seen.includes(e.id)) continue;
      const s = new Date(e.start_at).getTime();
      if (s - e.reminder_minutes * 60_000 <= now && s > now - 5 * 60_000) {
        seen.push(e.id);
        const mins = Math.max(0, Math.round((s - now) / 60_000));
        const text = `${e.title} · ${mins <= 1 ? "comienza ahora" : `comienza en ${mins} min`}`;
        toast.info(`📅 ${text}`);
        if ("Notification" in window && Notification.permission === "granted") {
          const n = new Notification("Recordatorio de reunión", { body: text + (e.meet_link ? "\nClic para unirse a Google Meet" : ""), tag: `systra-cal-${e.id}` });
          n.onclick = () => { window.focus(); if (e.meet_link) window.open(e.meet_link, "_blank"); };
        }
      }
    }
    localStorage.setItem("systra.cal.alerted", JSON.stringify(seen.slice(-200)));
  }, [q.data, tick]); // eslint-disable-line
  return null as ReactNode;
}
