"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useApi } from "@/lib/api";
import { eurM, num } from "@/lib/format";
import { ProjectsTable, type Project } from "@/components/projects-table";
import { TrackedGridProjects } from "@/components/tracked-grid-projects";
import { Card, Kpi, Page, Q } from "@/components/ui";

type P = Project & { description: string; suppliers: { company_id: number; company: string; relation: string; scope: string; contract_value_m_eur: number | null; on_time_delivery_pct: number | null; lead_time_weeks: number | null }[] };

function Projects() {
  const focus = Number(useSearchParams().get("focus")) || undefined;
  const q = useApi<P[]>("projects");
  return (
    <Page title="Projects & Portfolio" subtitle="Synthetic internal project records. Supplier links connect market events to project exposure.">
      <Q q={q} rows={6}>
        {(rows) => {
          const capex = rows.reduce((a, p) => a + p.capex_m_eur, 0);
          const atRisk = rows.filter((p) => p.risk_level === "high").length;
          const late = rows.filter((p) => p.schedule_variance_days > 30).length;
          return (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
                <Kpi label="Active projects" value={rows.length} unit="projects" />
                <Kpi label="Portfolio CAPEX" value={num(capex)} unit="EUR m approved" />
                <Kpi label="High risk" value={atRisk} unit="projects" tone={atRisk ? "crit" : null} />
                <Kpi label="Delayed > 30 days" value={late} unit="projects" tone={late ? "warn" : null} definition="Forecast completion more than 30 days after baseline" />
              </div>
              <Card bodyClass="p-0"><ProjectsTable rows={rows} focus={focus} /></Card>
              <Card title="Supplier dependencies">
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {rows.filter((p) => p.suppliers.length).map((p) => (
                    <div key={p.id} className={`rounded-md border p-2.5 ${focus === p.id ? "border-accent/60" : "border-line"}`}>
                      <div className="text-[12.5px] font-medium">{p.code} · {p.name}</div>
                      <ul className="mt-1 space-y-1 text-[12px]">{p.suppliers.map((s) => <li key={s.company_id}><Link href={`/companies/${s.company_id}`} className="text-blue hover:underline">{s.company}</Link> <span className="text-faint">({s.relation})</span><div className="text-[11.5px] text-muted">{s.scope} · {eurM(s.contract_value_m_eur)} · OTD {s.on_time_delivery_pct ?? "—"}% · {s.lead_time_weeks ?? "—"} wk</div></li>)}</ul>
                    </div>
                  ))}
                </div>
              </Card>
              <TrackedGridProjects />
            </div>
          );
        }}
      </Q>
    </Page>
  );
}

export default function ProjectsPage() {
  return <Suspense><Projects /></Suspense>;
}
