import { useQuery } from "@tanstack/react-query";
import { CalendarCheck2, CalendarDays, Check, Download, FileSpreadsheet, Pencil, Trash2, Fingerprint, Plus, Printer, RefreshCw, Save, Send, Upload, Users, Wallet, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, money, num, today } from "../lib/format";
import { useAction, useBanks, useCostCenters } from "../lib/hooks";
import { Badge, DataTable, Field, Kpi, Modal, PageHeader, Spinner, StateBadge, Tabs } from "../components/ui";

const CONTRACTS: Record<string, string> = { indefinite: "Tiempo indeterminado", fixed_term: "Tiempo determinado", service: "Servicios profesionales" };
const LEAVE_TYPES: Record<string, string> = {
  vacation: "Vacaciones", paid: "Permiso con goce", unpaid: "Permiso sin goce", sick: "Subsidio por enfermedad (INSS)", maternity: "Subsidio por maternidad",
};
const LEAVE_STATE: Record<string, ["slate" | "amber" | "emerald" | "rose", string]> = {
  pending: ["amber", "Pendiente"], approved: ["emerald", "Aprobada"], rejected: ["rose", "Rechazada"], cancelled: ["slate", "Cancelada"],
};
const REASONS: Record<string, string> = {
  resignation: "Renuncia voluntaria", dismissal: "Despido sin causa justificada (art. 45)", just_cause: "Despido con causa justificada (art. 48)",
  mutual: "Mutuo acuerdo", contract_end: "Fin de contrato por tiempo determinado",
};
const MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];
const useEmployees = (state = "active") => useQuery({ queryKey: ["employees", state], queryFn: () => api.get<any[]>("/hr/employees", { state }) });
const useDepartments = () => useQuery({ queryKey: ["departments"], queryFn: () => api.get<any[]>("/hr/departments") });

function EmployeeSelect({ value, onChange }: { value?: number; onChange: (v: number) => void }) {
  const emps = useEmployees();
  return <select className="input" value={value || ""} onChange={(e) => onChange(Number(e.target.value))}>
    <option value="">Seleccione…</option>{emps.data?.map((e) => <option key={e.id} value={e.id}>{e.code} · {e.full_name}</option>)}</select>;
}

// =============================================================== EMPLEADOS
export function EmployeesPage() {
  const { can, company } = useAuth();
  const [state, setState] = useState("active");
  const q = useEmployees(state);
  const depts = useDepartments();
  const summary = useQuery({ queryKey: ["hr-summary"], queryFn: () => api.get<any>("/hr/summary") });
  const [edit, setEdit] = useState<any>(null);
  const [view, setView] = useState<number | null>(null);
  const detail = useQuery({ queryKey: ["employee", view], queryFn: () => api.get<any>(`/hr/employees/${view}`), enabled: !!view });
  const save = useAction((e: any) => (e.id ? api.put(`/hr/employees/${e.id}`, e) : api.post("/hr/employees", e)),
    { ok: "Empleado guardado", invalidate: ["employees", "employee", "hr-summary"], onDone: () => setEdit(null) });
  const imp = useAction((f: File) => { const fd = new FormData(); fd.append("file", f); return api.upload("/hr/employees/import", fd); },
    { ok: (r) => (r.ok ? `Importación: ${r.created} nuevos, ${r.updated} actualizados` : `Errores: ${r.errors.slice(0, 3).join(" · ")}`), invalidate: ["employees"] });
  const pay = can("payroll.read");
  const s = summary.data || {};
  const set = (k: string, v: any) => setEdit({ ...edit, [k]: v });
  return (
    <div>
      <PageHeader title="Empleados" subtitle="Expedientes, contratos y estructura organizativa" icon={<Users size={20} />}
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/hr/employees/export")}><Download size={15} /> Excel</button>}
          {can("data.import") && can("hr.write") && <label className="btn-secondary cursor-pointer"><Upload size={15} /> Importar
            <input type="file" accept=".xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && imp.mutate(e.target.files[0])} /></label>}
          {can("hr.write") && <button className="btn-primary" onClick={() => setEdit({ hire_date: today(), contract_type: "indefinite", monthly_salary: 0, pay_method: "transfer", branch_id: company?.branch_id || null })}><Plus size={15} /> Nuevo empleado</button>}
        </>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Empleados activos" value={s.active ?? "—"} />
        <Kpi label="Ausentes hoy" value={s.on_leave_today ?? "—"} tone="amber" />
        <Kpi label="Solicitudes pendientes" value={s.pending_leaves ?? "—"} tone="sky" />
        {pay && <Kpi label="Salarios mensuales" value={money(s.monthly_salaries)} tone="emerald" />}
      </div>
      <Tabs tabs={[{ key: "active", label: "Activos" }, { key: "terminated", label: "Dados de baja" }, { key: "all", label: "Todos" }]} value={state} onChange={setState} />
      {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} onRowClick={(e) => setView(e.id)} columns={[
        { key: "code", label: "Código", render: (e) => <span className="font-mono text-xs">{e.code}</span> },
        { key: "full_name", label: "Nombre" }, { key: "job_title", label: "Cargo" }, { key: "department_name", label: "Departamento" },
        { key: "hire_date", label: "Ingreso", render: (e) => fdate(e.hire_date) },
        { key: "years_of_service", label: "Antigüedad", align: "right", render: (e) => `${Number(e.years_of_service).toFixed(1)} años` },
        ...(pay ? [{ key: "monthly_salary", label: "Salario", align: "right" as const, render: (e: any) => num(e.monthly_salary) }] : []),
        { key: "state", label: "Estado", render: (e) => <Badge color={e.state === "active" ? "emerald" : "slate"}>{e.state === "active" ? "Activo" : "De baja"}</Badge> },
      ]} />}

      <Modal open={!!view} onClose={() => setView(null)} title={detail.data ? `${detail.data.code} · ${detail.data.full_name}` : "Empleado"} size="lg"
        footer={can("hr.write") && detail.data ? <button className="btn-primary" onClick={() => { setEdit(detail.data); setView(null); }}>Editar</button> : undefined}>
        {detail.isLoading || !detail.data ? <Spinner /> : <EmployeeDetail e={detail.data} pay={pay} />}
      </Modal>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar empleado" : "Nuevo empleado"} size="lg"
        footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(edit)}><Save size={15} /> Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Código" hint="Vacío = automático"><input className="input" value={edit.code || ""} onChange={(e) => set("code", e.target.value)} /></Field>
          <Field label="Nombre completo" className="sm:col-span-2"><input className="input" value={edit.full_name || ""} onChange={(e) => set("full_name", e.target.value)} /></Field>
          <Field label="Cédula"><input className="input" value={edit.identification || ""} onChange={(e) => set("identification", e.target.value)} /></Field>
          <Field label="No. INSS"><input className="input" value={edit.inss_number || ""} onChange={(e) => set("inss_number", e.target.value)} /></Field>
          <Field label="Fecha de nacimiento"><input type="date" className="input" value={edit.birth_date || ""} onChange={(e) => set("birth_date", e.target.value || null)} /></Field>
          <Field label="Cargo"><input className="input" value={edit.job_title || ""} onChange={(e) => set("job_title", e.target.value)} /></Field>
          <Field label="Departamento"><select className="input" value={edit.department_id || ""} onChange={(e) => set("department_id", e.target.value ? Number(e.target.value) : null)}>
            <option value="">—</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <Field label="Correo"><input className="input" value={edit.email || ""} onChange={(e) => set("email", e.target.value)} /></Field>
          <Field label="Teléfono"><input className="input" value={edit.phone || ""} onChange={(e) => set("phone", e.target.value)} /></Field>
          <Field label="Dirección" className="sm:col-span-2"><input className="input" value={edit.address || ""} onChange={(e) => set("address", e.target.value)} /></Field>
          <Field label="Tipo de contrato"><select className="input" value={edit.contract_type} onChange={(e) => set("contract_type", e.target.value)}>
            {Object.entries(CONTRACTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Fecha de ingreso"><input type="date" className="input" value={edit.hire_date || ""} onChange={(e) => set("hire_date", e.target.value)} /></Field>
          <Field label="Fin de contrato"><input type="date" className="input" value={edit.contract_end || ""} onChange={(e) => set("contract_end", e.target.value || null)} /></Field>
          {can("payroll.write") ? <>
            <Field label="Salario mensual C$"><input className="input" value={edit.monthly_salary ?? ""} onChange={(e) => set("monthly_salary", e.target.value)} /></Field>
            <Field label="Banco"><input className="input" value={edit.bank_name || ""} onChange={(e) => set("bank_name", e.target.value)} /></Field>
            <Field label="Cuenta bancaria"><input className="input" value={edit.bank_account || ""} onChange={(e) => set("bank_account", e.target.value)} /></Field>
            <Field label="Saldo de vacaciones al migrar (días)" hint="Días pendientes a la fecha indicada"><input className="input" value={edit.vacation_opening_days ?? 0} onChange={(e) => set("vacation_opening_days", e.target.value)} /></Field>
            <Field label="Fecha de ese saldo" hint="Vacío = acumula desde el ingreso"><input type="date" className="input" value={edit.vacation_opening_date || ""} onChange={(e) => set("vacation_opening_date", e.target.value || null)} /></Field>
          </> : <p className="sm:col-span-3 text-xs text-slate-500">El salario y los datos bancarios los registra un usuario con permiso de nómina.</p>}
          <Field label="Notas" className="sm:col-span-3"><textarea className="input" rows={2} value={edit.notes || ""} onChange={(e) => set("notes", e.target.value)} /></Field>
        </div>}
      </Modal>
    </div>
  );
}

