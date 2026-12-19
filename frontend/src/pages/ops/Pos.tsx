import { useQuery } from "@tanstack/react-query";
import { Banknote, CreditCard, FileText, History, Lock, Minus, Percent, Plus, Printer, ScanLine, ShieldCheck, Store, Trash2, Undo2, Wallet } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../lib/api";
import { fdate, fdatetime, money, num } from "../../lib/format";
import { useAction, useBanks, usePartners } from "../../lib/hooks";
import { clearUnsaved, useUnsaved } from "../../lib/unsaved";
import { useToast } from "../../lib/toast";
import { Badge, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner } from "../../components/ui";
import { OpsBadge, Product, useProducts, useWarehouses } from "./common";

export function PosSessions() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["pos-sessions"], queryFn: () => api.get<any[]>("/pos/sessions") });
  const sum = useQuery({ queryKey: ["pos-summary"], queryFn: () => api.get<any>("/pos/summary") });
  const banks = useBanks();
  const whs = useWarehouses();
  const [open, setOpen] = useState<any>(null);
  const start = useAction(() => api.post("/pos/sessions", { ...open, opening_cash: Number(open.opening_cash || 0), card_account_id: open.card_account_id || null, warehouse_id: open.warehouse_id || null }),
    { ok: (r) => `Caja abierta: ${r.number}`, invalidate: ["pos-sessions"], onDone: (r) => nav(`/pos/${r.id}`) });
  const cashes = (banks.data || []).filter((b: any) => b.kind === "cash" && b.currency_code === "NIO" && b.active);
  const bankAcc = (banks.data || []).filter((b: any) => b.kind === "bank" && b.active);
  return (
    <div>
      <PageHeader title="Punto de venta" subtitle="Ventas de mostrador con factura, cobro y salida de inventario automáticos; arqueo al cierre"
        actions={<><Link to="/pos/historial" className="btn-secondary"><History size={15} /> Historial de ventas</Link><button className="btn-primary" onClick={() => setOpen({ cash_account_id: cashes[0]?.id, card_account_id: bankAcc[0]?.id, opening_cash: "0" })}><Plus size={15} /> Abrir caja</button></>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3"><Kpi label="Tickets hoy" value={sum.data?.tickets_today ?? "—"} /><Kpi label="Ventas de hoy" value={money(sum.data?.sales_today)} tone="emerald" />
        <Kpi label="Cajas abiertas" value={(q.data || []).filter((s) => s.state === "open").length} tone="amber" /></div>
      {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} onRowClick={(s) => nav(`/pos/${s.id}`)} columns={[
        { key: "number", label: "Sesión", render: (s) => <span className="font-mono text-xs">{s.number}</span> }, { key: "cash_name", label: "Caja" }, { key: "opened_by_name", label: "Cajero" },
        { key: "opened_at", label: "Apertura", render: (s) => fdatetime(s.opened_at) }, { key: "cash_sales", label: "Efectivo", align: "right", render: (s) => num(s.cash_sales) },
        { key: "other_sales", label: "Tarjeta/transf.", align: "right", render: (s) => num(s.other_sales) },
        { key: "difference", label: "Diferencia arqueo", align: "right", render: (s) => s.state === "closed" ? <span className={Number(s.difference) ? "text-rose-600" : "text-emerald-700"}>{num(s.difference)}</span> : "" },
        { key: "state", label: "Estado", render: (s) => <OpsBadge state={s.state} /> }]} />}
      <Modal open={!!open} onClose={() => setOpen(null)} title="Abrir caja" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setOpen(null)}>Cancelar</button><button className="btn-primary" disabled={!open?.cash_account_id || start.isPending} onClick={() => start.mutate(undefined)}>Abrir</button></>}>
        {open && <div className="space-y-3">
          <Field label="Caja (efectivo C$)"><select className="input" value={open.cash_account_id || ""} onChange={(e) => setOpen({ ...open, cash_account_id: Number(e.target.value) })}><option value="">Seleccione…</option>{cashes.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Cuenta para tarjeta / transferencia"><select className="input" value={open.card_account_id || ""} onChange={(e) => setOpen({ ...open, card_account_id: Number(e.target.value) || null })}><option value="">Sin cobros con tarjeta</option>{bankAcc.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Bodega"><select className="input" value={open.warehouse_id || ""} onChange={(e) => setOpen({ ...open, warehouse_id: Number(e.target.value) || null })}><option value="">Bodega principal</option>{whs.data?.filter((w) => w.active).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
          <Field label="Fondo inicial en caja C$"><input className="input text-right" value={open.opening_cash} onChange={(e) => setOpen({ ...open, opening_cash: e.target.value })} /></Field>
          {!cashes.length && <p className="text-sm text-amber-700">Cree primero una caja en córdobas en Tesorería → Cajas y bancos.</p>}
        </div>}
      </Modal>
    </div>
  );
}

