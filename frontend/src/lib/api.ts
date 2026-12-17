const BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

export const session = {
  get token() { return localStorage.getItem("systra.token"); },
  set token(v: string | null) { v ? localStorage.setItem("systra.token", v) : localStorage.removeItem("systra.token"); },
  get companyId() { return localStorage.getItem("systra.company"); },
  set companyId(v: string | null) { v ? localStorage.setItem("systra.company", v) : localStorage.removeItem("systra.company"); },
};

function headers(extra?: Record<string, string>) {
  const h: Record<string, string> = { ...(extra || {}) };
  if (session.token) h["Authorization"] = `Bearer ${session.token}`;
  if (session.companyId) h["X-Company-Id"] = session.companyId;
  return h;
}

async function handle(res: Response) {
  if (res.status === 401 && !res.url.endsWith("/auth/login")) {
    session.token = null;
    window.location.href = "/login";
  }
  const ct = res.headers.get("content-type") || "";
  const body = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new ApiError(typeof body === "object" ? body.detail || "Error" : String(body), res.status);
  return body;
}

export function qs(params: Record<string, any> = {}) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const api = {
  get: <T = any>(url: string, params?: Record<string, any>): Promise<T> =>
    fetch(BASE + url + qs(params), { headers: headers() }).then(handle),
  post: <T = any>(url: string, body?: any): Promise<T> =>
    fetch(BASE + url, { method: "POST", headers: headers({ "Content-Type": "application/json" }), body: JSON.stringify(body ?? {}) }).then(handle),
  put: <T = any>(url: string, body?: any): Promise<T> =>
    fetch(BASE + url, { method: "PUT", headers: headers({ "Content-Type": "application/json" }), body: JSON.stringify(body ?? {}) }).then(handle),
  del: <T = any>(url: string): Promise<T> => fetch(BASE + url, { method: "DELETE", headers: headers() }).then(handle),
  upload: <T = any>(url: string, form: FormData): Promise<T> =>
    fetch(BASE + url, { method: "POST", headers: headers(), body: form }).then(handle),
  async download(url: string, params?: Record<string, any>, fallbackName = "archivo.xlsx") {
    const res = await fetch(BASE + url + qs(params), { headers: headers() });
    if (!res.ok) {
      const t = await res.text();
      let msg = t;
      try { msg = JSON.parse(t).detail; } catch { /* texto */ }
      throw new ApiError(msg, res.status);
    }
    const blob = await res.blob();
    const cd = res.headers.get("content-disposition") || "";
    const m = /filename\*=UTF-8''([^;]+)/.exec(cd) || /filename="?([^";]+)"?/.exec(cd);
    const name = m ? decodeURIComponent(m[1]) : fallbackName;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
};
