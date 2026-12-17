import { useQuery } from "@tanstack/react-query";
import { Paperclip, Download, Trash2, Upload } from "lucide-react";
import { useRef } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fdatetime } from "../lib/format";
import { useAction } from "../lib/hooks";

export default function Attachments({ model, id }: { model: string; id: number }) {
  const { can } = useAuth();
  const input = useRef<HTMLInputElement>(null);
  const key = ["attachments", model, id];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<any[]>("/attachments", { res_model: model, res_id: id }) });
  const up = useAction((f: File) => {
    const fd = new FormData();
    fd.append("res_model", model); fd.append("res_id", String(id)); fd.append("file", f);
    return api.upload("/attachments", fd);
  }, { ok: "Documento adjuntado", onDone: () => q.refetch() });
  const del = useAction((aid: number) => api.del(`/attachments/${aid}`), { ok: "Adjunto eliminado", onDone: () => q.refetch() });
  return (
    <div className="card p-4">
      <div className="mb-2 flex items-center justify-between">
        <h4 className="flex items-center gap-1.5 text-sm font-semibold"><Paperclip size={15} /> Documentos adjuntos</h4>
        {can("attachments.write") && (
          <>
            <input ref={input} type="file" className="hidden" onChange={(e) => e.target.files?.[0] && up.mutate(e.target.files[0])} />
            <button className="btn-secondary btn-sm" onClick={() => input.current?.click()} disabled={up.isPending}><Upload size={13} /> Adjuntar</button>
          </>
        )}
      </div>
      {!q.data?.length && <p className="text-xs text-slate-400">Sin documentos. Formatos: PDF, imágenes, Excel, Word, XML (máx. 15 MB).</p>}
      <ul className="divide-y divide-slate-100 dark:divide-slate-800">
        {q.data?.map((a) => (
          <li key={a.id} className="flex items-center justify-between gap-2 py-1.5 text-sm">
            <span className="truncate">{a.filename} <span className="text-xs text-slate-400">· {(a.size / 1024).toFixed(0)} KB · {fdatetime(a.created_at)}</span></span>
            <span className="flex gap-1">
              <button className="btn-ghost btn-sm" onClick={() => api.download(`/attachments/${a.id}/download`, undefined, a.filename)}><Download size={13} /></button>
              {can("attachments.write") && <button className="btn-ghost btn-sm text-rose-600" onClick={() => del.mutate(a.id)}><Trash2 size={13} /></button>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