function EmployeeDetail({ e, pay }: { e: any; pay: boolean }) {
  const v = e.vacations;
  return <div className="space-y-4 text-sm">
    <div className="grid gap-2 sm:grid-cols-3">
      <div>Cargo: <b>{e.job_title || "—"}</b></div><div>Departamento: <b>{e.department_name || "—"}</b></div><div>Cédula: <b>{e.identification || "—"}</b></div>
      <div>Ingreso: <b>{fdate(e.hire_date)}</b></div><div>Contrato: <b>{CONTRACTS[e.contract_type]}</b></div><div>No. INSS: <b>{e.inss_number || "—"}</b></div>
      {pay && <div>Salario: <b>{money(e.monthly_salary)}</b></div>}
      {e.termination_date && <div>Baja: <b>{fdate(e.termination_date)}</b> ({REASONS[e.termination_reason] || e.termination_reason})</div>}
      {pay && e.severance_days_today !== undefined && <div>Indemnización acumulada hoy: <b>{num(e.severance_days_today)} días</b></div>}
    </div>
    <div className="grid grid-cols-4 gap-2 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
      <div>Vacaciones acumuladas<br /><b>{num(v.accrued)}</b></div><div>Gozadas<br /><b>{num(v.taken)}</b></div>
      <div>Pagadas en liquidación<br /><b>{num(v.paid)}</b></div><div>Saldo<br /><b className="text-emerald-600">{num(v.balance)} días</b></div>
    </div>
    {e.leaves?.length > 0 && <div><h4 className="mb-1 font-semibold">Ausencias</h4>
      {e.leaves.slice(0, 8).map((l: any) => <div key={l.id} className="flex justify-between border-b border-slate-100 py-1 dark:border-slate-800">
        <span>{LEAVE_TYPES[l.leave_type]} · {fdate(l.date_from)} – {fdate(l.date_to)} ({num(l.days)} días)</span><Badge color={LEAVE_STATE[l.state][0]}>{LEAVE_STATE[l.state][1]}</Badge></div>)}</div>}
    {pay && e.payslips?.length > 0 && <div><h4 className="mb-1 font-semibold">Colillas de pago</h4>
      {e.payslips.slice(0, 12).map((p: any) => <div key={p.id} className="flex justify-between border-b border-slate-100 py-1 dark:border-slate-800">
        <Link className="text-brand-600 hover:underline" to={`/nomina/${p.run_id}`}>{p.number} · {p.name}</Link>
        <span>Neto <b>{money(p.net)}</b> · <a className="text-brand-600 hover:underline" href={`/nomina/colilla/${p.id}`} target="_blank" rel="noreferrer">colilla</a></span></div>)}</div>}
  </div>;
}

