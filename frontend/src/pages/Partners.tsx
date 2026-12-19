import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, ImagePlus, Pencil, Plus, Trash2, Truck, Upload, Users } from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { money } from "../lib/format";
import { useAction, usePartners } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { Badge, Confirm, DataTable, Field, Modal, PageHeader, Spinner } from "../components/ui";

export default function Partners({ role }: { role: "customer" | "supplier" }) {
  const { can } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [view, setView] = useState<string>(role);
  const q = usePartners(view === "all" ? undefined : view);
  const [edit, setEdit] = useState<any>(null);
  const [del, setDel] = useState<any>(null);
  const file = useRef<HTMLInputElement>(null);
  const save = useAction((p: any) => (p.id ? api.put(`/partners/${p.id}`, p) : api.post("/partners", p)), { ok: "Tercero guardado", invalidate: ["partners"], onDone: () => setEdit(null) });
  const remove = useAction((id: number) => api.del(`/partners/${id}`), { ok: "Tercero eliminado", invalidate: ["partners"], onDone: () => setDel(null) });
  const imp = useAction((f: File) => { const fd = new FormData(); fd.append("file", f); return api.upload("/partners/import", fd); },
    { invalidate: ["partners"], onDone: (r) => (r.ok ? toast.ok(`Importación: ${r.created} nuevos, ${r.updated} actualizados`) : toast.error({ message: r.errors.join("; ") })) });
  const isCust = role === "customer";
  return (
    <div>
      <PageHeader title={isCust ? "Clientes" : "Proveedores"} subtitle="Gestión de terceros: clientes, proveedores y empleados" icon={isCust ? <Users size={20} /> : <Truck size={20} />}
        actions={<>
          {can("data.export") && <button className="btn-secondary" onClick={() => api.download("/partners/export").catch(toast.error)}><FileSpreadsheet size={15} className="text-emerald-600" /> Exportar</button>}
          {can("data.import") && <><input ref={file} type="file" accept=".xlsx" className="hidden" onChange={(e) => e.target.files?.[0] && imp.mutate(e.target.files[0])} />
            <button className="btn-secondary" onClick={() => file.current?.click()}><Upload size={15} /> Importar</button></>}
          {can("partners.write") && <button className="btn-primary" onClick={() => setEdit({ is_customer: isCust, is_supplier: !isCust, person_type: "juridica", country: "NI", payment_terms_days: isCust ? 30 : 0, credit_limit: 0, active: true })}><Plus size={15} /> Nuevo</button>}
        </>} />
      {q.isLoading ? <Spinner /> : (
        <DataTable rows={q.data || []} placeholder="Buscar por nombre, RUC, código…" onRowClick={(p) => nav(`/contactos/${p.id}`)}
          toolbar={<select className="input w-auto" value={view} onChange={(e) => setView(e.target.value)}>
            <option value="customer">Clientes</option><option value="supplier">Proveedores</option><option value="employee">Empleados</option><option value="all">Todos</option></select>}
          columns={[
            { key: "code", label: "Código", render: (p) => <span className="font-mono text-xs">{p.code}</span> },
            { key: "name", label: "Nombre", render: (p) => <span className={`flex items-center gap-2 ${p.active ? "" : "text-slate-400 line-through"}`}><Avatar p={p} size={26} />{p.trade_name || p.name}{p.trade_name && p.trade_name !== p.name && <span className="text-xs text-slate-500">{p.name}</span>}</span> },
            { key: "ruc", label: "RUC / Cédula" },
            { key: "roles", label: "Rol", sortable: false, render: (p) => <span className="flex gap-1">{p.is_customer && <Badge color="brand">Cliente</Badge>}{p.is_supplier && <Badge color="amber">Proveedor</Badge>}{p.is_employee && <Badge color="sky">Empleado</Badge>}</span> },
            { key: "payment_terms_days", label: "Crédito", align: "right", render: (p) => `${p.payment_terms_days} días` },
            { key: "receivable", label: "Saldo CxC", align: "right", render: (p) => (p.receivable ? money(p.receivable) : "") },
            { key: "payable", label: "Saldo CxP", align: "right", render: (p) => (p.payable ? money(p.payable) : "") },
            { key: "a", label: "", sortable: false, render: (p) => (
              <span className="flex justify-end gap-1" onClick={(e) => e.stopPropagation()}>
                <button className="btn-ghost btn-sm" onClick={() => nav(`/contactos/${p.id}`)}>Expediente</button>
                {can("partners.write") && <button className="btn-ghost btn-sm" onClick={() => setEdit(p)}><Pencil size={13} /></button>}
                {can("partners.write") && <button className="btn-ghost btn-sm text-rose-600" onClick={() => setDel(p)}><Trash2 size={13} /></button>}
              </span>) },
          ]} />
      )}
      <PartnerModal edit={edit} setEdit={setEdit} onSave={(p) => save.mutate(p)} saving={save.isPending} />
      <Confirm open={!!del} danger title="Eliminar tercero" text={`¿Eliminar ${del?.name}? Si tiene documentos o movimientos, desactívelo en su lugar.`} onClose={() => setDel(null)} onConfirm={() => remove.mutate(del.id)} />
    </div>
  );
}

