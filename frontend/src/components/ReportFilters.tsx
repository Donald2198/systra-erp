import { FileSpreadsheet, Printer } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useCostCenters } from "../lib/hooks";
import { useToast } from "../lib/toast";

export type Filters = { date_from?: string; date_to?: string; as_of?: string; branch_id?: string; cost_center_id?: string; level?: string };

export default function ReportFilters({ value, onChange, mode = "range", exportUrl, showBranch = true, showCostCenter = false, showLevel = false, extra }: {
  value: Filters; onChange: (f: Filters) => void; mode?: "range" | "asof"; exportUrl?: string; showBranch?: boolean; showCostCenter?: boolean;
  showLevel?: boolean; extra?: React.ReactNode;
}) {
  const { can } = useAuth();
  const toast = useToast();
  const company = useQuery({ queryKey: ["company"], queryFn: () => api.get<any>("/company") });
  const cc = useCostCenters();
  const set = (k: keyof Filters, v: string) => onChange({ ...value, [k]: v });
  const { branchId } = useAuth();
  // La sucursal elegida en la barra superior es el filtro inicial de los reportes
  useEffect(() => { if (showBranch && branchId && value.branch_id === undefined) onChange({ ...value, branch_id: branchId }); }, [branchId]); // eslint-disable-line
  return (
    <div className="card mb-4 flex flex-wrap items-end gap-3 p-3 print:hidden">
      {mode === "range" ? (
        <>
          <label><span className="label">Desde</span><input type="date" className="input" value={value.date_from || ""} onChange={(e) => set("date_from", e.target.value)} /></label>
          <label><span className="label">Hasta</span><input type="date" className="input" value={value.date_to || ""} onChange={(e) => set("date_to", e.target.value)} /></label>
        </>
      ) : (
        <label><span className="label">Al</span><input type="date" className="input" value={value.as_of || ""} onChange={(e) => set("as_of", e.target.value)} /></label>
      )}
      {showBranch && (company.data?.branches?.length || 0) > 1 && (
        <label><span className="label">Sucursal</span>
          <select className="input" value={value.branch_id || ""} onChange={(e) => set("branch_id", e.target.value)}>
            <option value="">Todas</option>
            {company.data.branches.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </label>
      )}
      {showCostCenter && (
        <label><span className="label">Centro de costo</span>
          <select className="input" value={value.cost_center_id || ""} onChange={(e) => set("cost_center_id", e.target.value)}>
            <option value="">Todos</option>
            {cc.data?.map((c: any) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
          </select>
        </label>
      )}
      {showLevel && (
        <label><span className="label">Nivel de detalle</span>
          <select className="input" value={value.level || "4"} onChange={(e) => set("level", e.target.value)}>
            <option value="1">1 · Clase</option><option value="2">2 · Grupo</option><option value="3">3 · Subgrupo</option><option value="4">4 · Cuenta</option>
          </select>
        </label>
      )}
      {extra}
      <div className="ml-auto flex gap-2">
        <button className="btn-secondary" onClick={() => window.print()}><Printer size={15} /> Imprimir</button>
        {exportUrl && can("data.export") && (
          <button className="btn-secondary" onClick={() => api.download(exportUrl, { ...value, format: "xlsx" }).catch(toast.error)}>
            <FileSpreadsheet size={15} className="text-emerald-600" /> Excel
          </button>
        )}
      </div>
    </div>
  );
}