type CartLine = { product: Product; quantity: number; discount_pct: number };
const METHOD: Record<string, string> = { cash: "Efectivo", card: "Tarjeta", transfer: "Transferencia", mixed: "Combinado", credit: "Crédito", change: "Cambio" };

function useWalkIn() {
  return usePartners("customer");
}

export function PosScreen() {
  const { id } = useParams();
  const toast = useToast();
  const s = useQuery({ queryKey: ["pos-session", id], queryFn: () => api.get<any>(`/pos/sessions/${id}`) });
  const cfg = useQuery({ queryKey: ["pos-settings"], queryFn: () => api.get<any>("/pos/settings"), staleTime: 60_000 });
  const products = useProducts();
  const customers = useWalkIn();
  const [search, setSearch] = useState("");
  const [cat, setCat] = useState("");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [partnerId, setPartnerId] = useState<number | null>(null);
  const [pay, setPay] = useState<any>(null);
  const [ticket, setTicket] = useState<any>(null);
  const [closing, setClosing] = useState<any>(null);
  const scan = useRef<HTMLInputElement>(null);
  useUnsaved(cart.length > 0);
  const saleable = (products.data || []).filter((p) => p.active && p.kind !== "consumable");
  const cats = useMemo(() => Array.from(new Set(saleable.map((p) => p.category).filter(Boolean))) as string[], [saleable]);
  const term = search.toLowerCase();
  const shown = saleable.filter((p) => (!cat || p.category === cat) && (!term || `${p.code} ${p.name} ${p.barcode || ""}`.toLowerCase().includes(term)));
  const inCart = (pid: number) => cart.find((x) => x.product.id === pid)?.quantity || 0;
  const add = (p: Product, q = 1) => {
    if (p.kind === "product" && inCart(p.id) + q > Number(p.qty_on_hand)) { toast.error(new Error(`Existencia insuficiente de ${p.name} (${num(p.qty_on_hand)} disponibles)`)); return; }
    setCart((c) => { const i = c.findIndex((x) => x.product.id === p.id); return i >= 0 ? c.map((x, j) => (j === i ? { ...x, quantity: x.quantity + q } : x)) : [...c, { product: p, quantity: q, discount_pct: 0 }]; });
  };
  const ivaRate = (p: Product) => (p.sale_tax_codes || []).includes("IVA-15") ? 0.15 : 0;
  const lineTotal = (l: CartLine) => { const sub = Math.round(l.quantity * Number(l.product.sale_price) * (1 - l.discount_pct / 100) * 100) / 100; return sub + Math.round(sub * ivaRate(l.product) * 100) / 100; };
  const total = Math.round(cart.reduce((s, l) => s + lineTotal(l), 0) * 100) / 100;
  const maxDisc = Math.max(0, ...cart.map((l) => l.discount_pct));
  const maxAllowed = Number(cfg.data?.max_discount_pct ?? 10);
  const discNeedsAuth = maxDisc > maxAllowed && !cfg.data?.can_discount;
  const onScan = (code: string) => {
    const p = saleable.find((x) => x.barcode === code || x.code.toLowerCase() === code.toLowerCase()) || (shown.length === 1 ? shown[0] : null);
    if (p) { add(p); setSearch(""); } else toast.error(new Error(`No se encontró el código ${code}`));
  };
  const paid = pay ? ["cash", "card", "transfer"].reduce((s2, k) => s2 + Number(pay[k] || 0), 0) : 0;
  const nonCash = pay ? Number(pay.card || 0) + Number(pay.transfer || 0) : 0;
  const change = pay ? Math.max(0, Math.round((Number(pay.cash || 0) - Math.max(0, total - nonCash)) * 100) / 100) : 0;
  const pending = Math.max(0, Math.round((total - paid) * 100) / 100);
  const credit = !!pay?.credit;
  const needAuth = discNeedsAuth || (credit && pending > 0 && !cfg.data?.can_credit);
  const sell = useAction(() => api.post(`/pos/sessions/${id}/orders`, {
    partner_id: partnerId, credit: credit && pending > 0,
    payments: ["cash", "card", "transfer"].filter((k) => Number(pay[k] || 0) > 0).map((k) => ({ method: k, amount: Number(pay[k]) })),
    authorization: needAuth ? { email: pay.auth_email, password: pay.auth_password } : null,
    lines: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity, discount_pct: l.discount_pct })) }),
    { ok: (r) => `Ticket ${r.number} registrado${Number(r.change) ? ` · cambio C$ ${num(r.change)}` : ""}`, invalidate: ["pos-session", "products", "pos-orders"],
      onDone: (r) => { clearUnsaved(); setCart([]); setPartnerId(null); setPay(null); setTicket(r); scan.current?.focus(); } });
  const close = useAction(() => api.post(`/pos/sessions/${id}/close`, { counted_cash: Number(closing.counted || 0), notes: closing.notes }),
    { ok: (r) => `Caja cerrada. Diferencia C$ ${num(r.difference)}`, invalidate: ["pos-session", "pos-sessions"], onDone: () => setClosing(null) });
  useEffect(() => { scan.current?.focus(); }, [s.data?.id]);
  if (s.isLoading || !s.data) return <Spinner />;
  const ses = s.data;
  if (ses.state !== "open") return (
    <div>
      <PageHeader title={`Sesión ${ses.number}`} subtitle={`${ses.cash_name} · cerrada ${fdatetime(ses.closed_at)}`} actions={<Link to="/pos" className="btn-secondary">Volver</Link>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4"><Kpi label="Fondo inicial" value={money(ses.opening_cash)} /><Kpi label="Ventas en efectivo" value={money(ses.cash_sales)} />
        <Kpi label="Efectivo esperado / contado" value={`${num(ses.expected_cash)} / ${num(ses.counted_cash)}`} />
        <Kpi label={Number(ses.difference) > 0 ? "Sobrante" : Number(ses.difference) < 0 ? "Faltante" : "Diferencia"} value={money(ses.difference)} tone={Number(ses.difference) ? "rose" : "emerald"} /></div>
      <Tickets orders={ses.orders} onOpen={setTicket} />
      {ticket && <TicketModal id={ticket.id} onClose={() => setTicket(null)} />}
    </div>
  );
  const cust = (customers.data || []).find((c) => c.id === partnerId);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_400px]">
      <div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <div className="relative flex-1"><ScanLine size={16} className="absolute left-3 top-2.5 text-slate-400" />
            <input ref={scan} className="input pl-9" placeholder="Escanee el código de barras o busque por nombre o código…" value={search} onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && search.trim()) onScan(search.trim()); }} /></div>
          <Link to={`/pos/historial?sesion=${ses.id}`} className="btn-secondary"><History size={15} /> Historial</Link>
          <button className="btn-secondary" onClick={() => setClosing({ counted: "", notes: "" })}><Lock size={15} /> Cerrar caja</button>
        </div>
        <div className="mb-3 flex flex-wrap gap-1.5">{["", ...cats].map((c) => <button key={c} className={`rounded-full px-3 py-1 text-xs ${cat === c ? "bg-brand-600 text-white" : "bg-slate-100 dark:bg-slate-800"}`} onClick={() => setCat(c)}>{c || "Todos"}</button>)}</div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
          {shown.map((p) => {
            const out = p.kind === "product" && Number(p.qty_on_hand) - inCart(p.id) <= 0;
            return <button key={p.id} onClick={() => add(p)} disabled={out}
              className="card relative flex h-32 flex-col justify-between overflow-hidden p-3 text-left transition hover:ring-2 hover:ring-brand-400 disabled:opacity-40">
              <span className="flex items-start gap-2">
                {p.image ? <img src={p.image} alt="" className="h-10 w-10 shrink-0 rounded-lg object-cover" /> : <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-sm font-semibold text-slate-500 dark:bg-slate-800">{p.name.slice(0, 2).toUpperCase()}</span>}
                <span className="line-clamp-3 text-sm font-medium leading-tight">{p.name}</span>
              </span>
              <span className="flex items-end justify-between"><b className="tabular-nums">{money(Number(p.sale_price) * (1 + ivaRate(p)))}</b>
                {p.kind === "product" ? <span className={`text-[11px] ${out ? "text-rose-600" : "text-slate-500"}`}>{num(Number(p.qty_on_hand) - inCart(p.id))} disp.</span> : <span className="text-[11px] text-slate-400">Servicio</span>}</span>
              {inCart(p.id) > 0 && <span className="absolute right-2 top-2 rounded-full bg-brand-600 px-1.5 text-[11px] font-semibold text-white">{inCart(p.id)}</span>}
            </button>;
          })}
          {!shown.length && <p className="col-span-full py-10 text-center text-sm text-slate-400">Sin productos que coincidan.</p>}
        </div>
      </div>
      <div className="card flex h-fit flex-col p-4 lg:sticky lg:top-20">
        <div className="mb-2 flex items-center justify-between"><h3 className="font-semibold">Ticket</h3><span className="text-xs text-slate-500">{ses.number} · {ses.cash_name}</span></div>
        <Field label="Cliente"><SearchSelect items={customers.data || []} value={partnerId} placeholder="Cliente de contado" label={(c) => `${c.name}${c.ruc ? ` · ${c.ruc}` : ""}`} onChange={(v) => setPartnerId(v)} /></Field>
        {cust && Number(cust.credit_limit) > 0 && <p className="mt-1 text-[11px] text-slate-500">Límite de crédito {money(cust.credit_limit)} · saldo {money(cust.receivable)}</p>}
        <div className="mt-3 max-h-[45vh] flex-1 space-y-2 overflow-y-auto">
          {!cart.length && <p className="py-8 text-center text-sm text-slate-400">Agregue productos tocándolos o escaneándolos</p>}
          {cart.map((l, i) => <div key={l.product.id} className="border-b border-slate-100 pb-2 text-sm dark:border-slate-800">
            <div className="flex items-center gap-2">
              <div className="min-w-0 flex-1"><p className="truncate">{l.product.name}</p><p className="text-xs text-slate-500">{money(l.product.sale_price)} + IVA</p></div>
              <button className="btn-ghost btn-sm" onClick={() => setCart(cart.map((x, j) => (j === i ? { ...x, quantity: Math.max(1, x.quantity - 1) } : x)))}><Minus size={12} /></button>
              <input className="w-12 rounded border border-slate-200 bg-transparent text-center tabular-nums dark:border-slate-700" value={l.quantity}
                onChange={(e) => { const v = Math.max(1, Number(e.target.value) || 1); if (l.product.kind === "product" && v > Number(l.product.qty_on_hand)) { toast.error(new Error(`Solo hay ${num(l.product.qty_on_hand)} disponibles`)); return; } setCart(cart.map((x, j) => (j === i ? { ...x, quantity: v } : x))); }} />
              <button className="btn-ghost btn-sm" onClick={() => add(l.product)}><Plus size={12} /></button>
              <span className="w-20 text-right tabular-nums">{num(lineTotal(l))}</span>
              <button className="btn-ghost btn-sm text-rose-600" onClick={() => setCart(cart.filter((_, j) => j !== i))}><Trash2 size={12} /></button>
            </div>
            <label className="mt-1 flex items-center gap-1 text-[11px] text-slate-500"><Percent size={11} /> Descuento
              <input className={`w-14 rounded border bg-transparent px-1 text-right ${l.discount_pct > maxAllowed ? "border-amber-400" : "border-slate-200 dark:border-slate-700"}`} value={l.discount_pct || ""}
                onChange={(e) => setCart(cart.map((x, j) => (j === i ? { ...x, discount_pct: Math.min(100, Math.max(0, Number(e.target.value) || 0)) } : x)))} /> %
              {l.discount_pct > maxAllowed && <span className="text-amber-700">requiere autorización (límite {maxAllowed}%)</span>}</label>
          </div>)}
        </div>
        <div className="mt-3 flex justify-between text-2xl font-bold"><span>Total</span><span className="tabular-nums">{money(total)}</span></div>
        <div className="mt-3 grid grid-cols-3 gap-2">
          <button className="btn-primary justify-center py-3" disabled={!cart.length} onClick={() => setPay({ cash: "", card: "", transfer: "", credit: false })}><Banknote size={16} /> Efectivo</button>
          <button className="btn-secondary justify-center py-3" disabled={!cart.length || !ses.card_account_id} onClick={() => setPay({ card: String(total), cash: "", transfer: "" })}><CreditCard size={16} /> Tarjeta</button>
          <button className="btn-secondary justify-center py-3" disabled={!cart.length} onClick={() => setPay({ cash: "", card: "", transfer: "", split: true })}><Wallet size={16} /> Otros</button>
        </div>
        <div className="mt-3 text-xs text-slate-500">Efectivo esperado en caja: <b>{money(ses.expected_cash)}</b> · {ses.orders.length} tickets</div>
        {ses.orders.length > 0 && <button className="btn-ghost btn-sm mt-1" onClick={() => setTicket(ses.orders[0])}><Printer size={13} /> Último ticket</button>}
      </div>
      <Modal open={!!pay} onClose={() => setPay(null)} title={`Cobrar ${money(total)}`}
        footer={<><button className="btn-secondary" onClick={() => setPay(null)}>Cancelar</button>
          <button className="btn-primary" disabled={sell.isPending || (pending > 0 && !credit) || (needAuth && (!pay?.auth_email || !pay?.auth_password))} onClick={() => sell.mutate(undefined)}>
            {credit && pending > 0 ? `Registrar (${money(pending)} a crédito)` : "Confirmar cobro"}</button></>}>
        {pay && <div className="space-y-3 text-sm">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Efectivo"><input className="input text-right text-lg" autoFocus={!pay.card} value={pay.cash} placeholder="0.00" onChange={(e) => setPay({ ...pay, cash: e.target.value })} /></Field>
            <Field label="Tarjeta"><input className="input text-right text-lg" disabled={!ses.card_account_id} value={pay.card} placeholder="0.00" onChange={(e) => setPay({ ...pay, card: e.target.value })} /></Field>
            <Field label="Transferencia"><input className="input text-right text-lg" disabled={!ses.card_account_id} value={pay.transfer} placeholder="0.00" onChange={(e) => setPay({ ...pay, transfer: e.target.value })} /></Field>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-secondary btn-sm" onClick={() => setPay({ ...pay, cash: String(Math.max(0, Math.round((total - nonCash) * 100) / 100)) })}>Exacto</button>
            {[100, 200, 500, 1000].map((v) => <button key={v} className="btn-secondary btn-sm" onClick={() => setPay({ ...pay, cash: String(v) })}>C$ {v}</button>)}
          </div>
          <div className="grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-3 text-center dark:bg-slate-800/50">
            <p><span className="block text-xs text-slate-500">Recibido</span><b>{money(paid)}</b></p>
            <p><span className="block text-xs text-slate-500">Pendiente</span><b className={pending ? "text-amber-700" : ""}>{money(pending)}</b></p>
            <p><span className="block text-xs text-slate-500">Cambio</span><b className="text-emerald-700">{money(change)}</b></p>
          </div>
          {cfg.data?.allow_credit !== false && <label className={`flex items-center gap-2 ${!partnerId ? "text-slate-400" : ""}`}>
            <input type="checkbox" disabled={!partnerId} checked={credit} onChange={(e) => setPay({ ...pay, credit: e.target.checked })} />
            Dejar el saldo pendiente a crédito del cliente {!partnerId && "(seleccione un cliente registrado)"}</label>}
          {needAuth && <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 dark:border-amber-800 dark:bg-amber-900/20">
            <p className="mb-2 flex items-center gap-1.5 font-medium text-amber-800 dark:text-amber-200"><ShieldCheck size={15} /> Autorización de supervisor requerida
              ({[discNeedsAuth && `descuento de ${maxDisc}%`, credit && pending > 0 && !cfg.data?.can_credit && "venta a crédito"].filter(Boolean).join(" y ")})</p>
            <div className="grid gap-2 sm:grid-cols-2">
              <input className="input" placeholder="Correo del supervisor" autoComplete="off" value={pay.auth_email || ""} onChange={(e) => setPay({ ...pay, auth_email: e.target.value })} />
              <input className="input" type="password" placeholder="Contraseña" autoComplete="new-password" value={pay.auth_password || ""} onChange={(e) => setPay({ ...pay, auth_password: e.target.value })} />
            </div>
          </div>}
          <p className="text-xs text-slate-500">El ticket genera la factura (documento fiscal), el cobro por cada forma de pago y la salida de inventario. No emita otra factura por esta venta.</p>
        </div>}
      </Modal>
      <Modal open={!!closing} onClose={() => setClosing(null)} title="Cierre y arqueo de caja" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setClosing(null)}>Cancelar</button><button className="btn-danger" disabled={close.isPending} onClick={() => close.mutate(undefined)}>Cerrar caja</button></>}>
        {closing && <div className="space-y-3 text-sm">
          <p>Fondo inicial {money(ses.opening_cash)} + ventas en efectivo {money(ses.cash_sales)} (neto de reembolsos) = <b>{money(ses.expected_cash)}</b> esperado.</p>
          <p className="text-xs text-slate-500">Tarjeta y transferencias de la sesión: {money(ses.other_sales)}</p>
          <Field label="Efectivo contado"><input className="input text-right text-lg" autoFocus value={closing.counted} onChange={(e) => setClosing({ ...closing, counted: e.target.value })} /></Field>
          {closing.counted !== "" && (() => { const diff = Number(closing.counted) - Number(ses.expected_cash); return <p>{diff > 0 ? "Sobrante" : diff < 0 ? "Faltante" : "Diferencia"}: <b className={diff ? "text-rose-600" : "text-emerald-700"}>{money(diff)}</b> (se contabiliza como sobrante o faltante de caja)</p>; })()}
          <Field label="Observaciones"><input className="input" value={closing.notes} onChange={(e) => setClosing({ ...closing, notes: e.target.value })} /></Field>
        </div>}
      </Modal>
      {ticket && <TicketModal id={ticket.id} onClose={() => setTicket(null)} />}
    </div>
  );
}