export function DepartmentsPage() {
  const { can } = useAuth();
  const q = useDepartments();
  const cc = useCostCenters();
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((d: any) => (d.id ? api.put(`/hr/departments/${d.id}`, d) : api.post("/hr/departments", d)), { ok: "Departamento guardado", invalidate: ["departments"], onDone: () => setEdit(null) });
  const GROUPS: Record<string, string> = { "611": "611 · Gastos de administración", "621": "621 · Gastos de operación", "631": "631 · Gastos de ventas" };
  return <div>
    <PageHeader title="Departamentos" subtitle="Definen dónde se contabiliza el gasto de planilla (grupo de cuentas y centro de costo)" icon={<Users size={20} />}
      actions={can("hr.write") && <button className="btn-primary" onClick={() => setEdit({ expense_group: "611", active: true })}><Plus size={15} /> Nuevo</button>} />
    {q.isLoading ? <Spinner /> : <DataTable rows={q.data || []} onRowClick={(d) => can("hr.write") && setEdit(d)} columns={[
      { key: "code", label: "Código" }, { key: "name", label: "Departamento" }, { key: "expense_group", label: "Gasto", render: (d) => GROUPS[d.expense_group] },
      { key: "employees", label: "Empleados", align: "right" }]} />}
    <Modal open={!!edit} onClose={() => setEdit(null)} title="Departamento" size="sm"
      footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
      {edit && <div className="grid gap-3">
        <Field label="Código"><input className="input" value={edit.code || ""} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
        <Field label="Nombre"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Cuentas de gasto"><select className="input" value={edit.expense_group} onChange={(e) => setEdit({ ...edit, expense_group: e.target.value })}>
          {Object.entries(GROUPS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <Field label="Centro de costo"><select className="input" value={edit.cost_center_id || ""} onChange={(e) => setEdit({ ...edit, cost_center_id: e.target.value ? Number(e.target.value) : null })}>
          <option value="">—</option>{cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}</select></Field>
      </div>}
    </Modal>
  </div>;
}

// =============================================================== NÓMINA
export function PayrollRuns() {
  const { can } = useAuth();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["payroll-runs"], queryFn: () => api.get<any[]>("/payroll/runs") });
  const now = new Date();
  const [form, setForm] = useState<any>(null);
  const emps = useEmployees();
  const preview = useQuery({ queryKey: ["settle-prev", form?.employee_id, form?.termination_reason, form?.termination_date],
    queryFn: () => api.get<any>(`/payroll/employees/${form.employee_id}/settlement-preview`, { reason: form.termination_reason, date_: form.termination_date }),
    enabled: form?.run_type === "settlement" && !!form?.employee_id && !!form?.termination_reason });
  const create = useAction((f: any) => api.post("/payroll/runs", f), { ok: "Planilla calculada", invalidate: ["payroll-runs"], onDone: (r) => nav(`/nomina/${r.id}`) });
  const rows = q.data || [];
  const last = rows.find((r) => (r.run_type === "monthly" || r.run_type === "biweekly") && r.state !== "cancelled");
  return <div>
    <PageHeader title="Nómina" subtitle="Planillas con INSS, INATEC, IR, aguinaldo y liquidaciones, con asiento contable automático" icon={<Wallet size={20} />}
      actions={can("payroll.write") && <button className="btn-primary" onClick={() => setForm({ run_type: "monthly", year: now.getFullYear(), month: now.getMonth() + 1 })}><Plus size={15} /> Nueva planilla</button>} />
    {last && <div className="mb-4 grid gap-3 sm:grid-cols-4">
      <Kpi label={`Devengado · ${last.name}`} value={money(last.gross)} /><Kpi label="Neto pagado" value={money(last.net)} tone="emerald" />
      <Kpi label="INSS + INATEC patronal" value={money(Number(last.inss_employer) + Number(last.inatec))} tone="amber" /><Kpi label="Costo total empresa" value={money(last.employer_cost)} tone="sky" />
    </div>}
    {q.isLoading ? <Spinner /> : <DataTable rows={rows} onRowClick={(r) => nav(`/nomina/${r.id}`)} columns={[
      { key: "number", label: "Número", render: (r) => <span className="font-mono text-xs">{r.number}</span> }, { key: "name", label: "Planilla" },
      { key: "type_label", label: "Tipo" }, { key: "employees", label: "Empleados", align: "right" },
      { key: "gross", label: "Devengado", align: "right", render: (r) => num(r.gross) }, { key: "net", label: "Neto", align: "right", render: (r) => num(r.net) },
      { key: "employer_cost", label: "Costo empresa", align: "right", render: (r) => num(r.employer_cost) },
      { key: "state", label: "Estado", render: (r) => <StateBadge state={r.state} /> }]} />}
    <Modal open={!!form} onClose={() => setForm(null)} title="Nueva planilla"
      footer={<><button className="btn-secondary" onClick={() => setForm(null)}>Cancelar</button><button className="btn-primary" disabled={create.isPending} onClick={() => create.mutate(form.run_type === "biweekly" ? { ...form, period: form.period || 1 } : form)}>Calcular</button></>}>
      {form && <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Tipo" className="sm:col-span-2"><select className="input" value={form.run_type} onChange={(e) => setForm({ ...form, run_type: e.target.value })}>
          <option value="monthly">Planilla mensual</option><option value="biweekly">Planilla quincenal</option><option value="aguinaldo">Décimo tercer mes (aguinaldo)</option><option value="settlement">Liquidación final de un empleado</option></select></Field>
        {form.run_type !== "settlement" && <Field label="Año"><input type="number" className="input" value={form.year} onChange={(e) => setForm({ ...form, year: Number(e.target.value) })} /></Field>}
        {form.run_type === "biweekly" && <Field label="Quincena"><select className="input" value={form.period || 1} onChange={(e) => setForm({ ...form, period: Number(e.target.value) })}>
          <option value={1}>1.ª quincena (del 1 al 15)</option><option value={2}>2.ª quincena (del 16 al fin de mes)</option></select></Field>}
        {form.run_type === "biweekly" && <p className="text-xs text-slate-500 sm:col-span-2">Cada quincena paga 15 días (medio salario). El IR se calcula por mes: la 2.ª quincena liquida el IR del mes completo, por eso la 1.ª debe estar contabilizada antes de crear la 2.ª.</p>}
        {(form.run_type === "monthly" || form.run_type === "biweekly") && <Field label="Mes"><select className="input" value={form.month} onChange={(e) => setForm({ ...form, month: Number(e.target.value) })}>
          {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></Field>}
        {form.run_type === "aguinaldo" && <p className="text-xs text-slate-500 sm:col-span-2">Período del 1 de diciembre del año anterior al 30 de noviembre; se paga en los primeros 10 días de diciembre (Código del Trabajo, art. 93).</p>}
        {form.run_type === "settlement" && <>
          <Field label="Empleado" className="sm:col-span-2"><select className="input" value={form.employee_id || ""} onChange={(e) => setForm({ ...form, employee_id: Number(e.target.value) })}>
            <option value="">Seleccione…</option>{emps.data?.map((e) => <option key={e.id} value={e.id}>{e.code} · {e.full_name}</option>)}</select></Field>
          <Field label="Fecha de terminación"><input type="date" className="input" value={form.termination_date || ""} onChange={(e) => setForm({ ...form, termination_date: e.target.value, year: Number(e.target.value.slice(0, 4)) })} /></Field>
          <Field label="Motivo"><select className="input" value={form.termination_reason || ""} onChange={(e) => setForm({ ...form, termination_reason: e.target.value })}>
            <option value="">Seleccione…</option>{Object.entries(REASONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          {preview.data && <div className="sm:col-span-2 grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800/50">
            <div>Vacaciones ({num(preview.data.vacation_days)} días)<br /><b>{money(preview.data.vacation_pay)}</b></div>
            <div>Aguinaldo ({preview.data.aguinaldo_days} días)<br /><b>{money(preview.data.aguinaldo)}</b></div>
            <div>Indemnización ({num(preview.data.severance_days)} días)<br /><b>{money(preview.data.severance)}</b></div></div>}
        </>}
        <Field label="Fecha de pago"><input type="date" className="input" value={form.payment_date || ""} onChange={(e) => setForm({ ...form, payment_date: e.target.value || null })} /></Field>
      </div>}
    </Modal>
  </div>;
}

export function PayrollRunView() {
  const { id } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["payroll-run", id], queryFn: () => api.get<any>(`/payroll/runs/${id}`) });
  const banks = useBanks();
  const [slip, setSlip] = useState<any>(null);
  const [payOpen, setPayOpen] = useState<any>(null);
  const inv = ["payroll-run", "payroll-runs", "employees"];
  const recompute = useAction(() => api.post(`/payroll/runs/${id}/compute`), { ok: "Planilla recalculada", invalidate: inv });
  const saveSlip = useAction((s: any) => api.put(`/payroll/slips/${s.id}`, s), { ok: "Colilla actualizada", invalidate: inv, onDone: () => setSlip(null) });
  const post = useAction(() => api.post(`/payroll/runs/${id}/post`), { ok: (r) => `Planilla contabilizada (${r.entry_number})`, invalidate: inv });
  const pay = useAction((p: any) => api.post(`/payroll/runs/${id}/pay`, p), { ok: (r) => `Pago registrado (${r.entry_number})`, invalidate: inv, onDone: () => setPayOpen(null) });
  const cancel = useAction(() => api.post(`/payroll/runs/${id}/cancel`, {}), { ok: "Planilla anulada", invalidate: inv });
  if (q.isLoading || !q.data) return <Spinner />;
  const r = q.data;
  const draft = r.state === "draft";
  const cols = [
    { key: "employee_name", label: "Empleado", render: (s: any) => <div><div className="font-medium">{s.employee_name}</div><div className="text-xs text-slate-500">{s.job_title}</div></div> },
    { key: "days_worked", label: "Días", align: "right" as const, render: (s: any) => num(s.days_worked) },
    { key: "salary", label: "Salario", align: "right" as const, render: (s: any) => num(s.salary) },
    { key: "overtime_pay", label: "H. extra", align: "right" as const, render: (s: any) => num(s.overtime_pay) },
    ...(r.slips.some((s: any) => Number(s.holiday_pay)) ? [{ key: "holiday_pay", label: "Feriados", align: "right" as const, render: (s: any) => <span title={`${num(s.holiday_hours)} h en feriado`}>{num(s.holiday_pay)}</span> }] : []),
    { key: "extras", label: "Comis./bonos", align: "right" as const, render: (s: any) => num(Number(s.commissions) + Number(s.bonuses)) },
    ...(r.run_type !== "monthly" && r.run_type !== "biweekly" ? [{ key: "benefits", label: "Prestaciones", align: "right" as const, render: (s: any) => num(Number(s.vacation_pay) + Number(s.aguinaldo) + Number(s.severance)) }] : []),
    { key: "gross", label: "Devengado", align: "right" as const, render: (s: any) => <b>{num(s.gross)}</b> },
    { key: "inss_employee", label: "INSS 7%", align: "right" as const, render: (s: any) => num(s.inss_employee) },
    { key: "ir", label: "IR", align: "right" as const, render: (s: any) => num(s.ir) },
    { key: "other_deductions", label: "Otras ded.", align: "right" as const, render: (s: any) => num(s.other_deductions) },
    { key: "net", label: "Neto", align: "right" as const, render: (s: any) => <b className="text-emerald-600">{num(s.net)}</b> },
    { key: "inss_employer", label: "INSS pat.", align: "right" as const, render: (s: any) => num(s.inss_employer) },
    { key: "p", label: "", render: (s: any) => <a className="btn-ghost btn-sm" href={`/nomina/colilla/${s.id}`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} title="Colilla"><Printer size={14} /></a> },
  ];
  return <div>
    <PageHeader title={r.name} subtitle={`${r.number} · ${r.type_label} · ${fdate(r.date_from)} al ${fdate(r.date_to)} · pago ${fdate(r.payment_date)}`} icon={<Wallet size={20} />}
      actions={<>
        <StateBadge state={r.state} />
        {can("data.export") && <button className="btn-secondary" onClick={() => api.download(`/payroll/runs/${id}/export`)}><Download size={15} /> Excel</button>}
        {draft && can("payroll.write") && <button className="btn-secondary" onClick={() => recompute.mutate(undefined)}><RefreshCw size={15} /> Recalcular</button>}
        {draft && can("payroll.post") && <button className="btn-primary" disabled={post.isPending} onClick={() => post.mutate(undefined)}><Check size={15} /> Contabilizar</button>}
        {r.state === "posted" && can("payroll.post") && <button className="btn-primary" onClick={() => setPayOpen({ date: r.payment_date })}><Send size={15} /> Registrar pago</button>}
        {["draft", "posted"].includes(r.state) && can("payroll.post") && <button className="btn-danger" onClick={() => confirm("¿Anular la planilla? Si está contabilizada se revierte su asiento.") && cancel.mutate(undefined)}><X size={15} /> Anular</button>}
      </>} />
    <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <Kpi label="Total devengado" value={money(r.gross)} /><Kpi label="Deducciones (INSS, IR, otras)" value={money(Number(r.inss_employee) + Number(r.ir) + Number(r.other_deductions))} tone="rose" />
      <Kpi label="Neto a pagar" value={money(r.net)} tone="emerald" /><Kpi label="INSS patronal + INATEC" value={money(Number(r.inss_employer) + Number(r.inatec))} tone="amber" />
      <Kpi label="Costo total empresa" value={money(r.employer_cost)} sub={`Provisiones: ${money(Number(r.prov_vacation) + Number(r.prov_aguinaldo) + Number(r.prov_severance))}`} tone="sky" />
    </div>
    {(r.entry_id || r.payment_entry_id) && <p className="mb-3 text-sm">Asientos: {r.entry_id && <Link className="text-brand-600 hover:underline" to={`/asientos/${r.entry_id}`}>planilla</Link>}
      {r.payment_entry_id && <> · <Link className="text-brand-600 hover:underline" to={`/asientos/${r.payment_entry_id}`}>pago</Link></>}</p>}
    {draft && <p className="mb-2 text-xs text-slate-500">Haga clic en un empleado para registrar horas extra, comisiones, bonificaciones o deducciones. Las horas extra se cargan desde Asistencias.</p>}
    <DataTable rows={r.slips} columns={cols} onRowClick={(s) => draft && can("payroll.write") && setSlip({ ...s })} />
    <Modal open={!!slip} onClose={() => setSlip(null)} title={slip ? `Entradas variables · ${slip.employee_name}` : ""} size="sm"
      footer={<><button className="btn-secondary" onClick={() => setSlip(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveSlip.mutate(slip)}>Guardar y recalcular</button></>}>
      {slip && <div className="grid gap-3">
        {[["overtime_hours", "Horas extra (se pagan al doble)"], ["commissions", "Comisiones C$"], ["bonuses", "Bonificaciones C$"], ["other_deductions", "Adelantos, préstamos u otras deducciones C$"]].map(([k, l]) =>
          <Field key={k} label={l}><input className="input" value={slip[k]} onChange={(e) => setSlip({ ...slip, [k]: e.target.value })} /></Field>)}
      </div>}
    </Modal>
    <Modal open={!!payOpen} onClose={() => setPayOpen(null)} title="Registrar pago de planilla" size="sm"
      footer={<><button className="btn-secondary" onClick={() => setPayOpen(null)}>Cancelar</button><button className="btn-primary" disabled={pay.isPending} onClick={() => pay.mutate(payOpen)}>Pagar {money(r.net)}</button></>}>
      {payOpen && <div className="grid gap-3">
        <Field label="Desde la cuenta"><select className="input" value={payOpen.bank_account_id || ""} onChange={(e) => setPayOpen({ ...payOpen, bank_account_id: Number(e.target.value) })}>
          <option value="">Seleccione…</option>{banks.data?.filter((b: any) => b.currency_code === "NIO").map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
        <Field label="Fecha"><input type="date" className="input" value={payOpen.date} onChange={(e) => setPayOpen({ ...payOpen, date: e.target.value })} /></Field>
      </div>}
    </Modal>
  </div>;
}

export function PayslipPrint() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["payslip", id], queryFn: () => api.get<any>(`/payroll/slips/${id}`) });
  useEffect(() => { if (q.data) setTimeout(() => window.print(), 400); }, [q.data]);
  if (!q.data) return <Spinner />;
  const s = q.data;
  const earn: [string, any][] = [["Salario ordinario", s.salary], ["Horas extra", s.overtime_pay], ["Feriados laborados", s.holiday_pay], ["Comisiones", s.commissions], ["Bonificaciones", s.bonuses],
    ["Vacaciones", s.vacation_pay], ["Décimo tercer mes", s.aguinaldo], ["Indemnización", s.severance]];
  const ded: [string, any][] = [["INSS laboral", s.inss_employee], ["IR rentas del trabajo", s.ir], ["Otras deducciones", s.other_deductions]];
  return <div className="mx-auto max-w-2xl bg-white p-8 text-sm text-slate-900">
    <div className="flex justify-between border-b pb-3"><div><h1 className="text-lg font-bold">{s.company.legal_name || s.company.name}</h1><div>RUC {s.company.ruc}</div><div>{s.company.address}</div></div>
      <div className="text-right"><div className="font-semibold">COLILLA DE PAGO</div><div>{s.run.number}</div><div>{s.run.type_label}</div></div></div>
    <div className="my-3 grid grid-cols-2 gap-1"><div>Empleado: <b>{s.employee_name}</b></div><div>Código: {s.employee_code}</div><div>Cédula: {s.identification}</div>
      <div>No. INSS: {s.inss_number}</div><div>Cargo: {s.job_title}</div><div>Período: {fdate(s.run.date_from)} al {fdate(s.run.date_to)}</div><div>Días: {num(s.days_worked)}</div></div>
    <div className="grid grid-cols-2 gap-6">
      <table className="w-full"><thead><tr><th className="border-b text-left">Ingresos</th><th className="border-b text-right">C$</th></tr></thead>
        <tbody>{earn.filter(([, v]) => Number(v)).map(([l, v]) => <tr key={l}><td>{l}</td><td className="text-right">{num(v)}</td></tr>)}
          <tr className="font-bold"><td className="border-t">Total devengado</td><td className="border-t text-right">{num(s.gross)}</td></tr></tbody></table>
      <table className="w-full"><thead><tr><th className="border-b text-left">Deducciones</th><th className="border-b text-right">C$</th></tr></thead>
        <tbody>{ded.map(([l, v]) => <tr key={l}><td>{l}</td><td className="text-right">{num(v)}</td></tr>)}
          <tr className="font-bold"><td className="border-t">Total deducciones</td><td className="border-t text-right">{num(Number(s.inss_employee) + Number(s.ir) + Number(s.other_deductions))}</td></tr></tbody></table>
    </div>
    <div className="mt-4 rounded border p-3 text-right text-base">Neto a recibir: <b>{money(s.net)}</b></div>
    <div className="mt-16 grid grid-cols-2 gap-10 text-center"><div className="border-t pt-1">Recibí conforme</div><div className="border-t pt-1">Autorizado</div></div>
    <p className="mt-6 text-xs text-slate-500">Aporte patronal (no se descuenta al trabajador): INSS {num(s.inss_employer)} · INATEC {num(s.inatec)}</p>
  </div>;
}

