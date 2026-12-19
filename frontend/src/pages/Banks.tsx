import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, CheckCircle2, Landmark, Link2, Pencil, Plus, Unlink, Upload, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today, yearStart } from "../lib/format";
import { accLabel, useAccounts, useAction, useBanks, useCompany } from "../lib/hooks";
import { Badge, DataTable, Field, Kpi, Modal, PageHeader, SearchSelect, Spinner, StateBadge } from "../components/ui";

export function BanksPage() {
  const { can } = useAuth();
  const banks = useBanks();
  const company = useCompany();
  const accounts = useAccounts();
  const cash = (accounts.data || []).filter((a) => a.account_type === "asset_cash" && !a.is_group);
  const [edit, setEdit] = useState<any>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [range, setRange] = useState({ date_from: yearStart(), date_to: today() });
  useEffect(() => { if (!sel && banks.data?.length) setSel(banks.data[0].id); }, [banks.data]);
  const mov = useQuery({ queryKey: ["bank-mov", sel, range], queryFn: () => api.get<any>(`/bank/accounts/${sel}/movements`, range), enabled: !!sel });
  const save = useAction((b: any) => (b.id ? api.put(`/bank/accounts/${b.id}`, b) : api.post("/bank/accounts", b)), { ok: "Cuenta guardada", invalidate: ["banks"], onDone: () => setEdit(null) });
  const bank = banks.data?.find((b: any) => b.id === sel);
  return (
    <div>
      <PageHeader title="Cajas y bancos" subtitle="Cuentas de efectivo ligadas al catálogo contable; saldos en moneda de la cuenta y en córdobas" icon={<Landmark size={20} />}
        actions={can("bank.write") && <button className="btn-primary" onClick={() => setEdit({ kind: "bank", currency_code: "NIO", active: true })}><Plus size={15} /> Nueva caja/banco</button>} />
      {banks.isLoading ? <Spinner /> : (
        <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {banks.data?.map((b: any) => (
            <button key={b.id} onClick={() => setSel(b.id)} className={`card p-4 text-left transition ${sel === b.id ? "ring-2 ring-brand-500" : "hover:shadow-md"}`}>
              <div className="flex items-start justify-between">
                <div><p className="font-medium">{b.name}</p><p className="text-xs text-slate-500">{b.kind === "cash" ? ({ petty: "Caja chica", pos: "Caja de punto de venta" } as any)[b.cash_type] || "Caja general" : b.bank_name} · {b.account_code}{b.branch_name ? ` · ${b.branch_name}` : ""}</p></div>
                <span className="flex gap-1"><Badge color={b.currency_code === "USD" ? "sky" : "slate"}>{b.currency_code}</Badge>
                  {can("bank.write") && <span className="btn-ghost btn-sm" onClick={(e) => { e.stopPropagation(); setEdit(b); }}><Pencil size={12} /></span>}</span>
              </div>
              <p className="mt-3 text-xl font-semibold tabular-nums">{money(b.balance, b.currency_code)}</p>
              {b.currency_code !== "NIO" && <p className="text-xs text-slate-500">{money(b.balance_nio)}</p>}
            </button>
          ))}
        </div>
      )}
      {bank && (
        <>
          <div className="mb-3 flex flex-wrap items-end gap-2">
            <h3 className="mr-auto font-semibold">Movimientos — {bank.name}</h3>
            <input type="date" className="input w-auto" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} />
            <input type="date" className="input w-auto" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} />
            <Link className="btn-secondary" to={`/conciliacion?bank=${bank.id}`}><ArrowLeftRight size={15} /> Conciliar</Link>
          </div>
          {mov.data && <p className="mb-2 text-sm text-slate-500">Saldo inicial C$ {num(mov.data.opening)} · Débitos {num(mov.data.debit)} · Créditos {num(mov.data.credit)} · Saldo final <b>C$ {num(mov.data.closing)}</b></p>}
          <DataTable rows={(mov.data?.lines || []).slice().reverse()} pageSize={30} dense columns={[
            { key: "date", label: "Fecha", render: (r: any) => fdate(r.date) },
            { key: "number", label: "Asiento", render: (r: any) => <Link to={`/asientos/${r.entry_id}`} className="font-mono text-xs text-brand-600 hover:underline">{r.number}</Link> },
            { key: "description", label: "Descripción" }, { key: "partner", label: "Tercero" },
            { key: "amount_currency", label: bank.currency_code === "NIO" ? "" : "Monto US$", align: "right", render: (r: any) => (bank.currency_code !== "NIO" ? num(r.amount_currency) : "") },
            { key: "debit", label: "Entradas C$", align: "right", render: (r: any) => (Number(r.debit) ? num(r.debit) : "") },
            { key: "credit", label: "Salidas C$", align: "right", render: (r: any) => (Number(r.credit) ? num(r.credit) : "") },
            { key: "balance", label: "Saldo C$", align: "right", render: (r: any) => num(r.balance) }]} />
        </>
      )}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar caja/banco" : "Nueva caja o cuenta bancaria"}
             footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nombre"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Tipo"><select className="input" value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value })}><option value="bank">Banco</option><option value="cash">Caja</option></select></Field>
          {edit.kind === "cash" && <Field label="Tipo de caja"><select className="input" value={edit.cash_type || "general"} onChange={(e) => setEdit({ ...edit, cash_type: e.target.value })}><option value="general">Caja general</option><option value="petty">Caja chica</option><option value="pos">Caja de punto de venta</option></select></Field>}
          {(company.data?.branches?.length || 0) > 1 && <Field label="Sucursal"><select className="input" value={edit.branch_id || ""} onChange={(e) => setEdit({ ...edit, branch_id: e.target.value ? Number(e.target.value) : null })}><option value="">Todas / casa matriz</option>{company.data.branches.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>}
          <Field label="Banco"><input className="input" value={edit.bank_name || ""} onChange={(e) => setEdit({ ...edit, bank_name: e.target.value })} /></Field>
          <Field label="N.º de cuenta"><input className="input" value={edit.account_number || ""} onChange={(e) => setEdit({ ...edit, account_number: e.target.value })} /></Field>
          <Field label="Moneda"><select className="input" value={edit.currency_code} onChange={(e) => setEdit({ ...edit, currency_code: e.target.value })}><option>NIO</option><option>USD</option></select></Field>
          <Field label="Cuenta contable (efectivo)"><SearchSelect items={cash} value={edit.account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, account_id: v })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activa</label>
        </div>}
      </Modal>
    </div>
  );
}