const OSTATE: Record<string, [string, "emerald" | "amber" | "rose" | "sky" | "slate"]> = { paid: ["Pagado", "emerald"], credit: ["A crédito", "amber"], refunded: ["Devuelto", "rose"], partial_ref: ["Devolución parcial", "sky"], cancelled: ["Anulado", "slate"] };

function Tickets({ orders, onOpen }: { orders: any[]; onOpen: (o: any) => void }) {
  return <DataTable rows={orders} onRowClick={onOpen} columns={[
    { key: "number", label: "Ticket", render: (o) => <span className="font-mono text-xs">{o.number}</span> },
    { key: "date", label: "Fecha", render: (o) => fdate(o.date) },
    { key: "partner_name", label: "Cliente" },
    { key: "invoice_number", label: "Factura", render: (o) => <span className="font-mono text-xs">{o.fiscal_number || o.invoice_number}</span> },
    { key: "payment_method", label: "Pago", render: (o) => METHOD[o.payment_method] || o.payment_method },
    { key: "cashier", label: "Cajero" },
    { key: "amount_total", label: "Total", align: "right", render: (o) => num(o.amount_total) },
    { key: "state", label: "Estado", render: (o) => <Badge color={OSTATE[o.state]?.[1] || "slate"}>{OSTATE[o.state]?.[0] || o.state}</Badge> }]} />;
}

