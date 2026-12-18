import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Coins, Database, Download, FileSpreadsheet, History, Lock, Percent, Plus, Settings, ShieldCheck, Trash2, Unlock, Upload } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, fdatetime, money, monthName, num, today } from "../lib/format";
import { accLabel, useAccounts, useAction, useCompany, useTaxes } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { Badge, Confirm, DataTable, Field, Modal, PageHeader, SearchSelect, Spinner, StateBadge, Tabs } from "../components/ui";
import { ImportCatalog } from "./Accounts";

export function Taxes() {
  const { can } = useAuth();
  const taxes = useTaxes();
  const accounts = useAccounts();
  const [edit, setEdit] = useState<any>(null);
  const save = useAction((t: any) => (t.id ? api.put(`/taxes/${t.id}`, t) : api.post("/taxes", t)), { ok: "Impuesto guardado", invalidate: ["taxes"], onDone: () => setEdit(null) });
  const KIND: Record<string, string> = { vat_sale: "IVA ventas", vat_purchase: "IVA compras", withholding_ir: "Retención IR", withholding_municipal: "Retención municipal", municipal: "Municipal", payroll: "Cargas sociales", other: "Otro" };
  return (
    <div>
      <PageHeader title="Impuestos y retenciones" subtitle="Configuración fiscal por empresa (Nicaragua). Las tasas deben ser verificadas por el contador conforme a la normativa vigente." icon={<Percent size={20} />}
        actions={can("taxes.write") && <button className="btn-primary" onClick={() => setEdit({ tax_kind: "other", scope: "both", rate: 0, is_withholding: false, active: true, verified: false })}><Plus size={15} /> Nuevo</button>} />
      <div className="card mb-4 border-l-4 border-l-amber-500 p-3 text-sm text-slate-600 dark:text-slate-300">
        Valores de referencia cargados: IVA 15% (Ley 822), retención IR 2% y 10%, IMI 1%, INSS laboral 7% y patronal 21.5% / 22.5% (Decreto 06-2019), INATEC 2%. Marque cada impuesto como <b>verificado</b> una vez confirmado por su contador; mientras tanto el sistema mostrará una alerta.
      </div>
      {taxes.isLoading ? <Spinner /> : <DataTable rows={taxes.data || []} onRowClick={(t) => can("taxes.write") && setEdit(t)} columns={[
        { key: "code", label: "Código", render: (t) => <span className="font-mono text-xs">{t.code}</span> }, { key: "name", label: "Nombre" },
        { key: "tax_kind", label: "Clase", render: (t) => KIND[t.tax_kind] || t.tax_kind }, { key: "scope", label: "Aplica a", render: (t) => ({ sale: "Ventas", purchase: "Compras", both: "Ambos", payroll: "Planilla" } as any)[t.scope] },
        { key: "rate", label: "Tasa", align: "right", render: (t) => `${Number(t.rate)}%` }, { key: "account_code", label: "Cuenta", render: (t) => t.account_code && <span className="text-xs">{t.account_code} {t.account_name}</span> },
        { key: "legal_basis", label: "Base legal", className: "max-w-xs truncate text-xs" },
        { key: "verified", label: "Verificado", render: (t) => (t.verified ? <Badge color="emerald">Sí</Badge> : <Badge color="amber">Pendiente</Badge>) },
        { key: "active", label: "Activo", render: (t) => (t.active ? "Sí" : "No") }]} />}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? `Editar ${edit.code}` : "Nuevo impuesto"} footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate({ ...edit, rate: Number(edit.rate) })}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Código"><input className="input" value={edit.code || ""} disabled={!!edit.id} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Nombre"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Clase"><select className="input" value={edit.tax_kind} onChange={(e) => setEdit({ ...edit, tax_kind: e.target.value })}>{Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Aplica a"><select className="input" value={edit.scope} onChange={(e) => setEdit({ ...edit, scope: e.target.value })}><option value="sale">Ventas</option><option value="purchase">Compras</option><option value="both">Ambos</option><option value="payroll">Planilla</option></select></Field>
          <Field label="Tasa (%)"><input className="input" value={edit.rate} onChange={(e) => setEdit({ ...edit, rate: e.target.value })} /></Field>
          <Field label="Cuenta contable"><SearchSelect items={(accounts.data || []).filter((a) => !a.is_group)} value={edit.account_id} label={accLabel} onChange={(v) => setEdit({ ...edit, account_id: v })} /></Field>
          <Field label="Base legal" className="sm:col-span-2"><input className="input" value={edit.legal_basis || ""} onChange={(e) => setEdit({ ...edit, legal_basis: e.target.value })} /></Field>
          <div className="flex flex-wrap gap-4 sm:col-span-2">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_withholding} onChange={(e) => setEdit({ ...edit, is_withholding: e.target.checked })} /> Es retención (se aplica al pagar)</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.verified} onChange={(e) => setEdit({ ...edit, verified: e.target.checked })} /> Verificado por el contador</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activo</label>
          </div>
        </div>}
      </Modal>
    </div>
  );
}