export function Reconciliation() {
  const { can } = useAuth();
  const banks = useBanks();
  const accounts = useAccounts();
  const postable = useMemo(() => (accounts.data || []).filter((a) => !a.is_group && a.active), [accounts.data]);
  const params = new URLSearchParams(location.search);
  const [bankId, setBankId] = useState<number | null>(params.get("bank") ? Number(params.get("bank")) : null);
  const [stId, setStId] = useState<number | null>(null);
  const [imp, setImp] = useState(false);
  const [cp, setCp] = useState<any>(null);
  useEffect(() => { if (!bankId && banks.data?.length) setBankId(banks.data.find((b: any) => b.kind === "bank")?.id || banks.data[0].id); }, [banks.data]);
  const sts = useQuery({ queryKey: ["statements", bankId], queryFn: () => api.get<any[]>("/bank/statements", { bank_account_id: bankId }), enabled: !!bankId });
  useEffect(() => { setStId(sts.data?.[0]?.id || null); }, [sts.data]);
  const st = useQuery({ queryKey: ["statement", stId], queryFn: () => api.get<any>(`/bank/statements/${stId}`), enabled: !!stId });
  const rep = useQuery({ queryKey: ["reconciliation", bankId, st.data?.date_to], queryFn: () => api.get<any>(`/bank/accounts/${bankId}/reconciliation`, { as_of: st.data?.date_to }), enabled: !!bankId });
  const refresh = () => { st.refetch(); rep.refetch(); sts.refetch(); };
  const auto = useAction(() => api.post(`/bank/statements/${stId}/auto-match`), { ok: (r) => `${r.matched} movimientos conciliados automáticamente`, onDone: refresh });
  const match = useAction((x: any) => api.post(`/bank/statement-lines/${x.line}/match`, { journal_line_id: x.jl }), { ok: "Movimiento conciliado", onDone: refresh });
  const unmatch = useAction((id: number) => api.post(`/bank/statement-lines/${id}/unmatch`), { ok: "Conciliación deshecha", onDone: refresh });
  const counter = useAction(() => api.post(`/bank/statement-lines/${cp.line.id}/counterpart`, { account_id: cp.account_id, description: cp.description }), { ok: (r) => `Asiento ${r.number} creado y conciliado`, onDone: () => { setCp(null); refresh(); } });
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({ name: "", balance_start: "" });
  const upload = useAction(() => { const fd = new FormData(); fd.append("bank_account_id", String(bankId)); fd.append("name", form.name || "Estado de cuenta"); if (form.balance_start) fd.append("balance_start", form.balance_start); fd.append("file", file!); return api.upload("/bank/statements/import", fd); },
    { ok: (r) => `${r.lines} movimientos importados · ${r.auto_matched} conciliados automáticamente`, onDone: () => { setImp(false); sts.refetch(); } });
  const r = rep.data;
  return (
    <div>
      <PageHeader title="Conciliación bancaria" subtitle="Compare el estado de cuenta del banco con los movimientos en libros" icon={<ArrowLeftRight size={20} />}
        actions={<>
          <select className="input w-auto" value={bankId || ""} onChange={(e) => setBankId(Number(e.target.value))}>{banks.data?.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          {can("bank.write") && <button className="btn-primary" onClick={() => setImp(true)}><Upload size={15} /> Importar estado de cuenta</button>}
        </>} />
      {r && (
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Saldo según banco" value={r.statement_balance != null ? money(r.statement_balance, r.currency_code) : "Sin estado"} sub={r.statement} />
          <Kpi label="Saldo según libros" value={money(r.book_balance, r.currency_code)} />
          <Kpi label="Partidas en tránsito" value={money(Number(r.deposits_in_transit) - Number(r.outstanding_payments), r.currency_code)} sub={`Depósitos ${num(r.deposits_in_transit)} · Pagos ${num(r.outstanding_payments)}`} tone="amber" />
          <Kpi label="Diferencia" value={r.difference != null ? money(r.difference, r.currency_code) : "—"} sub={Number(r.difference) === 0 ? "Conciliado ✓" : "Revise partidas"} tone={Number(r.difference) === 0 ? "emerald" : "rose"} />
        </div>
      )}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select className="input w-auto" value={stId || ""} onChange={(e) => setStId(Number(e.target.value))}>
          {!sts.data?.length && <option>Sin estados de cuenta</option>}
          {sts.data?.map((s: any) => <option key={s.id} value={s.id}>{s.name} ({s.reconciled_count}/{s.lines_count})</option>)}
        </select>
        {st.data && <StateBadge state={st.data.state === "reconciled" ? "reconciled" : "open"} />}
        {stId && can("bank.reconcile") && <button className="btn-secondary" onClick={() => auto.mutate(undefined)}><Wand2 size={15} /> Conciliación automática</button>}
      </div>
      {st.data && (
        <DataTable rows={st.data.lines} pageSize={50} dense columns={[
          { key: "date", label: "Fecha", render: (l: any) => fdate(l.date) },
          { key: "description", label: "Descripción (banco)" }, { key: "reference", label: "Referencia" },
          { key: "amount", label: "Monto", align: "right", render: (l: any) => <span className={Number(l.amount) < 0 ? "text-rose-600" : "text-emerald-600"}>{num(l.amount)}</span> },
          { key: "reconciled", label: "Estado", render: (l: any) => (l.reconciled ? <Badge color="emerald"><CheckCircle2 size={12} className="mr-1" />Conciliado</Badge> : <Badge color="amber">Pendiente</Badge>) },
          { key: "x", label: "Acción", sortable: false, render: (l: any) => !can("bank.reconcile") ? null : l.reconciled ? (
              <button className="btn-ghost btn-sm" onClick={() => unmatch.mutate(l.id)}><Unlink size={12} /> Deshacer</button>
            ) : (
              <span className="flex flex-wrap gap-1">
                {l.candidates?.map((c: any) => <button key={c.id} className="btn-secondary btn-sm" onClick={() => match.mutate({ line: l.id, jl: c.id })}><Link2 size={12} /> {fdate(c.date)}</button>)}
                <button className="btn-ghost btn-sm" onClick={() => setCp({ line: l, account_id: null, description: l.description })}>+ Registrar en libros</button>
              </span>) },
        ]} />
      )}
      {r?.outstanding?.length > 0 && (
        <div className="mt-5">
          <h3 className="mb-2 font-semibold">Movimientos en libros no reflejados por el banco</h3>
          <DataTable rows={r.outstanding} pageSize={15} dense columns={[{ key: "date", label: "Fecha", render: (x: any) => fdate(x.date) }, { key: "number", label: "Asiento" }, { key: "description", label: "Descripción" }, { key: "amount", label: "Monto", align: "right", render: (x: any) => num(x.amount) }]} />
        </div>
      )}
      <Modal open={imp} onClose={() => setImp(false)} title="Importar estado de cuenta (Excel)"
             footer={<><button className="btn-secondary" onClick={() => setImp(false)}>Cancelar</button><button className="btn-primary" disabled={!file} onClick={() => upload.mutate(undefined)}>Importar</button></>}>
        <p className="mb-3 text-sm text-slate-500">Columnas requeridas: <b>Fecha, Descripción, Referencia, Monto</b> (positivo = depósito) o <b>Depósito / Retiro</b>.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nombre"><input className="input" placeholder="Estado BAC 12/2026" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Saldo inicial según banco"><input className="input" value={form.balance_start} onChange={(e) => setForm({ ...form, balance_start: e.target.value })} /></Field>
          <input type="file" accept=".xlsx" className="input sm:col-span-2" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </div>
      </Modal>
      <Modal open={!!cp} onClose={() => setCp(null)} title="Registrar movimiento bancario en libros"
             footer={<><button className="btn-secondary" onClick={() => setCp(null)}>Cancelar</button><button className="btn-primary" disabled={!cp?.account_id} onClick={() => counter.mutate(undefined)}>Crear asiento y conciliar</button></>}>
        {cp && <div className="space-y-3">
          <p className="text-sm">{fdate(cp.line.date)} · {cp.line.description} · <b>{num(cp.line.amount)}</b></p>
          <Field label="Cuenta de contrapartida (p. ej. 64103000 Comisiones bancarias, 71101000 Intereses)"><SearchSelect items={postable} value={cp.account_id} label={accLabel} onChange={(v) => setCp({ ...cp, account_id: v })} /></Field>
          <Field label="Descripción"><input className="input" value={cp.description} onChange={(e) => setCp({ ...cp, description: e.target.value })} /></Field>
        </div>}
      </Modal>
    </div>
  );
}