/** Reduce la imagen a 256 px como máximo y la devuelve como data URL (se guarda con el contacto). */
export function shrinkImage(file: File, max = 256): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, max / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
      resolve(c.toDataURL(file.type === "image/png" ? "image/png" : "image/jpeg", 0.85));
      URL.revokeObjectURL(img.src);
    };
    img.onerror = reject;
    img.src = URL.createObjectURL(file);
  });
}

const COLORS = ["#2547ea", "#0d9488", "#c2410c", "#7c3aed", "#be185d", "#15803d", "#b45309", "#0369a1"];
export function Avatar({ p, size = 48 }: { p: any; size?: number }) {
  const name = (p?.trade_name || p?.name || "?").trim();
  const ini = name.split(/\s+/).filter((w: string) => /[A-Za-zÁÉÍÓÚÑáéíóúñ0-9]/.test(w[0] || "")).slice(0, 2).map((w: string) => w[0]).join("").toUpperCase() || "?";
  if (p?.image) return <img src={p.image} alt="" style={{ width: size, height: size }} className="shrink-0 rounded-xl object-cover ring-1 ring-slate-200 dark:ring-slate-700" />;
  const color = COLORS[(p?.id || name.length) % COLORS.length];
  return <span style={{ width: size, height: size, background: color, fontSize: size * 0.36 }} className="flex shrink-0 items-center justify-center rounded-xl font-semibold text-white">{ini}</span>;
}

export function PartnerModal({ edit, setEdit, onSave, saving }: { edit: any; setEdit: (v: any) => void; onSave: (p: any) => void; saving?: boolean }) {
  const set = (k: string, v: any) => setEdit({ ...edit, [k]: v });
  return (
    <>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? `Editar ${edit.name}` : "Nuevo tercero"} size="lg"
           footer={<><button className="btn-secondary" onClick={() => setEdit(null)}>Cancelar</button><button className="btn-primary" disabled={saving} onClick={() => onSave(edit)}>Guardar</button></>}>
      {edit && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="flex items-center gap-3 sm:col-span-3">
            <Avatar p={edit} size={56} />
            <div className="flex flex-wrap gap-2">
              <label className="btn-secondary btn-sm cursor-pointer"><ImagePlus size={13} /> {edit.image ? "Cambiar foto o logotipo" : "Agregar foto o logotipo"}
                <input type="file" accept="image/*" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (f) set("image", await shrinkImage(f)); }} /></label>
              {edit.image && <button type="button" className="btn-ghost btn-sm text-rose-600" onClick={() => set("image", null)}>Quitar</button>}
            </div>
          </div>
          <Field label="Razón social / nombre legal" className="sm:col-span-2"><input className="input" value={edit.name || ""} onChange={(e) => set("name", e.target.value)} /></Field>
          <Field label="RUC / Cédula"><input className="input" value={edit.ruc || ""} onChange={(e) => set("ruc", e.target.value)} /></Field>
          <div className="flex flex-wrap gap-4 sm:col-span-3">
            {[["is_customer", "Cliente"], ["is_supplier", "Proveedor"], ["is_employee", "Empleado"], ["is_withholding_agent", "Agente retenedor (retiene IR 2%)"], ["vat_exempt", "Exento de IVA"], ["active", "Activo"]].map(([k, l]) => (
              <label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit[k]} onChange={(e) => set(k, e.target.checked)} />{l}</label>
            ))}
          </div>
          <Field label="Nombre comercial" className="sm:col-span-2"><input className="input" value={edit.trade_name || ""} onChange={(e) => set("trade_name", e.target.value)} /></Field>
          <Field label="Tipo de persona"><select className="input" value={edit.person_type} onChange={(e) => set("person_type", e.target.value)}><option value="juridica">Jurídica</option><option value="natural">Natural</option></select></Field>
          <Field label="Correo"><input className="input" value={edit.email || ""} onChange={(e) => set("email", e.target.value)} /></Field>
          <Field label="Teléfono"><input className="input" value={edit.phone || ""} onChange={(e) => set("phone", e.target.value)} /></Field>
          <Field label="Dirección" className="sm:col-span-2"><input className="input" value={edit.address || ""} onChange={(e) => set("address", e.target.value)} /></Field>
          <Field label="Ciudad"><input className="input" value={edit.city || ""} onChange={(e) => set("city", e.target.value)} /></Field>
          <Field label="País (ISO)"><input className="input" maxLength={2} value={edit.country || ""} onChange={(e) => set("country", e.target.value.toUpperCase())} /></Field>
          <Field label="Días de crédito"><input type="number" className="input" value={edit.payment_terms_days} onChange={(e) => set("payment_terms_days", Number(e.target.value))} /></Field>
          <Field label="Límite de crédito C$"><input type="number" className="input" value={edit.credit_limit} onChange={(e) => set("credit_limit", e.target.value)} /></Field>
          {edit.is_employee && <>
            <Field label="Cargo"><input className="input" value={edit.job_title || ""} onChange={(e) => set("job_title", e.target.value)} /></Field>
            <Field label="Salario mensual C$"><input type="number" className="input" value={edit.monthly_salary || 0} onChange={(e) => set("monthly_salary", e.target.value)} /></Field>
          </>}
          <Field label="Notas" className="sm:col-span-3"><textarea className="input" rows={2} value={edit.notes || ""} onChange={(e) => set("notes", e.target.value)} /></Field>
        </div>
      )}
    </Modal>
    </>
  );
}