export function Currency() {
  const { can } = useAuth();
  const rates = useQuery({ queryKey: ["rates"], queryFn: () => api.get<any[]>("/exchange-rates", { currency: "USD", limit: 200 }) });
  const [r, setR] = useState({ date: today(), rate: "36.6243", source: "BCN" });
  const [revDate, setRevDate] = useState(today());
  const [preview, setPreview] = useState<any>(null);
  const add = useAction(() => api.post("/exchange-rates", { currency_code: "USD", ...r, rate: Number(r.rate) }), { ok: "Tipo de cambio registrado", invalidate: ["rates", "rate"] });
  const prev = useAction(() => api.post("/fx-revaluation", { date: revDate, preview: true }), { onDone: setPreview });
  const post = useAction(() => api.post("/fx-revaluation", { date: revDate, preview: false }), { ok: (x) => (x.entry ? `Asiento ${x.entry} de diferencial cambiario registrado` : "Sin diferencias a registrar"), onDone: () => setPreview(null) });
  return (
    <div>
      <PageHeader title="Monedas y tipo de cambio" subtitle="Córdoba (NIO) como moneda funcional y Dólar (USD); diferencial cambiario no realizado" icon={<Coins size={20} />} />
      <div className="grid gap-4 xl:grid-cols-2">
        <div>
          {can("currency.write") && <div className="card mb-3 flex flex-wrap items-end gap-2 p-3">
            <Field label="Fecha"><input type="date" className="input" value={r.date} onChange={(e) => setR({ ...r, date: e.target.value })} /></Field>
            <Field label="C$ por US$1"><input className="input w-32" value={r.rate} onChange={(e) => setR({ ...r, rate: e.target.value })} /></Field>
            <Field label="Fuente"><input className="input w-28" value={r.source} onChange={(e) => setR({ ...r, source: e.target.value })} /></Field>
            <button className="btn-primary" onClick={() => add.mutate(undefined)}>Registrar</button>
          </div>}
          <p className="mb-2 text-xs text-slate-500">El BCN mantiene deslizamiento cambiario de 0% (C$36.6243 por US$) durante 2026 y 2027. Si no existe tasa para una fecha se usa la última registrada.</p>
          <DataTable rows={rates.data || []} searchable={false} pageSize={12} columns={[{ key: "date", label: "Fecha", render: (x) => fdate(x.date) }, { key: "rate", label: "C$ por US$", align: "right", render: (x) => Number(x.rate).toFixed(4) }, { key: "source", label: "Fuente" }]} />
        </div>
        <div className="card p-4">
          <h3 className="font-semibold">Diferencial cambiario (revaluación)</h3>
          <p className="mb-3 text-sm text-slate-500">Actualiza al tipo de cambio de cierre los saldos en US$ de cajas, bancos, cuentas por cobrar y por pagar, y registra la ganancia (71105000) o pérdida (64107000) cambiaria.</p>
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Fecha de cierre"><input type="date" className="input" value={revDate} onChange={(e) => setRevDate(e.target.value)} /></Field>
            <button className="btn-secondary" onClick={() => prev.mutate(undefined)}>Calcular</button>
            {preview && preview.detail.length > 0 && can("entries.post") && <button className="btn-primary" onClick={() => post.mutate(undefined)}>Contabilizar</button>}
          </div>
          {preview && <div className="mt-3 overflow-x-auto">
            {!preview.detail.length ? <p className="text-sm text-emerald-600">Sin diferencias: los saldos ya están al tipo de cambio vigente.</p> : (
              <table className="min-w-full text-sm"><thead><tr><th className="th">Cuenta</th><th className="th text-right">Saldo US$</th><th className="th text-right">En libros C$</th><th className="th text-right">Revaluado</th><th className="th text-right">Diferencia</th></tr></thead>
                <tbody>{preview.detail.map((x: any, i: number) => <tr key={i}><td className="td">{x.account}</td><td className="td num">{num(x.balance_currency)}</td><td className="td num">{num(x.balance_nio)}</td><td className="td num">{num(x.revalued)}</td><td className="td num">{num(x.difference)}</td></tr>)}</tbody>
                <tfoot><tr className="font-bold"><td className="td" colSpan={4}>Efecto neto</td><td className="td num">{num(preview.net)}</td></tr></tfoot></table>)}
          </div>}
        </div>
      </div>
    </div>
  );
}

