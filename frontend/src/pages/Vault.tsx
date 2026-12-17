import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDownToLine, ArrowUpFromLine, CheckCircle2, ClipboardCheck, Plus, Vault as VaultIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useBanks, useCompany, usePartners } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { Badge, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge, Tabs } from "../components/ui";

/** Caja de resguardo: bóvedas, ingresos/retiros, fondos en custodia y arqueos por denominación con control dual. */
export default function VaultPage() {
  const { can, me } = useAuth();
  const toast = useToast();
  const list = useQuery({ queryKey: ["vaults"], queryFn: () => api.get<any>("/vaults") });
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => { if (!sel && list.data?.items?.length) setSel(list.data.items[0].id); }, [list.data]);
  const v = useQuery({ queryKey: ["vault", sel], queryFn: () => api.get<any>(`/vaults/${sel}`), enabled: !!sel });
  const banks = useBanks();
  const partners = usePartners();
  const accounts = useAccounts();
  const company = useCompany();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<any[]>("/users"), enabled: can("users.manage"), retry: false });
  const [tab, setTab] = useState("moves");
  const [mv, setMv] = useState<any>(null);
  const [count, setCount] = useState<any>(null);
  const [edit, setEdit] = useState<any>(null);
  const inv = ["vaults", "vault", "entries", "banks"];
  const addMv = useAction((m: any) => api.post(`/vaults/${sel}/movements`, m), { ok: "Movimiento contabilizado", invalidate: inv,
    onDone: (r) => { setMv(null); if (r.warning) toast.error(r.warning); } });
  const saveCount = useAction((c: any) => (c.id ? api.put(`/vaults/counts/${c.id}`, c) : api.post(`/vaults/${sel}/counts`, c)), { ok: "Arqueo guardado", invalidate: inv, onDone: () => setCount(null) });
  const approve = useAction((id: number) => api.post(`/vaults/counts/${id}/approve`), { ok: "Arqueo aprobado y diferencia contabilizada", invalidate: inv, onDone: () => setCount(null) });
  const saveVault = useAction((x: any) => (x.id ? api.put(`/vaults/${x.id}`, x) : api.post("/vaults", x)), { ok: "Bóveda guardada", invalidate: ["vaults", "vault", "accounts"], onDone: (r) => { setEdit(null); setSel(r.id); } });
  const d = v.data;
  const dens = d?.denominations;
  const countTotal = useMemo(() => Object.entries(count?.denominations || {}).reduce((s, [k, q]: any) => s + Number(k.split(":")[1]) * Number(q || 0), 0), [count]);
  const cashAccounts = (accounts.data || []).filter((a) => !a.is_group && a.account_type === "asset_cash");
  return (
    <div>
      <PageHeader title="Caja de resguardo" subtitle="Bóvedas, fondos en custodia y arqueos. El saldo es el saldo contable de la cuenta de cada bóveda." icon={<VaultIcon size={20} />}
        actions={<>
          {list.data?.items?.length > 0 && <select className="input w-auto" value={sel || ""} onChange={(e) => setSel(Number(e.target.value))}>{list.data.items.map((x: any) => <option key={x.id} value={x.id}>{x.name} ({x.currency_code})</option>)}</select>}
          {can("vault.approve") && <button className="btn-secondary" onClick={() => setEdit({ name: "", currency_code: "NIO", max_amount: "", account_id: null })}><Plus size={15} /> Nueva bóveda</button>}
        </>} />
      {list.isLoading ? <Spinner /> : !list.data?.items?.length ? <p className="text-sm text-slate-500">No hay bóvedas registradas.{can("vault.approve") && " Cree la primera con «Nueva bóveda»."}</p> : !d ? <Spinner /> : <>
        {d.over_limit && <div className="card mb-4 flex items-center gap-2 border-l-4 border-l-amber-500 p-3 text-sm"><AlertTriangle size={16} className="text-amber-500" /> El saldo supera el tope asegurado ({money(d.max_amount, d.currency_code)}). Programe un depósito bancario.</div>}
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label="Saldo en libros" value={money(d.balance, d.currency_code)} sub={`${d.account_code} ${d.account_name}`} icon={<VaultIcon size={18} />} />
          <Kpi label="Fondos propios" value={money(d.own_balance, d.currency_code)} tone="emerald" />
          <Kpi label="Fondos en custodia de terceros" value={money(d.custody_balance, d.currency_code)} tone="amber" />
          <Kpi label="Último arqueo" value={d.last_count_date ? fdate(d.last_count_date) : "Nunca"} tone={d.days_since_count === null || d.days_since_count > 30 ? "rose" : "accent"}
            sub={d.last_count_date ? `Diferencia ${num(d.last_count_difference)} · hace ${d.days_since_count} días` : "Realice un arqueo"} />
        </div>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Tabs tabs={[{ key: "moves", label: "Movimientos" }, { key: "counts", label: "Arqueos" }, { key: "info", label: "Datos de la bóveda" }]} value={tab} onChange={setTab} />
          <div className="ml-auto flex gap-2">
            {can("vault.write") && <><button className="btn-secondary" onClick={() => setMv({ direction: "in", date: today(), amount: "", counterpart: "bank" })}><ArrowDownToLine size={15} /> Ingreso</button>
              <button className="btn-secondary" onClick={() => setMv({ direction: "out", date: today(), amount: "", counterpart: "bank" })}><ArrowUpFromLine size={15} /> Retiro</button></>}
            {can("vault.count") && <button className="btn-primary" onClick={() => setCount({ date: today(), denominations: {}, witness: "", notes: "" })}><ClipboardCheck size={15} /> Nuevo arqueo</button>}
          </div>
        </div>
        {tab === "moves" && <DataTable rows={d.movements} columns={[
          { key: "date", label: "Fecha", render: (m) => fdate(m.date) },
          { key: "direction", label: "Tipo", render: (m) => (m.direction === "in" ? <Badge color="emerald">Ingreso</Badge> : <Badge color="rose">Retiro</Badge>) },
          { key: "counterpart", label: "Contrapartida", render: (m) => (m.counterpart === "custody" ? <Badge color="amber">Custodia</Badge> : banks.data?.find((b: any) => b.id === m.bank_account_id)?.name || "Caja/banco") },
          { key: "description", label: "Descripción" }, { key: "reference", label: "Bolsa / sello" }, { key: "user_name", label: "Usuario" },
          { key: "amount", label: "Monto", align: "right", render: (m) => <span className={m.direction === "in" ? "text-emerald-600" : "text-rose-600"}>{num(m.amount)}</span> },
          { key: "entry_id", label: "Asiento", render: (m) => m.entry_id && <a className="text-brand-600 hover:underline" href={`/asientos/${m.entry_id}`}>Ver</a> }]} />}
        {tab === "counts" && <DataTable rows={d.counts} onRowClick={(c) => setCount({ ...c })} columns={[
          { key: "date", label: "Fecha", render: (c) => fdate(c.date) }, { key: "counted", label: "Contado", align: "right", render: (c) => num(c.counted) },
          { key: "book_balance", label: "Libros", align: "right", render: (c) => num(c.book_balance) },
          { key: "difference", label: "Diferencia", align: "right", render: (c) => <span className={Number(c.difference) < 0 ? "text-rose-600" : Number(c.difference) > 0 ? "text-emerald-600" : ""}>{num(c.difference)}</span> },
          { key: "counted_by_name", label: "Contó" }, { key: "approved_by_name", label: "Aprobó" }, { key: "witness", label: "Testigo" },
          { key: "state", label: "Estado", render: (c) => <StateBadge state={c.state} /> }]} />}
        {tab === "info" && <div className="card max-w-2xl p-4 text-sm">
          <dl className="grid grid-cols-2 gap-2">
            <dt className="text-slate-500">Moneda</dt><dd>{d.currency_code}</dd>
            <dt className="text-slate-500">Cuenta contable</dt><dd>{d.account_code} {d.account_name}</dd>
            <dt className="text-slate-500">Custodio</dt><dd>{d.custodian_name || "—"}</dd>
            <dt className="text-slate-500">Ubicación</dt><dd>{d.location || "—"}</dd>
            <dt className="text-slate-500">Sucursal</dt><dd>{company.data?.branches?.find((b: any) => b.id === d.branch_id)?.name || "Toda la empresa"}</dd>
            <dt className="text-slate-500">Tope asegurado</dt><dd>{Number(d.max_amount) ? money(d.max_amount, d.currency_code) : "Sin tope"}</dd>
          </dl>
          {can("vault.approve") && <button className="btn-secondary mt-4" onClick={() => setEdit({ ...d, max_amount: String(d.max_amount) })}>Editar</button>}
          <p className="mt-4 text-xs text-slate-500">Control dual: un arqueo debe aprobarlo una persona distinta de quien contó. Los faltantes se registran en «Faltantes de caja» y los sobrantes en «Sobrante de caja».</p>
        </div>}
      </>}
      <Modal open={!!mv} onClose={() => setMv(null)} title={mv?.direction === "in" ? "Ingreso a bóveda" : "Retiro de bóveda"} size="sm"
        footer={<><button className="btn-secondary" onClick={() => setMv(null)}>Cancelar</button><button className="btn-primary" disabled={addMv.isPending} onClick={() => addMv.mutate({ ...mv, amount: Number(mv.amount) })}>Contabilizar</button></>}>
        {mv && d && <div className="space-y-3">
          <Field label="Fecha"><input type="date" className="input" value={mv.date} onChange={(e) => setMv({ ...mv, date: e.target.value })} /></Field>
          <Field label={`Monto (${d.currency_code})`}><input className="input" value={mv.amount} onChange={(e) => setMv({ ...mv, amount: e.target.value })} /></Field>
          <Field label="Contrapartida"><select className="input" value={mv.counterpart} onChange={(e) => setMv({ ...mv, counterpart: e.target.value })}><option value="bank">Caja o banco de la empresa</option><option value="custody">Fondo en custodia de un tercero</option></select></Field>
          {mv.counterpart === "bank" ? <Field label={mv.direction === "in" ? "Sale de" : "Entra a"}><select className="input" value={mv.bank_account_id || ""} onChange={(e) => setMv({ ...mv, bank_account_id: Number(e.target.value) })}><option value="">Seleccionar…</option>{(banks.data || []).filter((b: any) => b.currency_code === d.currency_code).map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
            : <Field label="Dueño del fondo"><SearchSelect items={partners.data || []} value={mv.custody_partner_id} label={(p: any) => p.name} onChange={(x) => setMv({ ...mv, custody_partner_id: x })} /></Field>}
          <Field label="N.º de bolsa / sello / remesa"><input className="input" value={mv.reference || ""} onChange={(e) => setMv({ ...mv, reference: e.target.value })} /></Field>
          <Field label="Descripción"><input className="input" value={mv.description || ""} onChange={(e) => setMv({ ...mv, description: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!count} onClose={() => setCount(null)} title={count?.id ? `Arqueo del ${fdate(count.date)}` : "Nuevo arqueo"} size="lg"
        footer={count && <>
          <button className="btn-secondary" onClick={() => setCount(null)}>Cerrar</button>
          {(!count.id || count.state === "draft") && can("vault.count") && <button className="btn-secondary" onClick={() => saveCount.mutate(count)}>Guardar borrador</button>}
          {count.id && count.state === "draft" && can("vault.approve") && <button className="btn-primary" disabled={count.counted_by === me?.id} title={count.counted_by === me?.id ? "Debe aprobarlo otra persona (control dual)" : ""} onClick={() => approve.mutate(count.id)}><CheckCircle2 size={15} /> Aprobar y contabilizar</button>}
        </>}>
        {count && dens && <div>
          <div className="mb-3 grid gap-3 sm:grid-cols-3">
            <Field label="Fecha"><input type="date" className="input" disabled={count.state === "approved"} value={count.date} onChange={(e) => setCount({ ...count, date: e.target.value })} /></Field>
            <Field label="Testigo"><input className="input" disabled={count.state === "approved"} value={count.witness || ""} onChange={(e) => setCount({ ...count, witness: e.target.value })} /></Field>
            <Field label="Notas"><input className="input" disabled={count.state === "approved"} value={count.notes || ""} onChange={(e) => setCount({ ...count, notes: e.target.value })} /></Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {(["bills", "coins"] as const).map((kind) => <div key={kind}><p className="label">{kind === "bills" ? "Billetes" : "Monedas"}</p>
              <table className="w-full text-sm"><tbody>{dens[kind].map((den: string) => { const key = `${kind === "bills" ? "bill" : "coin"}:${den}`; const qn = count.denominations?.[key] || ""; return (
                <tr key={key}><td className="py-1 pr-2 tabular-nums">{d.currency_code === "USD" ? "US$" : "C$"} {den}</td>
                  <td className="py-1"><input className="input w-24 px-2 py-1 text-right" disabled={count.state === "approved"} value={qn} onChange={(e) => setCount({ ...count, denominations: { ...count.denominations, [key]: e.target.value.replace(/\D/g, "") } })} /></td>
                  <td className="py-1 text-right tabular-nums text-slate-500">{num(Number(den) * Number(qn || 0))}</td></tr>); })}</tbody></table></div>)}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <Kpi label="Total contado" value={money(countTotal, d.currency_code)} />
            <Kpi label="Saldo en libros" value={count.id ? money(count.book_balance, d.currency_code) : money(d.balance, d.currency_code)} sub={count.id ? "a la fecha del arqueo" : "saldo actual"} />
            <Kpi label="Diferencia" value={money(countTotal - Number(count.id ? count.book_balance : d.balance), d.currency_code)} tone={countTotal - Number(count.id ? count.book_balance : d.balance) < 0 ? "rose" : "emerald"} />
          </div>
        </div>}
      </Modal>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar bóveda" : "Nueva bóveda"}
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveVault.mutate({ ...edit, max_amount: Number(edit.max_amount || 0), branch_id: edit.branch_id || null, custodian_id: edit.custodian_id || null })}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nombre"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Moneda"><select className="input" disabled={!!edit.id} value={edit.currency_code} onChange={(e) => setEdit({ ...edit, currency_code: e.target.value })}><option value="NIO">Córdobas</option><option value="USD">Dólares</option></select></Field>
          {!edit.id && <Field label="Cuenta contable" className="sm:col-span-2" hint="Déjela vacía para que SyStra cree una subcuenta propia de efectivo (111060NN)"><SearchSelect items={cashAccounts} value={edit.account_id} label={accLabel} onChange={(x) => setEdit({ ...edit, account_id: x })} /></Field>}
          <Field label="Tope asegurado"><input className="input" value={edit.max_amount} onChange={(e) => setEdit({ ...edit, max_amount: e.target.value })} /></Field>
          <Field label="Ubicación"><input className="input" value={edit.location || ""} onChange={(e) => setEdit({ ...edit, location: e.target.value })} /></Field>
          <Field label="Sucursal"><select className="input" value={edit.branch_id || ""} onChange={(e) => setEdit({ ...edit, branch_id: e.target.value ? Number(e.target.value) : null })}><option value="">Toda la empresa</option>{company.data?.branches?.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          {users.data && <Field label="Custodio"><select className="input" value={edit.custodian_id || ""} onChange={(e) => setEdit({ ...edit, custodian_id: e.target.value ? Number(e.target.value) : null })}><option value="">—</option>{users.data.map((u: any) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></Field>}
        </div>}
      </Modal>
    </div>
  );
}