export function PayrollSettings() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["payroll-config"], queryFn: () => api.get<any>("/payroll/config") });
  const [cfg, setCfg] = useState<any>(null);
  useEffect(() => { if (q.data) setCfg(q.data); }, [q.data]);
  const save = useAction((c: any) => api.put("/payroll/config", c), { ok: "Configuración de nómina guardada", invalidate: ["payroll-config"] });
  if (!cfg) return <Spinner />;
  const edit = can("payroll.post") && can("settings.manage");
  const nf = (k: string, l: string, hint?: string) => <Field label={l} hint={hint}><input className="input" disabled={!edit} value={cfg[k]} onChange={(e) => setCfg({ ...cfg, [k]: e.target.value })} /></Field>;
  return <div>
    <PageHeader title="Configuración de nómina" subtitle="Tasas y reglas de Nicaragua, editables por empresa" icon={<Wallet size={20} />}
      actions={edit && <button className="btn-primary" onClick={() => save.mutate(cfg)}><Save size={15} /> Guardar</button>} />
    <p className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-900/30 dark:text-amber-200">{cfg.legal_note} Tasa patronal aplicada hoy: <b>{cfg.employer_rate_applied}%</b>.</p>
    <div className="card grid gap-3 p-4 sm:grid-cols-3">
      {nf("inss_employee", "INSS laboral %")}{nf("inss_employer", "INSS patronal % (menos de 50)")}{nf("inss_employer_50plus", "INSS patronal % (50 o más)")}
      {nf("large_employer_threshold", "Trabajadores para tasa mayor")}{nf("inatec", "INATEC %")}{nf("inss_ceiling", "Techo de cotización INSS C$", "0 = sin techo")}
      {nf("overtime_factor", "Factor horas extra", "Art. 62: doble")}{nf("hours_per_day", "Horas de la jornada diaria")}{nf("vacation_days_per_month", "Días de vacaciones por mes", "Art. 76: 2.5")}
      {nf("severance_days_first", "Indemnización: días por año (años 1–3)")}{nf("severance_days_after", "Indemnización: días por año (desde el 4.º)")}{nf("severance_max_days", "Indemnización: tope en días", "Art. 45: 5 meses")}
      <Field label="Provisiones mensuales de prestaciones"><select className="input" disabled={!edit} value={cfg.provisions ? "1" : "0"} onChange={(e) => setCfg({ ...cfg, provisions: e.target.value === "1" })}><option value="1">Sí</option><option value="0">No</option></select></Field>
      <Field label="Permitir vacaciones adelantadas"><select className="input" disabled={!edit} value={cfg.allow_vacation_advance ? "1" : "0"} onChange={(e) => setCfg({ ...cfg, allow_vacation_advance: e.target.value === "1" })}><option value="0">No</option><option value="1">Sí</option></select></Field>
    </div>
    <h3 className="mb-2 mt-5 font-semibold">Tabla progresiva IR rentas del trabajo (anual, Ley 822 art. 23)</h3>
    <div className="card overflow-x-auto"><table className="min-w-full text-sm"><thead><tr><th className="th">Desde C$</th><th className="th">Hasta C$</th><th className="th">% sobre exceso</th><th className="th">Impuesto base C$</th></tr></thead>
      <tbody>{cfg.ir_brackets.map((b: any[], i: number) => <tr key={i}>{b.map((v, j) => <td key={j} className="td"><input className="input" disabled={!edit} value={v ?? ""} placeholder="en adelante"
        onChange={(e) => { const nb = cfg.ir_brackets.map((x: any[]) => [...x]); nb[i][j] = e.target.value === "" ? null : Number(e.target.value); setCfg({ ...cfg, ir_brackets: nb }); }} /></td>)}</tr>)}</tbody></table></div>
    <h3 className="mb-2 mt-5 font-semibold">Cuentas contables</h3>
    <div className="card grid gap-3 p-4 sm:grid-cols-4">{Object.entries({ inss_payable: "INSS por pagar", inatec_payable: "INATEC por pagar", ir_payable: "IR retenido", salaries_payable: "Salarios por pagar",
      vacation_payable: "Vacaciones por pagar", aguinaldo_payable: "Aguinaldo por pagar", severance_payable: "Indemnización por pagar", employee_advances: "Adelantos a empleados" }).map(([k, l]) =>
      <Field key={k} label={l}><input className="input font-mono" disabled={!edit} value={cfg.accounts[k]} onChange={(e) => setCfg({ ...cfg, accounts: { ...cfg.accounts, [k]: e.target.value } })} /></Field>)}</div>
    <p className="mt-2 text-xs text-slate-500">El gasto se registra en el grupo del departamento (611 administración, 621 operación, 631 ventas): 01 salarios, 02 comisiones, 04 bonificaciones, 05 horas extra, 08 INSS patronal, 09 INATEC, 11 aguinaldo, 12 vacaciones, 13 indemnización.</p>
  </div>;
}