export function Periods() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["fiscal-years"], queryFn: () => api.get<any[]>("/fiscal-years") });
  const [closeFy, setCloseFy] = useState<any>(null);
  const act = (url: string, ok: string) => api.post(url).then((r) => r);
  const period = useAction((x: { id: number; op: string }) => act(`/periods/${x.id}/${x.op}`, ""), { ok: "Período actualizado", invalidate: ["fiscal-years"] });
  const fy = useAction((x: { id: number; op: string }) => api.post(`/fiscal-years/${x.id}/${x.op}`), { ok: (r) => (r.closing_entry !== undefined ? `Ejercicio cerrado. Resultado C$ ${num(r.net_result)} trasladado a Resultados Acumulados` : "Ejercicio reabierto"), invalidate: ["fiscal-years", "entries"], onDone: () => setCloseFy(null) });
  const create = useAction((year: number) => api.post("/fiscal-years", { year }), { ok: "Ejercicio creado", invalidate: ["fiscal-years"] });
  return (
    <div>
      <PageHeader title="Períodos fiscales, apertura y cierre" subtitle="Los períodos cerrados no admiten movimientos. El cierre anual salda las cuentas de resultados y traslada la utilidad." icon={<CalendarClock size={20} />}
        actions={can("periods.manage") && <button className="btn-secondary" onClick={() => create.mutate((q.data?.[0]?.year || new Date().getFullYear()) + 1)}><Plus size={15} /> Crear ejercicio {(q.data?.[0]?.year || new Date().getFullYear()) + 1}</button>} />
      {q.isLoading ? <Spinner /> : q.data?.map((y) => (
        <div key={y.id} className="card mb-4 p-4">
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h3 className="text-lg font-semibold">Ejercicio {y.year}</h3><StateBadge state={y.state} />
            <span className="ml-auto flex gap-2">
              {y.state === "open" && can("periods.manage") && <button className="btn-primary" onClick={() => setCloseFy(y)}><Lock size={14} /> Cerrar ejercicio</button>}
              {y.state === "closed" && can("periods.reopen") && <button className="btn-secondary" onClick={() => fy.mutate({ id: y.id, op: "reopen" })}><Unlock size={14} /> Reabrir ejercicio</button>}
            </span>
          </div>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-12">
            {y.periods.map((p: any) => (
              <div key={p.id} className={`rounded-lg border p-2 text-center text-sm ${p.state === "closed" ? "border-slate-300 bg-slate-100 dark:border-slate-700 dark:bg-slate-800" : "border-sky-200 bg-sky-50 dark:border-sky-900 dark:bg-sky-900/20"}`}>
                <p className="font-medium">{monthName(p.month)}</p>
                <p className="text-[11px] text-slate-500">{p.state === "closed" ? "Cerrado" : "Abierto"}</p>
                {y.state === "open" && (p.state === "open" ? can("periods.manage") && <button className="mt-1 text-[11px] text-brand-600 hover:underline" onClick={() => period.mutate({ id: p.id, op: "close" })}>Cerrar</button>
                  : can("periods.reopen") && <button className="mt-1 text-[11px] text-brand-600 hover:underline" onClick={() => period.mutate({ id: p.id, op: "reopen" })}>Reabrir</button>)}
              </div>
            ))}
          </div>
        </div>
      ))}
      <Confirm open={!!closeFy} title={`Cerrar ejercicio ${closeFy?.year}`} text="Se generará el asiento de cierre (saldando ingresos, costos y gastos contra Resultado del Período), el traslado a Resultados Acumulados al 1 de enero siguiente y se cerrarán los 12 períodos. Requiere que no existan borradores." onClose={() => setCloseFy(null)} onConfirm={() => fy.mutate({ id: closeFy.id, op: "close" })} />
    </div>
  );
}

