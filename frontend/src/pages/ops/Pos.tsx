import { useQuery } from "@tanstack/react-query";
import { Banknote, CreditCard, Lock, Minus, Plus, Printer, ScanLine, Store, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../lib/api";
import { fdatetime, money, num } from "../../lib/format";
import { useAction, useBanks } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import { DataTable, Field, Kpi, Modal, PageHeader, Spinner } from "../../components/ui";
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
      <PageHeader title="Punto de venta" subtitle="Ventas de mostrador con factura, cobro y salida de inventario automáticos; arqueo al cierre" icon={<Store size={20} />}
        actions={<button className="btn-primary" onClick={() => setOpen({ cash_account_id: cashes[0]?.id, card_account_id: bankAcc[0]?.id, opening_cash: "0" })}><Plus size={15} /> Abrir caja</button>} />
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

export function PosScreen() {
  const { id } = useParams();
  const toast = useToast();
  const s = useQuery({ queryKey: ["pos-session", id], queryFn: () => api.get<any>(`/pos/sessions/${id}`) });
  const products = useProducts();
  const [search, setSearch] = useState("");
  const [cat, setCat] = useState("");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [pay, setPay] = useState<any>(null);
  const [ticket, setTicket] = useState<any>(null);
  const [closing, setClosing] = useState<any>(null);
  const scan = useRef<HTMLInputElement>(null);
  const saleable = (products.data || []).filter((p) => p.active && p.kind !== "consumable");
  const cats = useMemo(() => Array.from(new Set(saleable.map((p) => p.category).filter(Boolean))) as string[], [saleable]);
  const shown = saleable.filter((p) => (!cat || p.category === cat) && (!search || `${p.code} ${p.name} ${p.barcode}`.toLowerCase().includes(search.toLowerCase())));
  const add = (p: Product, q = 1) => setCart((c) => { const i = c.findIndex((x) => x.product.id === p.id); return i >= 0 ? c.map((x, j) => (j === i ? { ...x, quantity: x.quantity + q } : x)) : [...c, { product: p, quantity: q, discount_pct: 0 }]; });
  const ivaRate = (p: Product) => (p.sale_tax_codes || []).includes("IVA-15") ? 0.15 : 0;
  const lineTotal = (l: CartLine) => { const sub = Math.round(l.quantity * Number(l.product.sale_price) * (1 - l.discount_pct / 100) * 100) / 100; return sub + Math.round(sub * ivaRate(l.product) * 100) / 100; };
  const total = Math.round(cart.reduce((s, l) => s + lineTotal(l), 0) * 100) / 100;
  const onScan = (code: string) => {
    const p = saleable.find((x) => x.barcode === code || x.code === code);
    if (p) { add(p); setSearch(""); } else toast.error(new Error(`No se encontró el código ${code}`));
  };
  const sell = useAction(() => api.post(`/pos/sessions/${id}/orders`, { payment_method: pay.method, amount_paid: pay.method === "cash" ? Number(pay.paid || total) : null,
    lines: cart.map((l) => ({ product_id: l.product.id, quantity: l.quantity, discount_pct: l.discount_pct })) }),
    { ok: (r) => `Ticket ${r.number} cobrado${Number(r.change) ? ` · cambio C$ ${num(r.change)}` : ""}`, invalidate: ["pos-session", "products"], onDone: (r) => { setCart([]); setPay(null); setTicket(r); scan.current?.focus(); } });
  const close = useAction(() => api.post(`/pos/sessions/${id}/close`, { counted_cash: Number(closing.counted || 0), notes: closing.notes }),
    { ok: (r) => `Caja cerrada. Diferencia C$ ${num(r.difference)}`, invalidate: ["pos-session", "pos-sessions"], onDone: () => setClosing(null) });
  useEffect(() => { scan.current?.focus(); }, [s.data?.id]);
  if (s.isLoading || !s.data) return <Spinner />;
  const ses = s.data;
  if (ses.state !== "open") return (
    <div>
      <PageHeader title={`Sesión ${ses.number}`} subtitle={`${ses.cash_name} · cerrada ${fdatetime(ses.closed_at)}`} icon={<Store size={20} />} actions={<Link to="/pos" className="btn-secondary">Volver</Link>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4"><Kpi label="Fondo inicial" value={money(ses.opening_cash)} /><Kpi label="Ventas en efectivo" value={money(ses.cash_sales)} />
        <Kpi label="Efectivo esperado / contado" value={`${num(ses.expected_cash)} / ${num(ses.counted_cash)}`} /><Kpi label="Diferencia" value={money(ses.difference)} tone={Number(ses.difference) ? "rose" : "emerald"} /></div>
      <Tickets orders={ses.orders} onOpen={setTicket} />
      {ticket && <TicketModal id={ticket.id} onClose={() => setTicket(null)} />}
    </div>
  );
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
      <div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <div className="relative flex-1"><ScanLine size={16} className="absolute left-3 top-2.5 text-slate-400" />
            <input ref={scan} className="input pl-9" placeholder="Escanee el código de barras o busque el producto…" value={search} onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && search.trim()) onScan(search.trim()); }} /></div>
          <button className="btn-secondary" onClick={() => setClosing({ counted: "", notes: "" })}><Lock size={15} /> Cerrar caja</button>
        </div>
        <div className="mb-3 flex flex-wrap gap-1.5">{["", ...cats].map((c) => <button key={c} className={`rounded-full px-3 py-1 text-xs ${cat === c ? "bg-brand-600 text-white" : "bg-slate-100 dark:bg-slate-800"}`} onClick={() => setCat(c)}>{c || "Todos"}</button>)}</div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
          {shown.map((p) => <button key={p.id} onClick={() => add(p)} disabled={p.kind === "product" && Number(p.qty_on_hand) <= 0}
            className="card flex h-28 flex-col justify-between p-3 text-left transition hover:ring-2 hover:ring-brand-400 disabled:opacity-40">
            <span className="line-clamp-2 text-sm font-medium">{p.name}</span>
            <span className="flex items-end justify-between"><b className="tabular-nums">{money(Number(p.sale_price) * (1 + ivaRate(p)))}</b>{p.kind === "product" && <span className="text-[11px] text-slate-500">{num(p.qty_on_hand)} disp.</span>}</span>
          </button>)}
        </div>
      </div>
      <div className="card flex h-fit flex-col p-4 lg:sticky lg:top-20">
        <div className="mb-2 flex items-center justify-between"><h3 className="font-semibold">Ticket</h3><span className="text-xs text-slate-500">{ses.number} · {ses.cash_name}</span></div>
        <div className="max-h-[50vh] flex-1 space-y-2 overflow-y-auto">
          {!cart.length && <p className="py-8 text-center text-sm text-slate-400">Agregue productos tocándolos o escaneándolos</p>}
          {cart.map((l, i) => <div key={l.product.id} className="flex items-center gap-2 border-b border-slate-100 pb-2 text-sm dark:border-slate-800">
            <div className="min-w-0 flex-1"><p className="truncate">{l.product.name}</p><p className="text-xs text-slate-500">{money(l.product.sale_price)} {l.discount_pct ? `· -${l.discount_pct}%` : ""}</p></div>
            <button className="btn-ghost btn-sm" onClick={() => setCart(cart.map((x, j) => (j === i ? { ...x, quantity: Math.max(1, x.quantity - 1) } : x)))}><Minus size={12} /></button>
            <span className="w-8 text-center tabular-nums">{l.quantity}</span>
            <button className="btn-ghost btn-sm" onClick={() => setCart(cart.map((x, j) => (j === i ? { ...x, quantity: x.quantity + 1 } : x)))}><Plus size={12} /></button>
            <span className="w-20 text-right tabular-nums">{num(lineTotal(l))}</span>
            <button className="btn-ghost btn-sm text-rose-600" onClick={() => setCart(cart.filter((_, j) => j !== i))}><Trash2 size={12} /></button>
          </div>)}
        </div>
        <div className="mt-3 flex justify-between text-2xl font-bold"><span>Total</span><span className="tabular-nums">{money(total)}</span></div>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <button className="btn-primary justify-center py-3" disabled={!cart.length} onClick={() => setPay({ method: "cash", paid: "" })}><Banknote size={16} /> Efectivo</button>
          <button className="btn-secondary justify-center py-3" disabled={!cart.length || !ses.card_account_id} onClick={() => setPay({ method: "card" })}><CreditCard size={16} /> Tarjeta</button>
        </div>
        <div className="mt-3 text-xs text-slate-500">Efectivo esperado en caja: <b>{money(ses.expected_cash)}</b> · {ses.orders.length} tickets</div>
        {ses.orders.length > 0 && <button className="btn-ghost btn-sm mt-1" onClick={() => setTicket(ses.orders[0])}><Printer size={13} /> Último ticket</button>}
      </div>
      <Modal open={!!pay} onClose={() => setPay(null)} title={pay?.method === "cash" ? "Cobro en efectivo" : "Cobro con tarjeta"} size="sm"
        footer={<><button className="btn-secondary" onClick={() => setPay(null)}>Cancelar</button><button className="btn-primary" disabled={sell.isPending} onClick={() => sell.mutate(undefined)}>Cobrar {money(total)}</button></>}>
        {pay?.method === "cash" ? <div className="space-y-3">
          <Field label="Efectivo recibido"><input className="input text-right text-xl" autoFocus value={pay.paid} placeholder={String(total)} onChange={(e) => setPay({ ...pay, paid: e.target.value })} /></Field>
          <div className="flex flex-wrap gap-2">{[100, 200, 500, 1000].map((v) => <button key={v} className="btn-secondary btn-sm" onClick={() => setPay({ ...pay, paid: String(v) })}>C$ {v}</button>)}</div>
          <p className="text-lg">Cambio: <b>{money(Math.max(Number(pay.paid || total) - total, 0))}</b></p>
        </div> : <p className="text-sm">Se registrará el cobro en la cuenta bancaria configurada para tarjetas.</p>}
      </Modal>
      <Modal open={!!closing} onClose={() => setClosing(null)} title="Cierre y arqueo de caja" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setClosing(null)}>Cancelar</button><button className="btn-danger" disabled={close.isPending} onClick={() => close.mutate(undefined)}>Cerrar caja</button></>}>
        {closing && <div className="space-y-3 text-sm">
          <p>Fondo inicial {money(ses.opening_cash)} + ventas en efectivo {money(ses.cash_sales)} = <b>{money(ses.expected_cash)}</b> esperado.</p>
          <Field label="Efectivo contado"><input className="input text-right text-lg" autoFocus value={closing.counted} onChange={(e) => setClosing({ ...closing, counted: e.target.value })} /></Field>
          {closing.counted !== "" && <p>Diferencia: <b className={Number(closing.counted) - Number(ses.expected_cash) ? "text-rose-600" : "text-emerald-700"}>{money(Number(closing.counted) - Number(ses.expected_cash))}</b> (se contabiliza como sobrante o faltante de caja)</p>}
          <Field label="Observaciones"><input className="input" value={closing.notes} onChange={(e) => setClosing({ ...closing, notes: e.target.value })} /></Field>
        </div>}
      </Modal>
      {ticket && <TicketModal id={ticket.id} onClose={() => setTicket(null)} />}
    </div>
  );
}

