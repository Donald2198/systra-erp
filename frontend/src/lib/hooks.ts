import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { useToast } from "./toast";

export type Account = { id: number; code: string; name: string; is_group: boolean; level: number; account_type: string; account_class: string;
  nature: string; currency_code: string | null; active: boolean; parent_id: number | null; type_label: string; has_moves: boolean; notes?: string; source_type?: string };
export type Partner = { id: number; code: string; name: string; ruc?: string; is_customer: boolean; is_supplier: boolean; is_employee: boolean;
  [k: string]: any };

export const useAccounts = () => useQuery({ queryKey: ["accounts"], queryFn: () => api.get<Account[]>("/accounts"), staleTime: 60_000 });
export const usePostable = () => {
  const q = useAccounts();
  return (q.data || []).filter((a) => !a.is_group && a.active);
};
export const usePartners = (role?: string) =>
  useQuery({ queryKey: ["partners", role], queryFn: () => api.get<Partner[]>("/partners", { role }), staleTime: 30_000, retry: false });
export const useCostCenters = () => useQuery({ queryKey: ["cost-centers"], queryFn: () => api.get<any[]>("/cost-centers"), staleTime: 60_000 });
export const useJournals = () => useQuery({ queryKey: ["journals"], queryFn: () => api.get<any[]>("/journals"), staleTime: 60_000 });
export const useBanks = () => useQuery({ queryKey: ["banks"], queryFn: () => api.get<any[]>("/bank/accounts") });
export const useTaxes = () => useQuery({ queryKey: ["taxes"], queryFn: () => api.get<any[]>("/taxes"), staleTime: 60_000 });
export const useCompany = () => useQuery({ queryKey: ["company"], queryFn: () => api.get<any>("/company"), staleTime: 60_000 });

export const accLabel = (a: Account) => `${a.code} · ${a.name}${a.currency_code ? ` (${a.currency_code})` : ""}`;

/** Mutación con notificación y refresco automático de las consultas indicadas. */
export function useAction<TArgs = any>(fn: (args: TArgs) => Promise<any>, opts: { ok?: string | ((r: any) => string); invalidate?: string[]; onDone?: (r: any) => void } = {}) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      if (opts.ok) toast.ok(typeof opts.ok === "function" ? opts.ok(r) : opts.ok);
      (opts.invalidate || []).forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      qc.invalidateQueries({ queryKey: ["notifications"] });
      opts.onDone?.(r);
    },
    onError: (e) => toast.error(e),
  });
}
