import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, session } from "./api";

export type Company = { id: number; name: string; is_demo: boolean; role: string; permissions: string[]; branch_id?: number | null };
export type Me = { id: number; email: string; full_name: string; is_superadmin: boolean; companies: Company[]; totp_enabled?: boolean };

type Ctx = {
  me: Me | null;
  company: Company | null;
  loading: boolean;
  can: (perm: string) => boolean;
  login: (email: string, password: string) => Promise<{ mfa_token?: string } | void>;
  loginCode: (mfa_token: string, code: string) => Promise<void>;
  logout: () => void;
  switchCompany: (id: number) => void;
  branchId: string;
  branchLocked: string;
  setBranch: (id: string) => void;
  refresh: () => Promise<void>;
};

const AuthCtx = createContext<Ctx>(null as any);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [companyId, setCompanyId] = useState<string | null>(session.companyId);

  const applyMe = (m: Me) => {
    setMe(m);
    let cid = session.companyId;
    if (!cid || !m.companies.some((c) => String(c.id) === cid)) cid = m.companies[0] ? String(m.companies[0].id) : null;
    session.companyId = cid;
    setCompanyId(cid);
  };

  const refresh = useCallback(async () => {
    if (!session.token) { setLoading(false); return; }
    try { applyMe(await api.get<Me>("/auth/me")); } catch { session.token = null; setMe(null); }
    setLoading(false);
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const login = async (email: string, password: string) => {
    const r = await api.post("/auth/login", { email, password });
    if (r.mfa_required) return { mfa_token: r.mfa_token as string }; // falta el código de verificación en dos pasos
    session.token = r.access_token;
    applyMe(r.user);
  };
  const loginCode = async (mfa_token: string, code: string) => {
    const r = await api.post("/auth/login/2fa", { mfa_token, code });
    session.token = r.access_token;
    applyMe(r.user);
  };
  const logout = () => { session.token = null; setMe(null); window.location.href = "/login"; };
  const switchCompany = (id: number) => { session.companyId = String(id); localStorage.removeItem("systra.branch"); setCompanyId(String(id)); window.location.href = "/"; };
  const [branchSel, setBranchId] = useState<string>(localStorage.getItem("systra.branch") || "");
  const company = me?.companies.find((c) => String(c.id) === companyId) || null;
  // usuario restringido a una sucursal: la sucursal queda fija (el servidor también la impone)
  const branchLocked = company?.branch_id ? String(company.branch_id) : "";
  const branchId = branchLocked || branchSel;
  useEffect(() => { if (branchLocked) localStorage.setItem("systra.branch", branchLocked); }, [branchLocked]);
  const setBranch = (id: string) => { if (branchLocked) return; id ? localStorage.setItem("systra.branch", id) : localStorage.removeItem("systra.branch"); setBranchId(id); };
  const can = (perm: string) => !!me && (me.is_superadmin || !!company?.permissions.includes(perm));

  return <AuthCtx.Provider value={{ me, company, loading, can, login, loginCode, logout, switchCompany, refresh, branchId, branchLocked, setBranch }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
