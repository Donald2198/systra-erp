import { useQuery } from "@tanstack/react-query";
import { Archive, Download, FileSignature, FileText, Folder, FolderPlus, Inbox, Paperclip, PenLine, Trash2, Upload, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdate, fdatetime } from "../lib/format";
import { useAction } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { Badge, Confirm, DataTable, Field, Modal, PageHeader, Spinner, StateBadge } from "../components/ui";

const size = (b?: number) => (!b ? "" : b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

/** Gestor documental: carpetas, versiones, firmas internas y acceso a los adjuntos contables. */
export default function DocumentsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const [view, setView] = useState<string>(sp.get("view") || "all"); // all | unfiled | sign | attachments | archived | folder:<id>
  const [sel, setSel] = useState<number | null>(sp.get("doc") ? Number(sp.get("doc")) : null);
  const [upload, setUpload] = useState<any>(null);
  const [folder, setFolder] = useState<any>(null);
  const [signReq, setSignReq] = useState<number[] | null>(null);
  const [delDoc, setDelDoc] = useState(false);
  const folders = useQuery({ queryKey: ["doc-folders"], queryFn: () => api.get<any>("/documents/folders") });
  const params: any = view.startsWith("folder:") ? { folder_id: view.slice(7) } : view === "unfiled" ? { unfiled: true } : view === "sign" ? { mine_to_sign: true } : view === "archived" ? { state: "archived" } : {};
  const docs = useQuery({ queryKey: ["documents", view], queryFn: () => api.get<any[]>("/documents", params), enabled: view !== "attachments" });
  const atts = useQuery({ queryKey: ["all-attachments"], queryFn: () => api.get<any[]>("/documents/attachments/all"), enabled: view === "attachments" });
  const det = useQuery({ queryKey: ["document", sel], queryFn: () => api.get<any>(`/documents/${sel}`), enabled: !!sel });
  const members = useQuery({ queryKey: ["doc-members"], queryFn: () => api.get<any[]>("/documents/members"), retry: false });
  useEffect(() => { if (sel) setSp({ doc: String(sel) }, { replace: true }); else if (sp.get("doc")) setSp({}, { replace: true }); }, [sel]);
  const inv = ["documents", "document", "doc-folders"];
  const doUpload = useAction(() => {
    const fd = new FormData();
    fd.append("file", upload.file);
    if (upload.name) fd.append("name", upload.name);
    if (upload.folder_id) fd.append("folder_id", String(upload.folder_id));
    if (upload.description) fd.append("description", upload.description);
    if (upload.tags) fd.append("tags", upload.tags);
    return upload.doc_id ? api.upload(`/documents/${upload.doc_id}/versions`, (() => { const f = new FormData(); f.append("file", upload.file); if (upload.note) f.append("note", upload.note); return f; })()) : api.upload("/documents", fd);
  }, { ok: "Documento cargado", invalidate: inv, onDone: (r) => { setUpload(null); setSel(r.id); } });
  const saveFolder = useAction((f: any) => (f.id ? api.put(`/documents/folders/${f.id}`, f) : api.post("/documents/folders", f)), { ok: "Carpeta guardada", invalidate: ["doc-folders"], onDone: () => setFolder(null) });
  const delFolder = useAction((id: number) => api.del(`/documents/folders/${id}`), { ok: "Carpeta eliminada", invalidate: ["doc-folders"], onDone: () => { setFolder(null); setView("all"); } });
  const request = useAction((ids: number[]) => api.post(`/documents/${sel}/request-signatures`, { user_ids: ids }), { ok: "Firmas solicitadas", invalidate: inv, onDone: () => setSignReq(null) });
  const sign = useAction((approve: boolean) => api.post(`/documents/${sel}/sign`, { approve }), { ok: (r) => (r.state === "rejected" ? "Documento rechazado" : "Documento firmado"), invalidate: inv });
  const archive = useAction(() => api.post(`/documents/${sel}/archive`), { ok: "Estado actualizado", invalidate: inv });
  const remove = useAction(() => api.del(`/documents/${sel}`), { ok: "Documento eliminado", invalidate: inv, onDone: () => { setDelDoc(false); setSel(null); } });
  const saveMeta = useAction((m: any) => api.put(`/documents/${sel}`, m), { ok: "Documento actualizado", invalidate: inv });
  const d = det.data;
  const fl = folders.data?.folders || [];
  const curFolder = view.startsWith("folder:") ? fl.find((f: any) => String(f.id) === view.slice(7)) : null;
  const nav = (key: string, label: string, icon: any, count?: number) => (
    <button key={key} onClick={() => setView(key)} className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm ${view === key ? "bg-brand-50 font-medium text-brand-700 dark:bg-brand-900/40 dark:text-brand-200" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
      {icon}<span className="flex-1 truncate">{label}</span>{count !== undefined && <span className="text-xs text-slate-400">{count}</span>}</button>);
  return (
    <div>
      <PageHeader title="Documentos" subtitle="Carpetas, versiones y firmas internas con huella SHA-256" icon={<FileText size={20} />}
        actions={can("documents.write") && <>
          <button className="btn-secondary" onClick={() => setFolder({ name: "", parent_id: curFolder?.id || null })}><FolderPlus size={15} /> Carpeta</button>
          <button className="btn-primary" onClick={() => setUpload({ folder_id: curFolder?.id || null })}><Upload size={15} /> Subir documento</button></>} />
      <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
        <div className="card h-fit space-y-0.5 p-2">
          {nav("all", "Todos", <FileText size={15} />)}
          {nav("sign", "Pendientes de mi firma", <FileSignature size={15} />)}
          {nav("unfiled", "Sin carpeta", <Inbox size={15} />, folders.data?.unfiled)}
          {nav("archived", "Archivados", <Archive size={15} />)}
          {nav("attachments", "Adjuntos contables", <Paperclip size={15} />, folders.data?.attachments)}
          <p className="label mt-3 px-2.5">Carpetas</p>
          {fl.filter((f: any) => !f.parent_id).flatMap((f: any) => [nav(`folder:${f.id}`, f.name, <Folder size={15} />, f.count),
            ...fl.filter((c: any) => c.parent_id === f.id).map((c: any) => <div key={c.id} className="pl-4">{nav(`folder:${c.id}`, c.name, <Folder size={14} />, c.count)}</div>)])}
          {!fl.length && <p className="px-2.5 text-xs text-slate-400">Sin carpetas</p>}
        </div>
        <div>
          {curFolder && <div className="mb-2 flex items-center gap-2 text-sm text-slate-500"><Folder size={15} /> {curFolder.name}{curFolder.description && ` — ${curFolder.description}`}
            {can("documents.write") && <button className="btn-ghost btn-sm ml-auto" onClick={() => setFolder({ ...curFolder })}>Editar carpeta</button>}</div>}
          {view === "attachments" ? (atts.isLoading ? <Spinner /> : <DataTable rows={atts.data || []} columns={[
            { key: "filename", label: "Archivo" }, { key: "res_model", label: "Registro", render: (a) => ({ Invoice: "Factura", JournalEntry: "Asiento", Payment: "Pago", Partner: "Tercero", FixedAsset: "Activo", BankStatement: "Estado de cuenta", Budget: "Presupuesto" } as any)[a.res_model] || a.res_model },
            { key: "description", label: "Descripción" }, { key: "size", label: "Tamaño", render: (a) => size(a.size) }, { key: "created_at", label: "Fecha", render: (a) => fdatetime(a.created_at) },
            { key: "id", label: "", render: (a) => <button className="btn-ghost btn-sm" onClick={() => api.download(`/attachments/${a.id}/download`, undefined, a.filename).catch(toast.error)}><Download size={14} /></button> }]} />)
            : docs.isLoading ? <Spinner /> : <DataTable rows={docs.data || []} onRowClick={(r) => setSel(r.id)} empty="No hay documentos en esta vista" columns={[
              { key: "name", label: "Documento", render: (r) => <span className="flex items-center gap-2"><FileText size={15} className="text-slate-400" /><span><span className="font-medium">{r.name}</span><span className="block text-xs text-slate-500">{r.filename} · v{r.current_version} · {size(r.size)}</span></span></span> },
              { key: "tags", label: "Etiquetas", render: (r) => <span className="flex flex-wrap gap-1">{(r.tags || []).map((t: string) => <Badge key={t} color="sky">{t}</Badge>)}</span>, value: (r) => (r.tags || []).join(" ") },
              { key: "owner_name", label: "Responsable" },
              { key: "signatures_done", label: "Firmas", render: (r) => (r.signatures_done + r.signatures_pending ? `${r.signatures_done}/${r.signatures_done + r.signatures_pending}` : "—") },
              { key: "state", label: "Estado", render: (r) => <span className="flex items-center gap-1"><StateBadge state={r.state} />{r.awaiting_me && <Badge color="amber">Su firma</Badge>}</span> },
              { key: "updated_at", label: "Modificado", render: (r) => fdate(r.updated_at) }]} />}
        </div>
      </div>
      <Modal open={!!sel} onClose={() => setSel(null)} title={d?.name || "Documento"} size="lg"
        footer={d && <>
          {can("documents.write") && <button className="btn-ghost mr-auto text-rose-600" onClick={() => setDelDoc(true)}><Trash2 size={14} /> Eliminar</button>}
          <button className="btn-secondary" onClick={() => api.download(`/documents/${d.id}/download`, undefined, d.filename).catch(toast.error)}><Download size={15} /> Descargar</button>
          {d.awaiting_me && <><button className="btn-secondary text-rose-600" onClick={() => sign.mutate(false)}><XCircle size={15} /> Rechazar</button><button className="btn-primary" onClick={() => sign.mutate(true)}><PenLine size={15} /> Firmar v{d.current_version}</button></>}
          {can("documents.write") && !["signed", "archived"].includes(d.state) && <>
            <button className="btn-secondary" onClick={() => setUpload({ doc_id: d.id })}><Upload size={15} /> Nueva versión</button>
            <button className="btn-secondary" onClick={() => setSignReq([])}><FileSignature size={15} /> Solicitar firmas</button></>}
          {can("documents.write") && <button className="btn-secondary" onClick={() => archive.mutate(undefined)}><Archive size={15} /> {d.state === "archived" ? "Desarchivar" : "Archivar"}</button>}
        </>}>
        {!d ? <Spinner /> : <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Nombre"><input className="input" disabled={!can("documents.write")} defaultValue={d.name} onBlur={(e) => e.target.value !== d.name && saveMeta.mutate({ name: e.target.value, folder_id: d.folder_id, description: d.description, tags: d.tags })} /></Field>
            <Field label="Carpeta"><select className="input" disabled={!can("documents.write")} value={d.folder_id || ""} onChange={(e) => saveMeta.mutate({ name: d.name, folder_id: e.target.value ? Number(e.target.value) : null, description: d.description, tags: d.tags })}><option value="">Sin carpeta</option>{fl.map((f: any) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></Field>
            <Field label="Etiquetas (separadas por coma)"><input className="input" disabled={!can("documents.write")} defaultValue={(d.tags || []).join(", ")} onBlur={(e) => saveMeta.mutate({ name: d.name, folder_id: d.folder_id, description: d.description, tags: e.target.value.split(",") })} /></Field>
            <Field label="Estado"><div className="pt-1.5"><StateBadge state={d.state} /> <span className="ml-2 text-xs text-slate-500">Responsable: {d.owner_name || "—"}</span></div></Field>
            <Field label="Descripción" className="sm:col-span-2"><textarea className="input" rows={2} disabled={!can("documents.write")} defaultValue={d.description || ""} onBlur={(e) => e.target.value !== (d.description || "") && saveMeta.mutate({ name: d.name, folder_id: d.folder_id, description: e.target.value, tags: d.tags })} /></Field>
          </div>
          <div><p className="label">Versiones</p>
            <table className="w-full text-sm"><tbody>{d.versions.map((v: any) => (
              <tr key={v.id} className="border-b border-slate-100 dark:border-slate-800"><td className="py-1.5 pr-2 font-medium">v{v.version}</td><td className="pr-2">{v.filename}<span className="block text-xs text-slate-500">{v.note}</span></td>
                <td className="pr-2 text-xs text-slate-500">{v.uploaded_by_name}<br />{fdatetime(v.created_at)}</td><td className="pr-2 font-mono text-[10px] text-slate-400" title={v.sha256}>{v.sha256.slice(0, 12)}…</td>
                <td className="text-right"><button className="btn-ghost btn-sm" onClick={() => api.download(`/documents/${d.id}/download`, { version: v.version }, v.filename).catch(toast.error)}><Download size={14} /></button></td></tr>))}</tbody></table></div>
          <div><p className="label">Firmas</p>
            {!d.signatures.length ? <p className="text-sm text-slate-500">Sin firmas solicitadas.</p> : <table className="w-full text-sm"><tbody>{d.signatures.map((s: any) => (
              <tr key={s.id} className="border-b border-slate-100 dark:border-slate-800"><td className="py-1.5 pr-2">{s.user_name}</td><td className="pr-2"><StateBadge state={s.state} /></td>
                <td className="pr-2 text-xs text-slate-500">{s.signed_at ? `${fdatetime(s.signed_at)} · v${s.version}` : `solicitada por ${s.requested_by_name || "—"}`}{s.comment && ` · «${s.comment}»`}</td>
                <td className="font-mono text-[10px] text-slate-400" title={s.sha256 || ""}>{s.sha256 ? `${s.sha256.slice(0, 12)}…` : ""}</td></tr>))}</tbody></table>}
            <p className="mt-2 text-xs text-slate-500">Firma electrónica interna: registra quién aprobó la versión exacta del archivo (huella SHA-256), cuándo y desde qué dirección. No sustituye una firma electrónica certificada.</p>
          </div>
        </div>}
      </Modal>
      <Modal open={!!upload} onClose={() => setUpload(null)} title={upload?.doc_id ? "Nueva versión" : "Subir documento"} size="sm"
        footer={<><button className="btn-secondary" onClick={() => setUpload(null)}>Cancelar</button><button className="btn-primary" disabled={!upload?.file || doUpload.isPending} onClick={() => doUpload.mutate(undefined)}>Subir</button></>}>
        {upload && <div className="space-y-3">
          <Field label="Archivo" hint="PDF, Office, imágenes, CSV, XML, TXT o ZIP — máximo 15 MB"><input type="file" className="input" onChange={(e) => setUpload({ ...upload, file: e.target.files?.[0] })} /></Field>
          {upload.doc_id ? <Field label="Nota de la versión"><input className="input" value={upload.note || ""} onChange={(e) => setUpload({ ...upload, note: e.target.value })} /></Field> : <>
            <Field label="Nombre (opcional)"><input className="input" value={upload.name || ""} onChange={(e) => setUpload({ ...upload, name: e.target.value })} /></Field>
            <Field label="Carpeta"><select className="input" value={upload.folder_id || ""} onChange={(e) => setUpload({ ...upload, folder_id: e.target.value ? Number(e.target.value) : null })}><option value="">Sin carpeta</option>{fl.map((f: any) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></Field>
            <Field label="Etiquetas (separadas por coma)"><input className="input" value={upload.tags || ""} onChange={(e) => setUpload({ ...upload, tags: e.target.value })} /></Field>
            <Field label="Descripción"><input className="input" value={upload.description || ""} onChange={(e) => setUpload({ ...upload, description: e.target.value })} /></Field></>}
        </div>}
      </Modal>
      <Modal open={!!folder} onClose={() => setFolder(null)} title={folder?.id ? "Editar carpeta" : "Nueva carpeta"} size="sm"
        footer={<>{folder?.id && <button className="btn-danger mr-auto" onClick={() => delFolder.mutate(folder.id)}><Trash2 size={14} /> Eliminar</button>}
          <button className="btn-secondary" onClick={() => setFolder(null)}>Cancelar</button><button className="btn-primary" onClick={() => saveFolder.mutate(folder)}>Guardar</button></>}>
        {folder && <div className="space-y-3">
          <Field label="Nombre"><input className="input" value={folder.name} onChange={(e) => setFolder({ ...folder, name: e.target.value })} /></Field>
          <Field label="Dentro de"><select className="input" value={folder.parent_id || ""} onChange={(e) => setFolder({ ...folder, parent_id: e.target.value ? Number(e.target.value) : null })}><option value="">(raíz)</option>{fl.filter((f: any) => f.id !== folder.id).map((f: any) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></Field>
          <Field label="Descripción"><input className="input" value={folder.description || ""} onChange={(e) => setFolder({ ...folder, description: e.target.value })} /></Field>
        </div>}
      </Modal>
      <Modal open={!!signReq} onClose={() => setSignReq(null)} title="Solicitar firmas" size="sm"
        footer={<><button className="btn-secondary" onClick={() => setSignReq(null)}>Cancelar</button><button className="btn-primary" disabled={!signReq?.length} onClick={() => request.mutate(signReq!)}>Solicitar</button></>}>
        {signReq && <div className="max-h-80 space-y-1 overflow-y-auto">
          {(members.data || []).map((u: any) => <label key={u.id} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
            <input type="checkbox" checked={signReq.includes(u.id)} onChange={(e) => setSignReq(e.target.checked ? [...signReq, u.id] : signReq.filter((x) => x !== u.id))} />{u.full_name}<span className="text-xs text-slate-400">{u.role || u.email}</span></label>)}
          {members.isError && <p className="text-sm text-rose-600">No se pudo cargar la lista de usuarios de la empresa.</p>}
          <p className="pt-2 text-xs text-slate-500">Cada firmante recibe una notificación y verá el documento en «Pendientes de mi firma».</p>
        </div>}
      </Modal>
      <Confirm open={delDoc} danger title="Eliminar documento" text="Se eliminará el documento con todas sus versiones. Los documentos con firmas no se pueden eliminar (archívelos)." onClose={() => setDelDoc(false)} onConfirm={() => remove.mutate(undefined)} />
    </div>
  );
}