export function PosHistory() {
  const [sp] = useSearchParams();
  const [f, setF] = useState({ q: "", date_from: "", date_to: "", state: "", session_id: sp.get("sesion") || "" });
  const q = useQuery({ queryKey: ["pos-orders", f], queryFn: () => api.get<any[]>("/pos/orders", f) });
  const [ticket, setTicket] = useState<any>(null);
  const total = (q.data || []).filter((o) => o.state !== "cancelled").reduce((s, o) => s + Number(o.amount_total), 0);
  return (
    <div>
      <PageHeader title="Historial de ventas del punto de venta" subtitle="Tickets emitidos, formas de pago, facturas y devoluciones"
        actions={<Link to="/pos" className="btn-secondary"><Store size={15} /> Sesiones de caja</Link>} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-4">
        <input className="input" placeholder="Ticket o cliente" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        <select className="input" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })}><option value="">Todos los estados</option>{Object.entries(OSTATE).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
      </div>
      <div className="mb-3 grid gap-3 sm:grid-cols-2"><Kpi label="Tickets" value={q.data?.length ?? "…"} /><Kpi label="Total vendido" value={money(total)} tone="accent" /></div>
      {q.isLoading ? <Spinner /> : <Tickets orders={q.data || []} onOpen={setTicket} />}
      {ticket && <TicketModal id={ticket.id} onClose={() => { setTicket(null); q.refetch(); }} />}
    </div>
  );
}