export function Users() {
  const { company } = useAuth();
  const [tab, setTab] = useState("users");
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<any[]>("/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<any[]>("/roles") });
  const perms = useQuery({ queryKey: ["permissions"], queryFn: () => api.get<any[]>("/permissions") });
  const companyQ = useCompany();
  const [edit, setEdit] = useState<any>(null);
  const [role, setRole] = useState<any>(null);
  const save = useAction((u: any) => (u.id ? api.put(`/users/${u.id}`, u) : api.post("/users", u)), { ok: "Usuario guardado", invalidate: ["users"], onDone: () => setEdit(null) });
  const remove = useAction((id: number) => api.del(`/users/${id}`), { ok: "Acceso retirado", invalidate: ["users"] });
  const reset2fa = useAction((id: number) => api.post(`/users/${id}/reset-2fa`), { ok: "Verificación en dos pasos restablecida: el usuario podrá entrar solo con su contraseña y configurarla de nuevo", invalidate: ["users"], onDone: () => setEdit(null) });
  const saveRole = useAction((r: any) => (r.id ? api.put(`/roles/${r.id}`, r) : api.post("/roles", r)), { ok: "Rol guardado", invalidate: ["roles"], onDone: () => setRole(null) });
  const modules = Array.from(new Set((perms.data || []).map((p) => p.module)));
  return (
    <div>
      <PageHeader title="Usuarios, roles y permisos" subtitle={`Acceso a ${company?.name}`} icon={<ShieldCheck size={20} />}
        actions={tab === "users" ? <button className="btn-primary" onClick={() => setEdit({ active: true, role_id: roles.data?.find((r) => r.code === "consulta")?.id })}><Plus size={15} /> Nuevo usuario</button>
          : <button className="btn-primary" onClick={() => setRole({ code: "", name: "", permissions: ["dashboard.read"] })}><Plus size={15} /> Nuevo rol</button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "users", label: "Usuarios" }, { key: "roles", label: "Roles y permisos" }]} />
      {tab === "users" ? (
        <DataTable rows={users.data || []} onRowClick={(u) => setEdit({ ...u, password: "" })} columns={[
          { key: "full_name", label: "Nombre" }, { key: "email", label: "Correo" }, { key: "role", label: "Rol", render: (u) => <Badge color="brand">{u.role}</Badge> },
          { key: "last_login", label: "Último acceso", render: (u) => fdatetime(u.last_login) }, { key: "active", label: "Estado", render: (u) => (u.active ? <Badge color="emerald">Activo</Badge> : <Badge color="rose">Inactivo</Badge>) },
          { key: "totp_enabled", label: "2 pasos", render: (u) => (u.totp_enabled ? <Badge color="emerald">Activa</Badge> : <span className="text-xs text-slate-400">No</span>) },
          { key: "x", label: "", sortable: false, render: (u) => <button className="btn-ghost btn-sm text-rose-600" onClick={(e) => { e.stopPropagation(); remove.mutate(u.id); }}><Trash2 size={13} /></button> }]} />
      ) : (
        <DataTable rows={roles.data || []} onRowClick={(r) => r.code !== "superadmin" && setRole(r)} columns={[
          { key: "name", label: "Rol" }, { key: "description", label: "Descripción" }, { key: "permissions", label: "Permisos", render: (r) => `${r.permissions.length} de ${perms.data?.length || 0}` },
          { key: "is_system", label: "Tipo", render: (r) => (r.is_system ? "Predefinido" : "Personalizado") }]} />
      )}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Editar usuario" : "Nuevo usuario"} footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" onClick={() => save.mutate({ ...edit, password: edit.password || null })}>Guardar</button></>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nombre completo"><input className="input" value={edit.full_name || ""} onChange={(e) => setEdit({ ...edit, full_name: e.target.value })} /></Field>
          <Field label="Correo"><input className="input" value={edit.email || ""} disabled={!!edit.id} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
          <Field label={edit.id ? "Nueva contraseña (opcional)" : "Contraseña"} hint="Mínimo 8 caracteres, una mayúscula y un número"><input type="password" className="input" value={edit.password || ""} onChange={(e) => setEdit({ ...edit, password: e.target.value })} /></Field>
          <Field label="Rol"><select className="input" value={edit.role_id || ""} onChange={(e) => setEdit({ ...edit, role_id: Number(e.target.value) })}>{roles.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
          <Field label="Sucursal asignada"><select className="input" value={edit.branch_id || ""} onChange={(e) => setEdit({ ...edit, branch_id: e.target.value ? Number(e.target.value) : null })}><option value="">Todas</option>{companyQ.data?.branches?.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activo</label>
          {edit.totp_enabled && <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 p-3 text-sm sm:col-span-2 dark:bg-slate-800/50">
            <span className="flex-1">Tiene activa la verificación en dos pasos. Si perdió su teléfono y sus códigos de recuperación, puede restablecerla.</span>
            <button className="btn-secondary btn-sm" disabled={reset2fa.isPending} onClick={() => reset2fa.mutate(edit.id)}>Restablecer 2 pasos</button></div>}
        </div>}
      </Modal>
      <Modal open={!!role} onClose={() => setRole(null)} title={role?.id ? `Rol: ${role.name}` : "Nuevo rol"} size="lg" footer={<><button className="btn-secondary" onClick={() => setRole(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveRole.mutate(role)}>Guardar</button></>}>
        {role && <>
          <div className="mb-3 grid gap-3 sm:grid-cols-3">
            <Field label="Código"><input className="input" value={role.code} disabled={!!role.id} onChange={(e) => setRole({ ...role, code: e.target.value })} /></Field>
            <Field label="Nombre"><input className="input" value={role.name} onChange={(e) => setRole({ ...role, name: e.target.value })} /></Field>
            <Field label="Descripción"><input className="input" value={role.description || ""} onChange={(e) => setRole({ ...role, description: e.target.value })} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">{modules.map((m) => (
            <div key={m} className="rounded-lg border border-slate-200 p-2 dark:border-slate-800"><p className="mb-1 text-xs font-semibold uppercase text-slate-500">{m}</p>
              {perms.data?.filter((p) => p.module === m).map((p) => (
                <label key={p.code} className="flex items-center gap-2 py-0.5 text-sm"><input type="checkbox" checked={role.permissions.includes(p.code)}
                  onChange={(e) => setRole({ ...role, permissions: e.target.checked ? [...role.permissions, p.code] : role.permissions.filter((x: string) => x !== p.code) })} />{p.name}</label>
              ))}</div>
          ))}</div>
        </>}
      </Modal>
    </div>
  );
}