// =============================================================== ASISTENCIAS
export function AttendancePage() {
  const { can } = useAuth();
  const [range, setRange] = useState({ date_from: today().slice(0, 8) + "01", date_to: today(), employee_id: "" });
  const q = useQuery({ queryKey: ["attendance", range], queryFn: () => api.get<any[]>("/attendance", range) });
  const emps = useEmployees();
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((a: any) => api.post("/attendance", a), { ok: "Asistencia registrada", invalidate: ["attendance"], onDone: () => setEdit(null) });
  const del = useAction((id: number) => api.del(`/attendance/${id}`), { ok: "Registro eliminado", invalidate: ["attendance"] });
  const imp = useAction((f: File) => { const fd = new FormData(); fd.append("file", f); return api.upload("/attendance/import", fd); },
    { ok: (r) => (r.ok ? `${r.imported} marcaciones importadas` : `Errores: ${r.errors.slice(0, 3).join(" · ")}`), invalidate: ["attendance"] });
  const rows = q.data || [];
  const tot = rows.reduce((s, a) => ({ w: s.w + Number(a.worked_hours), o: s.o + Number(a.overtime_hours), l: s.l + (a.status === "late" ? 1 : 0), x: s.x + (a.status === "absent" ? 1 : 0) }), { w: 0, o: 0, l: 0, x: 0 });
  const ST: Record<string, ["emerald" | "amber" | "rose", string]> = { present: ["emerald", "Presente"], late: ["amber", "Tardanza"], absent: ["rose", "Ausente"] };
  return <div>
    <PageHeader title="Asistencias" subtitle="Marcaciones, horas trabajadas y horas extra (se cargan automáticamente a la planilla)" icon={<Fingerprint size={20} />}
      actions={can("attendance.write") && <>
        <label className="btn-secondary cursor-pointer" title="Excel con columnas Código, Fecha, Entrada, Salida"><Upload size={15} /> Importar marcaciones
          <input type="file" accept=".xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && imp.mutate(e.target.files[0])} /></label>
        <button className="btn-primary" onClick={() => setEdit({ date: today(), check_in: "08:00", check_out: "17:00", status: "present" })}><Plus size={15} /> Registrar</button></>} />
    <div className="mb-3 flex flex-wrap gap-2">
      <input type="date" className="input w-auto" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} />
      <input type="date" className="input w-auto" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} />
      <select className="input w-auto" value={range.employee_id} onChange={(e) => setRange({ ...range, employee_id: e.target.value })}><option value="">Todos los empleados</option>
        {emps.data?.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}</select>
    </div>
    <div className="mb-4 grid gap-3 sm:grid-cols-4"><Kpi label="Horas trabajadas" value={num(tot.w)} /><Kpi label="Horas extra" value={num(tot.o)} tone="amber" /><Kpi label="Tardanzas" value={tot.l} tone="sky" /><Kpi label="Ausencias" value={tot.x} tone="rose" /></div>
    {q.isLoading ? <Spinner /> : <DataTable rows={rows} columns={[
      { key: "date", label: "Fecha", render: (a) => fdate(a.date) }, { key: "employee_name", label: "Empleado" },
      { key: "check_in", label: "Entrada", render: (a) => a.check_in?.slice(0, 5) }, { key: "check_out", label: "Salida", render: (a) => a.check_out?.slice(0, 5) },
      { key: "worked_hours", label: "Horas", align: "right", render: (a) => num(a.worked_hours) }, { key: "overtime_hours", label: "Extra", align: "right", render: (a) => num(a.overtime_hours) },
      { key: "status", label: "Estado", render: (a) => <span className="flex flex-wrap gap-1"><Badge color={ST[a.status][0]}>{ST[a.status][1]}</Badge>{a.leave_label && <Badge color="sky">{a.leave_label}</Badge>}</span> },
      ...(can("attendance.write") ? [{ key: "x", label: "", render: (a: any) => <button className="btn-ghost btn-sm" onClick={() => confirm("¿Eliminar la marcación?") && del.mutate(a.id)}><X size={14} /></button> }] : []),
    ]} />}
    <Modal open={!!edit} onClose={() => setEdit(null)} title="Registrar asistencia" size="sm"
      footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate(edit)}>Guardar</button></>}>
      {edit && <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Empleado" className="sm:col-span-2"><EmployeeSelect value={edit.employee_id} onChange={(v) => setEdit({ ...edit, employee_id: v })} /></Field>
        <Field label="Fecha"><input type="date" className="input" value={edit.date} onChange={(e) => setEdit({ ...edit, date: e.target.value })} /></Field>
        <Field label="Estado"><select className="input" value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}><option value="present">Presente</option><option value="late">Tardanza</option><option value="absent">Ausente</option></select></Field>
        <Field label="Entrada"><input type="time" className="input" value={edit.check_in || ""} onChange={(e) => setEdit({ ...edit, check_in: e.target.value || null })} /></Field>
        <Field label="Salida"><input type="time" className="input" value={edit.check_out || ""} onChange={(e) => setEdit({ ...edit, check_out: e.target.value || null })} /></Field>
        <Field label="Horas extra (opcional)" hint="Vacío = se calculan sobre la jornada" className="sm:col-span-2"><input className="input" value={edit.overtime_hours ?? ""} onChange={(e) => setEdit({ ...edit, overtime_hours: e.target.value === "" ? null : e.target.value })} /></Field>
      </div>}
    </Modal>
  </div>;
}

