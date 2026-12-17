import { useQuery } from "@tanstack/react-query";
import { Scale, TrendingUp } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { fdate, money, today } from "../lib/format";
import ReportFilters from "../components/ReportFilters";
import { DataTable, Kpi, PageHeader, Spinner, Tabs } from "../components/ui";

const B = [["current", "Por vencer"], ["d1_30", "1-30 días"], ["d31_60", "31-60"], ["d61_90", "61-90"], ["d90_plus", "Más de 90"]];

export default function Aging({ kind }: { kind: "receivable" | "payable" }) {
  const [f, setF] = useState<any>({ as_of: today() });
  const [tab, setTab] = useState("partners");
  const q = useQuery({ queryKey: ["aging", kind, f], queryFn: () => api.get<any>("/reports/aging", { kind, ...f }) });
  const rec = kind === "receivable";
  return (
    <div>
      <PageHeader title={rec ? "Cuentas por cobrar" : "Cuentas por pagar"} subtitle="Antigüedad de saldos por tercero y por documento (C$)" icon={rec ? <TrendingUp size={20} /> : <Scale size={20} />} />
      <ReportFilters value={f} onChange={setF} mode="asof" exportUrl="/reports/aging" showBranch={false} extra={<input type="hidden" />} />
      {q.isLoading ? <Spinner /> : q.data && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
            {B.map(([k, l]) => <Kpi key={k} label={l} value={money(q.data.totals[k])} tone={k === "current" ? "emerald" : k === "d90_plus" ? "rose" : "amber"} />)}
            <Kpi label="Total" value={money(q.data.totals.total)} />
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[{ key: "partners", label: "Por tercero" }, { key: "docs", label: "Por documento" }]} />
          {tab === "partners" ? (
            <DataTable rows={q.data.rows} columns={[{ key: "partner", label: "Tercero" }, ...B.map(([k, l]) => ({ key: k, label: l, align: "right" as const, render: (r: any) => (Number(r[k]) ? money(r[k]) : "") })),
              { key: "total", label: "Total", align: "right", render: (r: any) => <b>{money(r.total)}</b> }]} />
          ) : (
            <DataTable rows={q.data.documents} pageSize={50} columns={[
              { key: "number", label: "Documento", render: (r: any) => <Link to={`/facturas/${r.invoice_id}`} className="font-mono text-xs text-brand-600 hover:underline">{r.number}</Link> },
              { key: "partner", label: "Tercero" }, { key: "date", label: "Fecha", render: (r: any) => fdate(r.date) }, { key: "due_date", label: "Vence", render: (r: any) => fdate(r.due_date) },
              { key: "days_overdue", label: "Días vencido", align: "right", render: (r: any) => <span className={r.days_overdue > 0 ? "text-rose-600 font-medium" : ""}>{r.days_overdue}</span> },
              { key: "residual", label: "Saldo moneda doc.", align: "right", render: (r: any) => money(r.residual, r.currency_code) },
              { key: "residual_nio", label: "Saldo C$", align: "right", render: (r: any) => money(r.residual_nio) }]} />
          )}
        </>
      )}
    </div>
  );
}