export function Audit() {
  const [f, setF] = useState({ q: "", model: "", action: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["audit", f], queryFn: () => api.get<any>("/audit", { ...f, limit: 2000 }) });
  const [sel, setSel] = useState<any>(null);
  const A: Record<string, string> = { create: "Creación", update: "Modificación", delete: "Eliminación", post: "Contabilización", login: "Inicio de sesión", login_failed: "Acceso fallido", close: "Cierre", reopen: "Reapertura", backup: "Respaldo", password_change: "Cambio de contraseña" };
  return (
    <div>
      <PageHeader title="Bitácora de auditoría" subtitle="Registro inmutable de operaciones: quién, qué, cuándo y desde dónde" icon={<History size={20} />} />
      <div className="card mb-3 grid gap-2 p-3 sm:grid-cols-5">
        <input className="input" placeholder="Buscar en el resumen" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select className="input" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })}><option value="">Toda acción</option>{Object.entries(A).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <input className="input" placeholder="Modelo (Invoice, JournalEntry…)" value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} />
        <input type="date" className="input" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" className="input" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      <DataTable rows={q.data?.items || []} searchable={false} pageSize={50} dense onRowClick={setSel} toolbar={<span className="text-sm text-slate-500">{q.data?.total} eventos</span>} columns={[
        { key: "created_at", label: "Fecha y hora", render: (r) => fdatetime(r.created_at) }, { key: "user_email", label: "Usuario" },
        { key: "action", label: "Acción", render: (r) => <Badge color={r.action === "delete" || r.action === "login_failed" ? "rose" : r.action === "update" ? "amber" : "brand"}>{A[r.action] || r.action}</Badge> },
        { key: "model", label: "Objeto" }, { key: "record_id", label: "ID" }, { key: "summary", label: "Resumen", className: "max-w-md truncate" }, { key: "ip", label: "IP" }]} />
      <Modal open={!!sel} onClose={() => setSel(null)} title="Detalle del evento">
        {sel && <div className="text-sm"><p><b>{A[sel.action] || sel.action}</b> · {sel.model} #{sel.record_id} · {fdatetime(sel.created_at)} · {sel.user_email} ({sel.ip})</p><p className="mt-2">{sel.summary}</p>
          {sel.changes && <table className="mt-3 min-w-full text-xs"><thead><tr><th className="th">Campo</th><th className="th">Antes</th><th className="th">Después</th></tr></thead>
            <tbody>{Object.entries(sel.changes).map(([k, v]: any) => <tr key={k}><td className="td font-mono">{k}</td><td className="td text-rose-600">{String(v[0])}</td><td className="td text-emerald-600">{String(v[1])}</td></tr>)}</tbody></table>}</div>}
      </Modal>
    </div>
  );
}

