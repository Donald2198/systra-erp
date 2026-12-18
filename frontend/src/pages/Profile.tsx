import { useQuery } from "@tanstack/react-query";
import { KeyRound, ShieldCheck, UserRound } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { Badge, Field, PageHeader } from "../components/ui";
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
          <TwoFactorCard />
      </div>
        <TwoFactorCard />
      </div>
    </div>
  );
}

function TwoFactorCard() {
  const { refresh } = useAuth();
  const st = useQuery({ queryKey: ["2fa"], queryFn: () => api.get<{ enabled: boolean; recovery_codes_left: number }>("/auth/2fa") });
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  useEffect(() => { if (setup) QRCode.toDataURL(setup.otpauth_uri, { width: 200, margin: 1 }).then(setQr); }, [setup]);
  const done = () => { st.refetch(); refresh(); setCode(""); setPassword(""); };
  const start = useAction(() => api.post<any>("/auth/2fa/setup"), { onDone: (r: any) => { setSetup(r); setCodes(null); } });
  const enable = useAction(() => api.post<any>("/auth/2fa/enable", { code }), { ok: "Verificación en dos pasos activada", onDone: (r: any) => { setCodes(r.recovery_codes); setSetup(null); done(); } });
  const disable = useAction(() => api.post("/auth/2fa/disable", { password, code }), { ok: "Verificación en dos pasos desactivada", onDone: () => { setCodes(null); done(); } });
  const regen = useAction(() => api.post<any>("/auth/2fa/recovery-codes", { code }), { ok: "Nuevos códigos generados", onDone: (r: any) => { setCodes(r.recovery_codes); done(); } });
  const on = st.data?.enabled;
  return (
    <div className="card space-y-3 p-5 md:col-span-2">
      <h3 className="flex items-center gap-2 font-semibold"><ShieldCheck size={16} /> Verificación en dos pasos {on ? <Badge color="emerald">Activa</Badge> : <Badge>Inactiva</Badge>}</h3>
      <p className="text-sm text-slate-500">Además de la contraseña, al iniciar sesión se pide un código de 6 dígitos de una app autenticadora (Google Authenticator, Microsoft Authenticator, Authy…) instalada en su teléfono.</p>
      {codes && <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-800 dark:bg-amber-900/20">
        <p className="mb-2 font-semibold">Guarde estos códigos de recuperación en un lugar seguro</p>
        <p className="mb-2 text-xs text-slate-600 dark:text-slate-300">Cada uno sirve una sola vez para entrar si pierde el teléfono. No se volverán a mostrar.</p>
        <div className="grid grid-cols-2 gap-1 font-mono sm:grid-cols-4">{codes.map((c) => <span key={c}>{c}</span>)}</div>
        <button className="btn-ghost btn-sm mt-2" onClick={() => navigator.clipboard.writeText(codes.join("\n"))}>Copiar códigos</button>
      </div>}
      {!on && !setup && <button className="btn-primary" disabled={start.isPending} onClick={() => start.mutate(undefined)}>Activar verificación en dos pasos</button>}
      {!on && setup && <div className="grid gap-4 sm:grid-cols-[auto,1fr]">
        {qr ? <img src={qr} alt="Código QR para la app autenticadora" className="h-[200px] w-[200px] rounded-lg border bg-white p-1" /> : <div className="h-[200px] w-[200px]" />}
        <div className="space-y-2 text-sm">
          <p>1. Abra su app autenticadora y escanee el código QR.</p>
          <p className="text-xs text-slate-500">¿No puede escanear? Ingrese esta clave manualmente: <span className="break-all font-mono">{setup.secret}</span></p>
          <p>2. Escriba el código de 6 dígitos que muestra la app:</p>
          <div className="flex gap-2"><input className="input w-36 text-center font-mono tracking-widest" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
            <button className="btn-primary" disabled={code.length !== 6 || enable.isPending} onClick={() => enable.mutate(undefined)}>Confirmar y activar</button>
            <button className="btn-ghost" onClick={() => setSetup(null)}>Cancelar</button></div>
        </div>
      </div>}
      {on && <div className="grid gap-3 sm:grid-cols-3">
        <p className="text-sm text-slate-500 sm:col-span-3">Le quedan {st.data?.recovery_codes_left} códigos de recuperación.</p>
        <Field label="Código de la app"><input className="input font-mono" inputMode="numeric" maxLength={9} value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        <Field label="Contraseña (para desactivar)"><input type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <div className="flex items-end gap-2">
          <button className="btn-secondary" disabled={code.length < 6 || regen.isPending} onClick={() => regen.mutate(undefined)}>Nuevos códigos de recuperación</button>
          <button className="btn-danger" disabled={code.length < 6 || !password || disable.isPending} onClick={() => disable.mutate(undefined)}>Desactivar</button>
        </div>
      </div>}
    </div>
  );
}
