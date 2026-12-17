import { KeyRound, UserRound } from "lucide-react";
import { useState } from "react";
import { Field, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useAction } from "../lib/hooks";

export default function Profile() {
  const { me, company } = useAuth();
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const pwd = useAction(() => api.post("/auth/change-password", { current_password: pw.current_password, new_password: pw.new_password }),
    { ok: "Contraseña actualizada", onDone: () => setPw({ current_password: "", new_password: "", confirm: "" }) });
  return (
    <div className="max-w-4xl">
      <PageHeader icon={<UserRound size={20} />} title="Mi perfil" subtitle="Datos de su usuario y acceso a empresas" />
      <div className="grid gap-4 md:grid-cols-2">
        <div className="card p-5">
          <div className="flex items-center gap-4">
            <span className="flex h-14 w-14 items-center justify-center rounded-full bg-gradient-to-br from-brand-600 to-accent-500 text-xl font-semibold text-white">{me?.full_name?.[0]}</span>
            <div><p className="text-lg font-semibold">{me?.full_name}</p><p className="text-sm text-slate-500">{me?.email}</p>
              {me?.is_superadmin && <span className="badge mt-1 bg-brand-50 text-brand-700 dark:bg-brand-900/40 dark:text-brand-200">Superadministrador</span>}</div>
          </div>
          <p className="mb-2 mt-5 text-xs font-semibold uppercase tracking-widest text-slate-400">Empresas y roles</p>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {me?.companies.map((c) => (
              <div key={c.id} className="flex items-center justify-between py-2 text-sm">
                <span className={c.id === company?.id ? "font-semibold" : ""}>{c.name}</span><span className="text-slate-500">{c.role}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="card space-y-3 p-5">
          <h3 className="flex items-center gap-2 font-semibold"><KeyRound size={16} /> Cambiar contraseña</h3>
          <Field label="Contraseña actual"><input type="password" className="input" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="Nueva contraseña" hint="Mínimo 8 caracteres, una mayúscula y un número"><input type="password" className="input" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <Field label="Confirmar nueva contraseña"><input type="password" className="input" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
          {pw.confirm && pw.confirm !== pw.new_password && <p className="text-xs text-rose-600">Las contraseñas no coinciden.</p>}
          <button className="btn-primary" disabled={!pw.current_password || !pw.new_password || pw.new_password !== pw.confirm || pwd.isPending} onClick={() => pwd.mutate(undefined)}>Cambiar contraseña</button>
        </div>
      </div>
    </div>
  );
}