export function ImportExport() {
  const { can } = useAuth();
  const toast = useToast();
  const [cat, setCat] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [res, setRes] = useState<any>(null);
  const imp = useAction(async (post: boolean) => { const fd = new FormData(); fd.append("file", file!); return api.upload(`/entries/import?post=${post}`, fd); }, { invalidate: ["entries"], onDone: (r) => { setRes(r); r.ok && toast.ok(`${r.created} asientos importados`); } });
  const dl = (url: string, p?: any) => api.download(url, p).catch(toast.error);
  const y = new Date().getFullYear();
  const exports = [
    ["Catálogo de cuentas", "/accounts/export", undefined], ["Clientes, proveedores y empleados", "/partners/export", undefined],
    ["Facturas de venta", "/invoices", { kind: "sale", format: "xlsx" }], ["Compras y gastos", "/invoices", { kind: "purchase", format: "xlsx" }],
    ["Balanza de comprobación (año)", "/reports/trial-balance", { date_from: `${y}-01-01`, format: "xlsx" }], ["Balance general", "/reports/balance-sheet", { format: "xlsx" }],
    ["Estado de resultados (año)", "/reports/income-statement", { date_from: `${y}-01-01`, format: "xlsx" }], ["Flujo de efectivo (año)", "/reports/cash-flow", { date_from: `${y}-01-01`, format: "xlsx" }],
    ["Libro diario (año)", "/reports/journal", { date_from: `${y}-01-01`, format: "xlsx" }], ["Antigüedad CxC", "/reports/aging", { kind: "receivable", format: "xlsx" }],
    ["Antigüedad CxP", "/reports/aging", { kind: "payable", format: "xlsx" }],
  ] as const;
  return (
    <div>
      <PageHeader title="Importar y exportar (Excel)" subtitle="Intercambio de información con hojas de cálculo" icon={<FileSpreadsheet size={20} />} />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-4">
          <h3 className="mb-3 font-semibold">Exportar</h3>
          <div className="grid gap-2 sm:grid-cols-2">{exports.map(([l, u, p]) => <button key={l} className="btn-secondary justify-start" onClick={() => dl(u, p)}><Download size={14} className="text-emerald-600" /> {l}</button>)}</div>
        </div>
        {can("data.import") && <div className="card space-y-5 p-4">
          <div><h3 className="font-semibold">Catálogo de cuentas</h3><p className="mb-2 text-sm text-slate-500">Analiza inconsistencias antes de aplicar. Formato original del cliente o el exportado por SyStra.</p><button className="btn-secondary" onClick={() => setCat(true)}><Upload size={14} /> Importar catálogo</button></div>
          <div><h3 className="font-semibold">Clientes y proveedores</h3><p className="text-sm text-slate-500">Desde las pantallas Clientes o Proveedores → Importar (mismas columnas que la exportación).</p></div>
          <div><h3 className="font-semibold">Asientos contables</h3>
            <p className="mb-2 text-sm text-slate-500">Columnas: <b>Asiento | Fecha | Diario | Descripción | Cuenta | Debe | Haber | Tercero | Centro de costo</b>. Filas con el mismo número de asiento se agrupan. Todo o nada: si un asiento no cuadra, no se importa ninguno.</p>
            <div className="flex flex-wrap gap-2"><input type="file" accept=".xlsx" className="input w-auto" onChange={(e) => { setFile(e.target.files?.[0] || null); setRes(null); }} />
              <button className="btn-secondary" disabled={!file} onClick={() => imp.mutate(false)}>Importar como borradores</button>
              {can("entries.post") && <button className="btn-primary" disabled={!file} onClick={() => imp.mutate(true)}>Importar y contabilizar</button>}</div>
            {res && !res.ok && <ul className="mt-2 list-disc pl-5 text-sm text-rose-600">{res.errors.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>}
          </div>
        </div>}
      </div>
      <ImportCatalog open={cat} onClose={() => setCat(false)} />
    </div>
  );
}

export function CompanySettings() {
  const { can, me, company, refresh } = useAuth();
  const toast = useToast();
  const [sp] = useSearchParams();
  const [tab, setTab] = useState(sp.get("tab") || "company");
  const c = useCompany();
  const [form, setForm] = useState<any>(null);
  const demo = useQuery({ queryKey: ["demo-status"], queryFn: () => api.get<any>("/demo/status") });
  const [confirm, setConfirm] = useState<"" | "purge" | "load">("");
  const [branch, setBranch] = useState<any>(null);
  const [newCo, setNewCo] = useState<any>(null);
  const save = useAction((d: any) => api.put("/company", d), { ok: "Empresa actualizada", invalidate: ["company"] });
  const purge = useAction(() => api.post("/demo/purge"), { ok: "Datos de demostración eliminados. Catálogo, impuestos y configuración se conservaron.", invalidate: ["demo-status", "dashboard", "entries", "invoices", "partners", "banks"], onDone: () => setConfirm("") });
  const load = useAction(() => api.post("/demo/load"), { ok: "Datos de demostración generados", invalidate: ["demo-status", "dashboard", "entries", "invoices", "partners", "banks"], onDone: () => setConfirm("") });
  const saveBranch = useAction((b: any) => (b.id ? api.put(`/branches/${b.id}`, b) : api.post("/branches", b)), { ok: "Sucursal guardada", invalidate: ["company"], onDone: () => setBranch(null) });
  const createCo = useAction(() => { const fd = new FormData(); Object.entries(newCo).forEach(([k, v]: any) => v && fd.append(k, v)); return api.upload("/companies", fd); },
    { ok: (r) => `Empresa "${r.company.name}" creada con ${r.catalog.created} cuentas`, onDone: async () => { setNewCo(null); await refresh(); } });
  const d = form || c.data;
  const tabs = [{ key: "company", label: "Empresa" }, { key: "branches", label: "Sucursales" }, { key: "demo", label: "Datos de demostración" }, { key: "backup", label: "Respaldos" }];
  return (
    <div>
      <PageHeader title="Ajustes de la empresa" subtitle="Empresa, sucursales, datos de demostración y respaldos" icon={<Settings size={20} />}
        actions={me?.is_superadmin && <button className="btn-secondary" onClick={() => setNewCo({ name: "" })}><Plus size={15} /> Nueva empresa</button>} />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "company" && d && <div className="card grid max-w-3xl gap-3 p-4 sm:grid-cols-2">
        {[["name", "Nombre comercial"], ["legal_name", "Razón social"], ["ruc", "RUC"], ["phone", "Teléfono"], ["email", "Correo"], ["address", "Dirección"]].map(([k, l]) => (
          <Field key={k} label={l}><input className="input" disabled={!can("settings.manage")} value={d[k] || ""} onChange={(e) => setForm({ ...d, [k]: e.target.value })} /></Field>
        ))}
        <Field label="Moneda funcional"><input className="input" disabled value={d.currency_code} /></Field>
        <Field label="Base mínima de retenciones IR (C$)"><input className="input" disabled={!can("settings.manage")} value={d.settings?.withholding_min_base ?? ""} onChange={(e) => setForm({ ...d, settings: { ...d.settings, withholding_min_base: Number(e.target.value) } })} /></Field>
        <div className="sm:col-span-2"><p className="label">Cuentas contables por defecto</p>
          <div className="grid grid-cols-2 gap-x-4 text-xs sm:grid-cols-3">{Object.entries(d.settings?.accounts || {}).map(([k, v]: any) => <p key={k} className="py-0.5"><span className="text-slate-500">{k}:</span> <span className="font-mono">{v}</span></p>)}</div></div>
        {can("settings.manage") && <div className="sm:col-span-2"><button className="btn-primary" onClick={() => save.mutate({ ...d, settings: { withholding_min_base: d.settings?.withholding_min_base } })}>Guardar</button></div>}
      </div>}
      {tab === "branches" && <div className="max-w-3xl">
        {can("settings.manage") && <button className="btn-primary mb-3" onClick={() => setBranch({ code: "", name: "" })}><Plus size={15} /> Nueva sucursal</button>}
        <DataTable rows={c.data?.branches || []} searchable={false} onRowClick={(b) => can("settings.manage") && setBranch(b)} columns={[{ key: "code", label: "Código" }, { key: "name", label: "Nombre" }, { key: "address", label: "Dirección" }, { key: "active", label: "Activa", render: (b) => (b.active ? "Sí" : "No") }]} />
      </div>}
      {tab === "demo" && <div className="card max-w-3xl p-4">
        <h3 className="flex items-center gap-2 font-semibold"><Database size={16} /> Información de demostración</h3>
        <p className="mt-1 text-sm text-slate-500">Todos los registros ficticios están marcados como DEMO. Al eliminarlos se conservan el catálogo de cuentas, diarios, impuestos, tipos de cambio, ejercicios y la configuración de la empresa.</p>
        {demo.data && <div className="my-4 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">{[["entries", "Asientos"], ["invoices", "Facturas"], ["payments", "Pagos"], ["partners", "Terceros"], ["assets", "Activos"], ["bank_accounts", "Cajas/bancos"], ["budgets", "Presupuestos"]].map(([k, l]) => <div key={k} className="rounded-lg bg-slate-50 p-2 dark:bg-slate-800"><p className="text-xs text-slate-500">{l}</p><p className="font-semibold">{demo.data[k]}</p></div>)}</div>}
        {can("demo.manage") ? <div className="flex gap-2">
          <button className="btn-danger" disabled={!demo.data?.entries} onClick={() => setConfirm("purge")}><Trash2 size={15} /> Eliminar datos de demostración</button>
          <button className="btn-secondary" disabled={!!demo.data?.entries} onClick={() => setConfirm("load")}>Generar datos de demostración</button>
        </div> : <p className="text-sm text-slate-400">Requiere permiso de administración de datos demo.</p>}
      </div>}
      {tab === "backup" && <div className="max-w-3xl space-y-4">
        <div className="card p-4">
          <h3 className="font-semibold">Respaldo de la empresa</h3>
          <p className="mb-3 mt-1 text-sm text-slate-500">Descarga un respaldo lógico completo (JSON) de todas las tablas de la empresa: catálogo, asientos, facturas, pagos, activos, presupuestos, bóvedas, créditos, documentos (con sus archivos) y bitácora. Para respaldos del servidor completo use <code>pg_dump</code> (ver documentación técnica).</p>
          {can("settings.manage") ? <button className="btn-primary" onClick={() => api.download("/backup", undefined, "respaldo.json").catch(toast.error)}><Download size={15} /> Descargar respaldo</button> : <p className="text-sm text-slate-400">Requiere permiso de configuración.</p>}
        </div>
        <RestoreBackup />
      </div>}
      <Confirm open={confirm === "purge"} danger title="Eliminar datos de demostración" text={`Se eliminarán definitivamente todos los registros DEMO de ${company?.name}. Esta acción no se puede deshacer.`} onClose={() => setConfirm("")} onConfirm={() => purge.mutate(undefined)} />
      <Confirm open={confirm === "load"} title="Generar datos de demostración" text="Se generarán dos años de operaciones ficticias (puede tardar unos segundos)." onClose={() => setConfirm("")} onConfirm={() => load.mutate(undefined)} />
      <Modal open={!!branch} onClose={() => setBranch(null)} title="Sucursal" size="sm" footer={<><button className="btn-secondary" onClick={() => setBranch(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveBranch.mutate(branch)}>Guardar</button></>}>
        {branch && <div className="space-y-3">{[["code", "Código"], ["name", "Nombre"], ["address", "Dirección"]].map(([k, l]) => <Field key={k} label={l}><input className="input" value={branch[k] || ""} onChange={(e) => setBranch({ ...branch, [k]: e.target.value })} /></Field>)}</div>}
      </Modal>
      <Modal open={!!newCo} onClose={() => setNewCo(null)} title="Nueva empresa" footer={<><button className="btn-secondary" onClick={() => setNewCo(null)}>Cancelar</button><button className="btn-primary" disabled={!newCo?.name || createCo.isPending} onClick={() => createCo.mutate(undefined)}>Crear empresa</button></>}>
        {newCo && <div className="grid gap-3 sm:grid-cols-2">
          {[["name", "Nombre comercial"], ["legal_name", "Razón social"], ["ruc", "RUC"], ["email", "Correo"]].map(([k, l]) => <Field key={k} label={l}><input className="input" value={newCo[k] || ""} onChange={(e) => setNewCo({ ...newCo, [k]: e.target.value })} /></Field>)}
          <Field label="Catálogo de cuentas (opcional)" className="sm:col-span-2" hint="Si no adjunta un archivo, se usa el catálogo base de SyStra (Grupo Casa normalizado)"><input type="file" accept=".xlsx" className="input" onChange={(e) => setNewCo({ ...newCo, catalog_file: e.target.files?.[0] })} /></Field>
          <p className="text-xs text-slate-500 sm:col-span-2">La empresa se crea con diarios, impuestos de Nicaragua, ejercicio fiscal del año en curso y tipo de cambio oficial. Sus datos quedan aislados del resto de empresas.</p>
        </div>}
      </Modal>
    </div>
  );
}

function RestoreBackup() {
  const { me, switchCompany, refresh } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [result, setResult] = useState<any>(null);
  const run = useAction(() => { const fd = new FormData(); fd.append("file", file!); if (name) fd.append("name", name); return api.upload("/backup/restore", fd); },
    { ok: (r) => `Respaldo restaurado como «${r.company_name}» (${r.total_rows} registros)`, onDone: async (r) => { setResult(r); setFile(null); await refresh(); } });
  return (
    <div className="card p-4">
      <h3 className="font-semibold">Restaurar un respaldo</h3>
      <p className="mb-3 mt-1 text-sm text-slate-500">El respaldo se restaura como una <b>empresa nueva</b>: no sobrescribe ni modifica la empresa actual. Revise la copia restaurada y, si todo está correcto, continúe trabajando en ella. Solo un superadministrador puede restaurar.</p>
      {me?.is_superadmin ? <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Archivo de respaldo (.json)"><input type="file" accept=".json,application/json" className="input" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
        <Field label="Nombre de la empresa restaurada (opcional)"><input className="input" value={name} placeholder="Nombre original + (restaurada)" onChange={(e) => setName(e.target.value)} /></Field>
        <div className="sm:col-span-2"><button className="btn-primary" disabled={!file || run.isPending} onClick={() => run.mutate(undefined)}><Upload size={15} /> {run.isPending ? "Restaurando…" : "Restaurar como empresa nueva"}</button></div>
      </div> : <p className="text-sm text-slate-400">Requiere ser superadministrador.</p>}
      {result && <div className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200">
        <p>Empresa <b>{result.company_name}</b> creada con {result.total_rows} registros{result.unresolved_references ? ` (${result.unresolved_references} referencias sin resolver)` : ""}.</p>
        <button className="btn-secondary btn-sm mt-2" onClick={() => switchCompany(result.company_id)}>Abrir la empresa restaurada</button>
      </div>}
    </div>
  );
}
