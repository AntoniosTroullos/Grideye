"use client";

import { cn } from "@/lib/cn";
import { eurM, fmtDate, num } from "@/lib/format";
import { Badge, Meter, OriginBadge } from "./ui";

export type Project = {
  id: number; code: string; name: string; status: string; risk_level: string; capex_m_eur: number; spent_m_eur: number; budget_variance_pct: number;
  schedule_variance_days: number; milestone_completion_pct: number; target_date: string | null; country: string; data_origin: string; project_type: string;
  suppliers?: { company_id: number; company: string; relation: string; scope: string; contract_value_m_eur?: number | null; on_time_delivery_pct?: number | null; lead_time_weeks?: number | null }[];
};

export const riskTone = (r: string) => (r === "high" ? "crit" : r === "medium" ? "warn" : "ok") as "crit" | "warn" | "ok";

export function ProjectsTable({ rows, focus }: { rows: Project[]; focus?: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead className="text-left text-[11px] text-faint">
          <tr className="border-b border-line">
            <th className="px-3 py-2 font-medium">Project</th><th className="px-3 py-2 font-medium">Status</th><th className="px-3 py-2 font-medium">Risk</th>
            <th className="px-3 py-2 text-right font-medium" title="Approved capital expenditure">CAPEX</th><th className="px-3 py-2 text-right font-medium">Spent</th>
            <th className="px-3 py-2 text-right font-medium" title="Forecast cost vs approved budget">Budget var.</th>
            <th className="px-3 py-2 text-right font-medium" title="Forecast completion vs baseline schedule">Schedule var.</th>
            <th className="w-[140px] px-3 py-2 font-medium">Milestones</th><th className="px-3 py-2 font-medium">Target</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id} className={cn("border-b border-line last:border-0", focus === p.id && "bg-accent/[0.06]")}>
              <td className="px-3 py-2"><div className="font-medium">{p.code}</div><div className="text-[11.5px] text-muted">{p.name}</div>
                <div className="mt-0.5 flex gap-1"><OriginBadge o={p.data_origin} />{p.suppliers?.slice(0, 2).map((s) => <Badge key={s.company_id}>{s.company}</Badge>)}</div></td>
              <td className="px-3 py-2 text-muted">{p.status}</td>
              <td className="px-3 py-2"><Badge tone={riskTone(p.risk_level)}>{p.risk_level}</Badge></td>
              <td className="px-3 py-2 text-right tabular-nums">{eurM(p.capex_m_eur)}</td>
              <td className="px-3 py-2 text-right tabular-nums text-muted">{eurM(p.spent_m_eur)}</td>
              <td className={cn("px-3 py-2 text-right tabular-nums", p.budget_variance_pct > 5 ? "text-crit" : p.budget_variance_pct > 0 ? "text-warn" : "text-ok")}>{p.budget_variance_pct > 0 ? "+" : ""}{num(p.budget_variance_pct, 1)} %</td>
              <td className={cn("px-3 py-2 text-right tabular-nums", p.schedule_variance_days > 60 ? "text-crit" : p.schedule_variance_days > 0 ? "text-warn" : "text-ok")}>{p.schedule_variance_days > 0 ? "+" : ""}{p.schedule_variance_days} d</td>
              <td className="px-3 py-2"><div className="flex items-center gap-2"><Meter value={p.milestone_completion_pct} /><span className="w-9 text-right tabular-nums text-muted">{num(p.milestone_completion_pct)}%</span></div></td>
              <td className="px-3 py-2 text-muted">{fmtDate(p.target_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
