import { useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, FolderTree, Pencil, Plus, Trash2, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Account, useAccounts, useAction } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { Badge, Confirm, DataTable, Field, Modal, PageHeader, Spinner } from "../components/ui";

const CLASSES: Record<string, string> = { asset: "Activo", liability: "Pasivo", equity: "Capital", income: "Ingresos", expense: "Costos y gastos" };

export function ImportCatalog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const toast = useToast();
  const run = useAction(async (apply: boolean) => {
    const fd = new FormData();
    fd.append("file", file!);
    return api.upload(`/accounts/import?preview=${!apply}`, fd);
  }, { invalidate: ["accounts"], onDone: (r) => { setPreview(r); if (r.result) { toast.ok(`Catálogo importado: ${r.result.created} nuevas, ${r.result.updated} actualizadas`); onClose(); } } });
  const sev: Record<string, any> = { error: "rose", corregido: "amber", advertencia: "sky", info: "slate" };
  return (
    <Modal open={open} onClose={onClose} title="Importar catálogo de cuentas desde Excel" size="lg"
           footer={<>
             <button className="btn-secondary" onClick={onClose}>Cerrar</button>
             <button className="btn-secondary" disabled={!file || run.isPending} onClick={() => run.mutate(false)}>Analizar</button>
             <button className="btn-primary" disabled={!preview || run.isPending} onClick={() => run.mutate(true)}>Aplicar importación</button>
           </>}>
      <p className="mb-3 text-sm text-slate-600 dark:text-slate-300">Columnas: <b>Código, Nombre de la cuenta, Grupo, Moneda de la cuenta, Tipo</b> (formato del catálogo original) o el archivo exportado por SyStra. Las cuentas se crean o actualizan por código; nunca se eliminan cuentas existentes. Primero analice el archivo para revisar las inconsistencias detectadas.</p>
      <input type="file" accept=".xlsx" className="input" onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }} />
      {preview && (
        <div className="mt-4">
          <div className="mb-2 flex flex-wrap gap-2 text-sm">
            <Badge color="brand">{preview.analysis.total} cuentas</Badge>
            <Badge color="emerald">{preview.analysis.detalle} de detalle</Badge>
            <Badge color="amber">{preview.analysis.inconsistencias} observaciones</Badge>
          </div>
          <div className="max-h-80 overflow-y-auto rounded-lg border border-slate-200 dark:border-slate-800">
            <table className="min-w-full text-sm">
              <thead><tr><th className="th">Fila</th><th className="th">Código</th><th className="th">Tipo</th><th className="th">Detalle</th></tr></thead>
              <tbody>{preview.issues.map((i: any, n: number) => (
                <tr key={n}><td className="td">{i.row ?? "—"}</td><td className="td font-mono">{i.code}</td><td className="td"><Badge color={sev[i.severity]}>{i.severity}</Badge></td><td className="td">{i.message}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      )}
    </Modal>
  );
}

export default function Accounts() {
  const { can } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const q = useAccounts();
  const types = useQuery({ queryKey: ["account-types"], queryFn: () => api.get<any[]>("/account-types") });
  const [cls, setCls] = useState("");
  const [level, setLevel] = useState("");
  const [edit, setEdit] = useState<Partial<Account> | null>(null);
  const [del, setDel] = useState<Account | null>(null);
  const [imp, setImp] = useState(false);
  const save = useAction((a: any) => (a.id ? api.put(`/accounts/${a.id}`, a) : api.post("/accounts", a)), { ok: "Cuenta guardada", invalidate: ["accounts"], onDone: () => setEdit(null) });
  const remove = useAction((id: number) => api.del(`/accounts/${id}`), { ok: "Cuenta eliminada", invalidate: ["accounts"], onDone: () => setDel(null) });
  const rows = useMemo(() => (q.data || []).filter((a) => (!cls || a.account_class === cls) && (!level || String(a.level) === level)), [q.data, cls, level]);
  if (q.isLoading) return <Spinner />;
  const counts = { total: q.data?.length, detail: q.data?.filter((a) => !a.is_group).length };
  return (
    <div>
      <PageHeader title="Catálogo de cuentas" subtitle={`${counts.total} cuentas · ${counts.detail} de detalle (reciben movimientos) · jerarquía Clase › Grupo › Subgrupo › Cuenta`} icon={<FolderTree size={20} />}
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/accounts/export").catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>}
          {can("data.import") && can("accounts.write") && <button className="btn-secondary" onClick={() => setImp(true)}><Upload size={15} /> Importar</button>}
          {can("accounts.write") && <button className="btn-primary" onClick={() => setEdit({ account_type: "expense", active: true })}><Plus size={15} /> Nueva cuenta</button>}
        </>} />
      <DataTable rows={rows} pageSize={60} placeholder="Buscar por código o nombre…" dense
        toolbar={<>
          <select className="input w-auto" value={cls} onChange={(e) => setCls(e.target.value)}><option value="">Todas las clases</option>{Object.entries(CLASSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <select className="input w-auto" value={level} onChange={(e) => setLevel(e.target.value)}><option value="">Todos los niveles</option><option value="1">Clase</option><option value="2">Grupo</option><option value="3">Subgrupo</option><option value="4">Cuenta de detalle</option></select>
        </>}
        rowClass={(a) => (a.is_group ? "bg-slate-50/60 dark:bg-slate-800/30 font-medium" : "")}
        columns={[
          { key: "code", label: "Código", render: (a) => <span className="font-mono" style={{ paddingLeft: (a.level - 1) * 14 }}>{a.code}</span>, value: (a) => a.code.padEnd(8, "0") + a.code.length },
          { key: "name", label: "Nombre", render: (a) => <span className={a.active ? "" : "line-through text-slate-400"}>{a.name}</span> },
          { key: "type_label", label: "Tipo" },
          { key: "account_class", label: "Clase", render: (a) => CLASSES[a.account_class] },
          { key: "nature", label: "Naturaleza", render: (a) => (a.nature === "debit" ? "Deudora" : "Acreedora") },
          { key: "currency_code", label: "Moneda", render: (a) => a.currency_code && <Badge color="sky">{a.currency_code}</Badge> },
          { key: "is_group", label: "Clase de cuenta", render: (a) => (a.is_group ? <Badge>Agrupación</Badge> : <Badge color="emerald">Detalle</Badge>) },
          { key: "actions", label: "", sortable: false, render: (a) => (
            <span className="flex justify-end gap-1" onClick={(e) => e.stopPropagation()}>
              {!a.is_group && can("reports.read") && <button className="btn-ghost btn-sm" onClick={() => nav(`/reportes/mayor?account=${a.id}`)}>Mayor</button>}
              {can("accounts.write") && <button className="btn-ghost btn-sm" onClick={() => setEdit(a)}><Pencil size={13} /></button>}
              {can("accounts.write") && !a.has_moves && <button className="btn-ghost btn-sm text-rose-600" onClick={() => setDel(a)}><Trash2 size={13} /></button>}
            </span>) },
        ]} />
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? `Editar cuenta ${edit.code}` : "Nueva cuenta contable"}
             footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(edit)}>Guardar</button></>}>
        {edit && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Código" hint="8 dígitos para cuentas de detalle (ej. 61201000); 1-3 dígitos para agrupaciones. La cuenta padre debe existir.">
              <input className="input font-mono" value={edit.code || ""} disabled={edit.has_moves} onChange={(e) => setEdit({ ...edit, code: e.target.value })} />
            </Field>
            <Field label="Nombre"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Tipo de cuenta">
              <select className="input" value={edit.account_type} onChange={(e) => setEdit({ ...edit, account_type: e.target.value })}>
                {types.data?.map((t) => <option key={t.code} value={t.code}>{t.name} ({CLASSES[t.class]}, {t.nature === "debit" ? "deudora" : "acreedora"})</option>)}
              </select>
            </Field>
            <Field label="Moneda restringida" hint="Si se indica, la cuenta solo acepta movimientos en esa moneda">
              <select className="input" value={edit.currency_code || ""} onChange={(e) => setEdit({ ...edit, currency_code: e.target.value || null })}>
                <option value="">Cualquiera (NIO)</option><option value="USD">USD</option>
              </select>
            </Field>
            <Field label="Notas" className="sm:col-span-2"><textarea className="input" rows={2} value={edit.notes || ""} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.active ?? true} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Activa</label>
          </div>
        )}
      </Modal>
      <Confirm open={!!del} danger title="Eliminar cuenta" text={`¿Eliminar la cuenta ${del?.code} ${del?.name}? Solo es posible si no tiene movimientos ni subcuentas.`}
               onClose={() => setDel(null)} onConfirm={() => remove.mutate(del!.id)} />
      <ImportCatalog open={imp} onClose={() => setImp(false)} />
    </div>
  );
}