function TicketModal({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["pos-order", id], queryFn: () => api.get<any>(`/pos/orders/${id}`) });
  const cfg = useQuery({ queryKey: ["pos-settings"], queryFn: () => api.get<any>("/pos/settings"), staleTime: 60_000 });
  const [ret, setRet] = useState(false);
  const t = q.data;
  const printTicket = () => {
    const el = document.getElementById("pos-ticket");
    if (!el) return;
    const w = window.open("", "_blank", "width=360,height=640");
    if (!w) { window.print(); return; }
    w.document.write(`<html><head><title>${t.number}</title><style>body{font-family:monospace;font-size:12px;margin:8px;width:280px}.r{display:flex;justify-content:space-between}.c{text-align:center}.b{font-weight:bold}hr{border:0;border-top:1px dashed #000}</style></head><body>${el.innerHTML}</body></html>`);
    w.document.close(); w.focus(); w.print(); w.close();
  };
  return (
    <Modal open onClose={onClose} title={`Ticket ${t?.number || ""}`} size="sm"
      footer={<>
        {t && cfg.data?.can_return !== false && !["refunded", "cancelled"].includes(t.state) && <button className="btn-secondary" onClick={() => setRet(true)}><Undo2 size={15} /> Devolución</button>}
        {t?.invoice_id && <Link className="btn-secondary" to={`/facturas/${t.invoice_id}/imprimir`}><FileText size={15} /> Factura</Link>}
        <button className="btn-primary" onClick={printTicket}><Printer size={15} /> Imprimir ticket</button></>}>
      {!t ? <Spinner /> : <div id="pos-ticket" className="mx-auto max-w-[300px] font-mono text-xs">
        <p className="c b text-center font-bold">{t.company}</p><p className="c text-center">RUC {t.company_ruc}</p><p className="c text-center">{t.company_address}</p>{t.company_phone && <p className="c text-center">Tel. {t.company_phone}</p>}
        <p className="mt-2">Ticket {t.number}<br />Factura {t.fiscal_number || t.invoice_number}<br />{fdate(t.date)} · Caja {t.session_number}<br />Cliente: {t.partner_name}{t.partner_ruc ? ` · RUC ${t.partner_ruc}` : ""}<br />Cajero: {t.cashier}</p>
        <hr className="my-1 border-dashed" />
        {t.lines.map((l: any, i: number) => <div key={i}><div>{l.name}</div><div className="r flex justify-between"><span>{num(l.quantity)} x {num(l.unit_price)}{Number(l.discount_pct) ? ` -${num(l.discount_pct)}%` : ""}</span><span>{num(Number(l.quantity) * Number(l.unit_price) * (1 - Number(l.discount_pct) / 100))}</span></div></div>)}
        <hr className="my-1 border-dashed" />
        <div className="r flex justify-between"><span>Subtotal</span><span>{num(t.amount_untaxed)}</span></div><div className="r flex justify-between"><span>IVA</span><span>{num(t.amount_tax)}</span></div>
        <div className="r b flex justify-between font-bold"><span>TOTAL C$</span><span>{num(t.amount_total)}</span></div>
        {(t.payments || []).map((p: any, i: number) => <div key={i} className="r flex justify-between"><span>{METHOD[p.method] || p.method}</span><span>{num(p.amount)}</span></div>)}
        {Number(t.invoice_residual) > 0 && <div className="r flex justify-between"><span>Saldo a crédito</span><span>{num(t.invoice_residual)}</span></div>}
        {t.authorized_by_name && <p className="mt-1">Autorizado por: {t.authorized_by_name}</p>}
        {OSTATE[t.state] && t.state !== "paid" && <p className="c mt-1 text-center font-bold">[{OSTATE[t.state][0].toUpperCase()}]</p>}
        <p className="c mt-2 text-center">¡Gracias por su compra!</p>
      </div>}
      {ret && t && <PosReturnModal order={t} onClose={() => { setRet(false); q.refetch(); }} />}
    </Modal>
  );
}