// =============================================================== VACACIONES Y PERMISOS
const LEAVE_VIEWS: Record<string, [string, string]> = {
  requests: ["Solicitudes de vacaciones y permisos", "Registre solicitudes; quedan pendientes hasta su aprobación"],
  pending: ["Pendientes de aprobación", "Apruebe o rechace las solicitudes. Al aprobar, las ausencias en Asistencias quedan justificadas"],
  approved: ["Ausencias aprobadas", "Se reflejan en Asistencias y en la Nómina del período (permisos sin goce, subsidios)"],
  history: ["Historial de ausencias", "Todas las solicitudes, incluidas las rechazadas y canceladas"],
  balances: ["Saldos de vacaciones", "15 días por cada 6 meses trabajados (art. 76 del Código del Trabajo)"],
  permissions: ["Control de permisos", "Permisos con y sin goce, subsidios y otras ausencias distintas de vacaciones"],
};

export function LeavesPage({ view = "requests" }: { view?: string }) {
  const { can } = useAuth();
  const [f, setF] = useState({ q: "", date_from: "", date_to: "" });
  const state = view === "pending" ? "pending" : view === "approved" ? "approved" : undefined;
  const q = useQuery({ queryKey: ["leaves", state || "all"], queryFn: () => api.get<any[]>("/leaves", state ? { state } : {}), enabled: view !== "balances" });
  const bal = useQuery({ queryKey: ["leave-balances"], queryFn: () => api.get<any[]>("/leaves/balances"), enabled: view === "balances" });
  const [form, setForm] = useState<any>(null);
  const inv = ["leaves", "leave-balances", "hr-summary", "employee", "attendance"];
  const req = useAction((x: any) => api.post("/leaves", x), { ok: "Solicitud registrada", invalidate: inv, onDone: () => setForm(null) });
  const act = useAction(({ id, a }: { id: number; a: string }) => api.post(`/leaves/${id}/${a}`), { ok: "Solicitud actualizada", invalidate: inv });
  const t = f.q.toLowerCase();
  const rows = (q.data || []).filter((l) => (view !== "permissions" || l.leave_type !== "vacation") && (view !== "requests" || ["pending", "approved"].includes(l.state))
    && (!t || `${l.employee_name} ${l.reason || ""} ${l.type_label}`.toLowerCase().includes(t)) && (!f.date_from || l.date_to >= f.date_from) && (!f.date_to || l.date_from <= f.date_to));
  const [title, sub] = LEAVE_VIEWS[view] || LEAVE_VIEWS.requests;
  const totalDays = rows.filter((l) => l.state === "approved").reduce((s2, l) => s2 + Number(l.days || 0), 0);
  return <div>
    <PageHeader title={title} subtitle={sub}
      actions={can("leaves.request") && view !== "balances" && <button className="btn-primary" onClick={() => setForm({ leave_type: view === "permissions" ? "paid" : "vacation", date_from: today(), date_to: today() })}><Plus size={15} /> Nueva solicitud</button>} />
    {view === "balances" ? (bal.isLoading ? <Spinner /> : <DataTable rows={bal.data || []} columns={[
      { key: "code", label: "Código" }, { key: "employee_name", label: "Empleado" }, { key: "hire_date", label: "Ingreso", render: (b) => fdate(b.hire_date) },
      { key: "accrued", label: "Acumuladas", align: "right", render: (b) => num(b.accrued) }, { key: "taken", label: "Gozadas", align: "right", render: (b) => num(b.taken) },
      { key: "paid", label: "Pagadas", align: "right", render: (b) => num(b.paid) }, { key: "balance", label: "Saldo (días)", align: "right", render: (b) => <b>{num(b.balance)}</b> }]} />)
      : <>
        <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-4">
          <input className="input" placeholder="Empleado, tipo o motivo" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
          <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
          <p className="self-center text-xs text-slate-500">{rows.length} solicitudes · {num(totalDays)} días aprobados</p>
        </div>
        {q.isLoading ? <Spinner /> : <DataTable rows={rows} searchable={false} columns={[
        { key: "employee_name", label: "Empleado" }, { key: "type_label", label: "Tipo" },
        { key: "date_from", label: "Desde", render: (l) => fdate(l.date_from) }, { key: "date_to", label: "Hasta", render: (l) => fdate(l.date_to) },
        { key: "days", label: "Días", align: "right", render: (l) => num(l.days) }, { key: "reason", label: "Motivo" },
        { key: "state", label: "Estado", render: (l) => <Badge color={LEAVE_STATE[l.state][0]}>{LEAVE_STATE[l.state][1]}</Badge> },
        { key: "a", label: "", render: (l) => <div className="flex gap-1">
          {l.state === "pending" && can("leaves.approve") && <><button className="btn-ghost btn-sm text-emerald-600" title="Aprobar" onClick={() => act.mutate({ id: l.id, a: "approve" })}><Check size={14} /></button>
            <button className="btn-ghost btn-sm text-rose-600" title="Rechazar" onClick={() => act.mutate({ id: l.id, a: "reject" })}><X size={14} /></button></>}
          {(l.state === "pending" || (l.state === "approved" && can("leaves.approve"))) && can("leaves.request") && <button className="btn-ghost btn-sm" onClick={() => confirm("¿Cancelar la solicitud?") && act.mutate({ id: l.id, a: "cancel" })}>Cancelar</button>}
        </div> }]} />}
      </>}
    <Modal open={!!form} onClose={() => setForm(null)} title="Solicitud de ausencia" size="sm"
      footer={<><button className="btn-secondary" onClick={() => setForm(null)}>Cancelar</button><button className="btn-primary" disabled={req.isPending} onClick={() => req.mutate(form)}>Enviar</button></>}>
      {form && <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Empleado" className="sm:col-span-2"><EmployeeSelect value={form.employee_id} onChange={(v) => setForm({ ...form, employee_id: v })} /></Field>
        <Field label="Tipo" className="sm:col-span-2"><select className="input" value={form.leave_type} onChange={(e) => setForm({ ...form, leave_type: e.target.value })}>
          {Object.entries(LEAVE_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <Field label="Desde"><input type="date" className="input" value={form.date_from} onChange={(e) => setForm({ ...form, date_from: e.target.value })} /></Field>
        <Field label="Hasta"><input type="date" className="input" value={form.date_to} onChange={(e) => setForm({ ...form, date_to: e.target.value })} /></Field>
        <Field label="Días" hint="Vacío = calculado sin domingos" className="sm:col-span-2"><input className="input" value={form.days ?? ""} onChange={(e) => setForm({ ...form, days: e.target.value || null })} /></Field>
        <Field label="Motivo" className="sm:col-span-2"><input className="input" value={form.reason || ""} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
        {["unpaid", "sick", "maternity"].includes(form.leave_type) && <p className="sm:col-span-2 text-xs text-amber-700">Estos días se descuentan del salario en la planilla (los subsidios los paga el INSS).</p>}
      </div>}
    </Modal>
  </div>;
}


// =============================================================== FERIADOS
export function HolidaysPage() {
  const { can } = useAuth();
  const [year, setYear] = useState(new Date().getFullYear());
  const [edit, setEdit] = useState<any>(null);
  const q = useQuery({ queryKey: ["holidays", year], queryFn: () => api.get<any>("/hr/holidays", { year }) });
  const save = useAction((h: any) => (h.id ? api.put(`/hr/holidays/${h.id}`, h) : api.post("/hr/holidays", h)), { ok: "Feriado guardado", invalidate: ["holidays"], onDone: () => setEdit(null) });
  const del = useAction((id: number) => api.del(`/hr/holidays/${id}`), { ok: "Feriado eliminado", invalidate: ["holidays"] });
  const COLORS: Record<string, "brand" | "amber" | "slate"> = { national: "brand", local: "amber", company: "slate" };
  return <div>
    <PageHeader title="Feriados" subtitle="No se descuentan de las vacaciones y las horas trabajadas en ellos se pagan como extraordinarias en la planilla" icon={<CalendarDays size={20} />}
      actions={<div className="flex items-center gap-2">
        <select className="input w-auto" value={year} onChange={(e) => setYear(Number(e.target.value))}>{[-1, 0, 1, 2].map((d) => { const y = new Date().getFullYear() + d; return <option key={y} value={y}>{y}</option>; })}</select>
        {can("hr.write") && <button className="btn-primary" onClick={() => setEdit({ date: `${year}-08-01`, name: "", scope: "local", paid: true })}><Plus size={15} /> Feriado local</button>}
      </div>} />
    {q.data?.legal_note && <p className="mb-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-800/50 dark:text-slate-300">{q.data.legal_note}</p>}
    {q.isLoading ? <Spinner /> : <DataTable rows={q.data?.items || []} searchable={false} columns={[
      { key: "date", label: "Fecha", render: (h) => <span className="font-medium">{fdate(h.date)}</span> }, { key: "weekday", label: "Día", render: (h) => <span className="capitalize">{h.weekday}</span> },
      { key: "name", label: "Feriado" }, { key: "scope", label: "Tipo", render: (h) => <Badge color={COLORS[h.scope] || "slate"}>{h.scope_label}</Badge> },
      { key: "paid", label: "Con goce", render: (h) => (h.paid ? "Sí" : "No") },
      { key: "actions", label: "", align: "right", render: (h) => can("hr.write") && <span className="flex justify-end gap-1">
        <button className="btn-ghost btn-sm" onClick={() => setEdit(h)} aria-label="Editar"><Pencil size={13} /></button>
        <button className="btn-ghost btn-sm text-rose-600" onClick={() => del.mutate(h.id)} aria-label="Eliminar"><Trash2 size={13} /></button></span> }]} />}
    <Modal open={!!edit} onClose={() => setEdit(null)} title="Feriado" size="sm"
      footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" disabled={!edit?.name || save.isPending} onClick={() => save.mutate(edit)}>Guardar</button></>}>
      {edit && <div className="grid gap-3">
        <Field label="Fecha"><input type="date" className="input" value={edit.date} onChange={(e) => setEdit({ ...edit, date: e.target.value })} /></Field>
        <Field label="Nombre"><input className="input" value={edit.name} placeholder="Ej.: Fiestas patronales de Santo Domingo" onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Tipo"><select className="input" value={edit.scope} onChange={(e) => setEdit({ ...edit, scope: e.target.value })}>
          <option value="national">Nacional</option><option value="local">Local (municipio)</option><option value="company">De la empresa</option></select></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.paid} onChange={(e) => setEdit({ ...edit, paid: e.target.checked })} /> Descanso con goce de salario</label>
      </div>}
    </Modal>
  </div>;
}

// =============================================================== REPORTES INSS (SIE) Y DGI (VET)
export function PayrollReportsPage() {
  const { can } = useAuth();
  const now = new Date();
  const [tab, setTab] = useState("inss");
  const [ym, setYm] = useState({ year: now.getFullYear(), month: now.getMonth() + 1 });
  const inss = useQuery({ queryKey: ["inss-report", ym], queryFn: () => api.get<any>("/payroll/reports/inss", ym), enabled: tab === "inss" });
  const vet = useQuery({ queryKey: ["vet-report", ym], queryFn: () => api.get<any>("/payroll/reports/vet", ym), enabled: tab === "vet" });
  const dl = (kind: string) => api.download(`/payroll/reports/${kind}`, { ...ym, format: "xlsx" }, `${kind}.xlsx`);
  const d = tab === "inss" ? inss.data : vet.data;
  return <div>
    <PageHeader title="Reportes de planilla" subtitle="Reporte mensual al INSS (SIE) y retenciones IR de rentas del trabajo para la VET de la DGI" icon={<FileSpreadsheet size={20} />}
      actions={<div className="flex flex-wrap items-center gap-2">
        <select className="input w-auto" value={ym.month} onChange={(e) => setYm({ ...ym, month: Number(e.target.value) })}>{MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select>
        <input type="number" className="input w-24" value={ym.year} onChange={(e) => setYm({ ...ym, year: Number(e.target.value) })} />
        {can("data.export") && <button className="btn-primary" onClick={() => dl(tab)}><Download size={15} /> Descargar Excel</button>}
      </div>} />
    <Tabs tabs={[{ key: "inss", label: "INSS (SIE)" }, { key: "vet", label: "DGI · VET IR salarios" }]} value={tab} onChange={setTab} />
    {!d ? <Spinner /> : <>
      {(d.warnings || []).length > 0 && <div className="mb-3 space-y-1 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-900/20 dark:text-amber-200">{d.warnings.map((w: string) => <p key={w}>⚠ {w}</p>)}</div>}
      {tab === "inss" ? <>
        <div className="mb-4 grid gap-3 sm:grid-cols-4">
          <Kpi label="Salarios reportados" value={money(d.totals.inss_base)} /><Kpi label="INSS laboral" value={money(d.totals.inss_employee)} />
          <Kpi label="INSS patronal" value={money(d.totals.inss_employer)} tone="amber" /><Kpi label="Total a pagar al INSS" value={money(d.totals.total_inss)} tone="emerald" />
        </div>
        <DataTable rows={d.rows} columns={[
          { key: "inss_number", label: "N.º INSS" }, { key: "name", label: "Trabajador" }, { key: "days", label: "Días", align: "right", render: (r) => num(r.days) },
          { key: "weeks", label: "Semanas", align: "right", render: (r) => num(r.weeks) }, { key: "inss_base", label: "Salario reportado", align: "right", render: (r) => num(r.inss_base) },
          { key: "inss_employee", label: "Laboral", align: "right", render: (r) => num(r.inss_employee) }, { key: "inss_employer", label: "Patronal", align: "right", render: (r) => num(r.inss_employer) },
          { key: "total_inss", label: "Total", align: "right", render: (r) => <b>{num(r.total_inss)}</b> }]} />
        <h3 className="mb-2 mt-5 font-semibold">Novedades del mes</h3>
        <DataTable rows={d.news} searchable={false} empty="Sin altas, bajas ni subsidios en el mes" columns={[
          { key: "type", label: "Novedad" }, { key: "name", label: "Trabajador" }, { key: "inss_number", label: "N.º INSS" },
          { key: "date", label: "Fecha", render: (r) => fdate(r.date) }, { key: "detail", label: "Detalle" }]} />
        <p className="mt-3 text-xs text-slate-500">{d.note}</p>
      </> : <>
        <div className="mb-4 grid gap-3 sm:grid-cols-3"><Kpi label="IR retenido en planilla" value={money(d.total)} tone="emerald" /><Kpi label="Trabajadores" value={d.rows.length} /></div>
        <DataTable rows={d.rows} columns={[
          { key: "ruc", label: "Cédula" }, { key: "partner", label: "Trabajador" }, { key: "gross", label: "Ingreso bruto", align: "right", render: (r) => num(r.gross) },
          { key: "inss", label: "INSS", align: "right", render: (r) => num(r.inss) }, { key: "base", label: "Base imponible", align: "right", render: (r) => num(r.base) },
          { key: "withheld", label: "IR retenido", align: "right", render: (r) => <b>{num(r.withheld)}</b> }, { key: "rate", label: "Alícuota %", align: "right" },
          { key: "renglon", label: "Renglón VET" }]} />
        <p className="mt-3 text-xs text-slate-500">El Excel trae la hoja «VET IR salarios» sin encabezados ni totales, lista para la carga en la VET. Estas retenciones también se suman en la declaración mensual (DGI · DMI). La carga en la VET la hace el contador con el usuario de la empresa.</p>
      </>}
    </>}
  </div>;
}