function Tickets({ orders, onOpen }: { orders: any[]; onOpen: (o: any) => void }) {
  return <DataTable rows={orders} onRowClick={onOpen} columns={[{ key: "number", label: "Ticket" }, { key: "partner_name", label: "Cliente" },
    { key: "payment_method", label: "Pago", render: (o) => ({ cash: "Efectivo", card: "Tarjeta", transfer: "Transferencia" } as any)[o.payment_method] },
    { key: "amount_total", label: "Total", align: "right", render: (o) => num(o.amount_total) }]} />;
}

function TicketModal({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["pos-order", id], queryFn: () => api.get<any>(`/pos/orders/${id}`) });
  const t = q.data;
  return (
    <Modal open onClose={onClose} title="Ticket" size="sm" footer={<><Link className="btn-secondary" to={t ? `/facturas/${t.invoice_id}` : "#"}>Ver factura</Link><button className="btn-primary" onClick={() => window.print()}><Printer size={15} /> Imprimir</button></>}>
      {!t ? <Spinner /> : <div className="mx-auto max-w-[300px] font-mono text-xs print:text-black">
        <p className="text-center font-bold">{t.company}</p><p className="text-center">RUC {t.company_ruc}</p><p className="text-center">{t.company_address}</p>
        <p className="mt-2">Ticket {t.number}<br />{t.date} · {t.partner_name}</p>
        <div className="my-2 border-y border-dashed py-1">{t.lines.map((l: any, i: number) => <div key={i} className="flex justify-between"><span>{num(l.quantity)} x {l.name}</span><span>{num(Number(l.quantity) * Number(l.unit_price) * (1 - Number(l.discount_pct) / 100))}</span></div>)}</div>
        <div className="flex justify-between"><span>Subtotal</span><span>{num(t.amount_untaxed)}</span></div><div className="flex justify-between"><span>IVA</span><span>{num(t.amount_tax)}</span></div>
        <div className="flex justify-between font-bold"><span>TOTAL C$</span><span>{num(t.amount_total)}</span></div>
        {t.payment_method === "cash" && <><div className="flex justify-between"><span>Recibido</span><span>{num(t.amount_paid)}</span></div><div className="flex justify-between"><span>Cambio</span><span>{num(t.change)}</span></div></>}
        <p className="mt-2 text-center">¡Gracias por su compra!</p>
      </div>}
    </Modal>
  );
}