function PosReturnModal({ order, onClose }: { order: any; onClose: () => void }) {
  const open = useQuery({ queryKey: ["pos-sessions", "open"], queryFn: () => api.get<any[]>("/pos/sessions", { state: "open" }) });
  const cfg = useQuery({ queryKey: ["pos-settings"], queryFn: () => api.get<any>("/pos/settings"), staleTime: 60_000 });
  const [qty, setQty] = useState<Record<number, string>>({});
  const [cond, setCond] = useState<Record<number, string>>({});
  const [h, setH] = useState<any>({ refund_method: "cash", reason: "return", notes: "", session_id: "", email: "", password: "" });
  const lines = order.lines.filter((l: any) => qty[l.product_id] && Number(qty[l.product_id]) > 0);
  const needAuth = !cfg.data?.can_return;
  const save = useAction(() => api.post(`/pos/orders/${order.id}/return`, {
    lines: lines.map((l: any) => ({ product_id: l.product_id, quantity: Number(qty[l.product_id]), condition: cond[l.product_id] || "good" })),
    reason: h.reason, notes: h.notes || null, refund_method: h.refund_method, session_id: h.session_id ? Number(h.session_id) : null,
    authorization: needAuth ? { email: h.email, password: h.password } : null,
  }), { ok: (r) => `Devolución ${r.number} registrada`, invalidate: ["pos-orders", "pos-session", "products", "returns"], onDone: onClose });
  return (
    <Modal open onClose={onClose} title={`Devolución del ticket ${order.number}`} size="lg"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancelar</button><button className="btn-primary" disabled={!lines.length || save.isPending || (needAuth && (!h.email || !h.password))} onClick={() => save.mutate(undefined)}>Registrar devolución</button></>}>
      <table className="min-w-full text-sm">
        <thead><tr><th className="th">Producto</th><th className="th text-right">Vendido</th><th className="th text-right">Devolver</th><th className="th">Estado</th></tr></thead>
        <tbody>{order.lines.map((l: any) => (
          <tr key={l.product_id}><td className="td">{l.name}</td><td className="td num">{num(l.quantity)}</td>
            <td className="td w-24"><input className="input text-right" value={qty[l.product_id] || ""} onChange={(e) => setQty({ ...qty, [l.product_id]: e.target.value })} /></td>
            <td className="td w-40"><select className="input" value={cond[l.product_id] || "good"} onChange={(e) => setCond({ ...cond, [l.product_id]: e.target.value })}><option value="good">Buen estado</option><option value="damaged">Dañado</option></select></td></tr>
        ))}</tbody>
      </table>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field label="Reembolso"><select className="input" value={h.refund_method} onChange={(e) => setH({ ...h, refund_method: e.target.value })}>
          <option value="cash">Efectivo de la caja</option><option value="card">Reverso a tarjeta</option><option value="transfer">Transferencia</option><option value="credit">Saldo a favor (nota de crédito)</option></select></Field>
        {h.refund_method !== "credit" && <Field label="Desde la caja abierta"><select className="input" value={h.session_id} onChange={(e) => setH({ ...h, session_id: e.target.value })}>
          <option value="">Sesión del ticket</option>{(open.data || []).map((s: any) => <option key={s.id} value={s.id}>{s.number} · {s.cash_name}</option>)}</select></Field>}
        <Field label="Motivo"><select className="input" value={h.reason} onChange={(e) => setH({ ...h, reason: e.target.value })}>
          <option value="return">Devolución de mercadería</option><option value="damaged">Producto dañado</option><option value="billing_error">Error de facturación</option><option value="other">Otro motivo</option></select></Field>
        <Field label="Observaciones" className="sm:col-span-3"><input className="input" value={h.notes} onChange={(e) => setH({ ...h, notes: e.target.value })} /></Field>
      </div>
      {needAuth && <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-800 dark:bg-amber-900/20">
        <p className="mb-2 flex items-center gap-1.5 font-medium text-amber-800 dark:text-amber-200"><ShieldCheck size={15} /> La devolución requiere autorización de un supervisor</p>
        <div className="grid gap-2 sm:grid-cols-2"><input className="input" placeholder="Correo del supervisor" autoComplete="off" value={h.email} onChange={(e) => setH({ ...h, email: e.target.value })} />
          <input className="input" type="password" placeholder="Contraseña" autoComplete="new-password" value={h.password} onChange={(e) => setH({ ...h, password: e.target.value })} /></div>
      </div>}
      <p className="mt-2 text-xs text-slate-500">Se registra el reingreso a bodega (o a averías si está dañado), la nota de crédito sobre la factura del ticket y el reembolso.</p>
    </Modal>
  );
}
