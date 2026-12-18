import { FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Loader2, Lock, Mail, ShieldCheck } from "lucide-react";
import { useAuth } from "../lib/auth";

const DEMO_USERS = [
  ["admin@systra.local", "Admin123*", "Superadministrador"], ["gerente@demo.systra.local", "Demo1234*", "Gerente general"],
  ["contador@demo.systra.local", "Demo1234*", "Contador"], ["auxiliar@demo.systra.local", "Demo1234*", "Auxiliar contable"],
  ["cajero@demo.systra.local", "Demo1234*", "Cajero"], ["auditor@demo.systra.local", "Demo1234*", "Auditor"],
];

export default function Login() {
  const { login, loginCode, me } = useAuth();
  const [mfa, setMfa] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (me) return <Navigate to="/" />;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      if (mfa) { await loginCode(mfa, code); nav("/"); return; }
      const r = await login(email, password);
      if (r && r.mfa_token) { setMfa(r.mfa_token); setCode(""); return; }
      nav("/");
    } catch (ex: any) { setErr(ex.message); if (mfa && /expir/i.test(ex.message)) setMfa(null); } finally { setBusy(false); }
  };
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-brand-950 via-brand-800 to-teal-700 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3"><img src="/logo.svg" className="h-11 w-11" /><div><p className="text-xl font-semibold">SyStra ERP</p><p className="text-xs uppercase tracking-[0.3em] text-brand-200">Solutions</p></div></div>
        <div>
          <h2 className="text-4xl font-semibold leading-tight">Contabilidad empresarial<br />en tiempo real.</h2>
          <p className="mt-4 max-w-md text-brand-100/80">Partida doble, estados financieros automáticos, facturación con retenciones, conciliación bancaria y activos fijos, adaptado a la normativa de Nicaragua.</p>
          <div className="mt-8 grid max-w-md grid-cols-3 gap-4 text-sm">
            {[["Multiempresa", "Datos aislados"], ["NIO · USD", "Diferencial cambiario"], ["Auditoría", "Trazabilidad total"]].map(([a, b]) => (
              <div key={a} className="rounded-xl bg-white/10 p-3 backdrop-blur"><p className="font-semibold">{a}</p><p className="text-xs text-brand-100/70">{b}</p></div>
            ))}
          </div>
        </div>
        <p className="text-xs text-brand-200/60">© {new Date().getFullYear()} SyStra Solutions</p>
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-teal-400/20 blur-3xl" />
      </div>
      <div className="flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2 lg:hidden"><img src="/logo.svg" className="h-9 w-9" /><span className="text-lg font-semibold">SyStra ERP</span></div>
          <h1 className="text-2xl font-semibold">Iniciar sesión</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500">Ingrese sus credenciales para continuar.</p>
          {mfa ? <>
            <div className="mb-4 rounded-xl bg-brand-50 p-3 text-sm text-brand-800 dark:bg-brand-900/30 dark:text-brand-200"><ShieldCheck size={16} className="mb-1" />
              Verificación en dos pasos: escriba el código de 6 dígitos de su app autenticadora (o uno de sus códigos de recuperación).</div>
            <label className="label">Código de verificación</label>
            <input autoFocus className="input mb-4 text-center font-mono text-lg tracking-[0.3em]" inputMode="numeric" autoComplete="one-time-code" maxLength={9}
                   value={code} onChange={(e) => setCode(e.target.value)} required />
            {err && <p className="mb-3 rounded-lg bg-rose-50 p-2 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-300">{err}</p>}
            <button className="btn-primary w-full py-2.5" disabled={busy || code.trim().length < 6}>{busy && <Loader2 size={16} className="animate-spin" />} Verificar</button>
            <button type="button" className="btn-ghost mt-2 w-full" onClick={() => { setMfa(null); setErr(""); }}>Volver</button>
          </> : <>
          <label className="label">Correo electrónico</label>
          <div className="relative mb-4"><Mail size={16} className="absolute left-3 top-2.5 text-slate-400" /><input className="input pl-9" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
          <label className="label">Contraseña</label>
          <div className="relative mb-4"><Lock size={16} className="absolute left-3 top-2.5 text-slate-400" /><input className="input pl-9" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
          {err && <p className="mb-3 rounded-lg bg-rose-50 p-2 text-sm text-rose-700 dark:bg-rose-900/30 dark:text-rose-300">{err}</p>}
          <button className="btn-primary w-full py-2.5" disabled={busy}>{busy && <Loader2 size={16} className="animate-spin" />} Entrar</button>
          </>}
          <div className="mt-8 rounded-xl border border-dashed border-slate-300 p-3 dark:border-slate-700">
            <p className="mb-2 text-xs font-semibold text-slate-500">Usuarios de demostración (clic para usar)</p>
            <div className="grid grid-cols-2 gap-1">
              {DEMO_USERS.map(([e, p, r]) => (
                <button type="button" key={e} onClick={() => { setEmail(e); setPassword(p); }} className="rounded-md px-2 py-1 text-left text-xs hover:bg-slate-100 dark:hover:bg-slate-800">{r}</button>
              ))}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
