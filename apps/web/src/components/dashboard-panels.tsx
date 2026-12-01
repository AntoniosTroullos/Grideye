"use client";

import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { eurM, num } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { HBar, SeriesChart, C, hourFmt } from "./charts";
import { EventRow } from "./events";
import { ProjectsTable, type Project } from "./projects-table";
import { Badge, Card, Empty, Meter, OriginBadge } from "./ui";

type Opp = { id: number; title: string; type: string; score: number; status: string; company_id: number | null; company: string | null; rationale: { drivers?: string[]; uncertainties?: string[] }; technology?: string };

const TITLES: Record<string, [string, string?]> = {
  opportunities: ["Top opportunities", "Scored 0-100: strategic fit, evidence strength, timing"],
  partner_updates: ["Partner & supplier updates", "Events involving companies we work with"],
  deals: ["Investments & M&A signals", "Deals and capital events in the window"],
  competitor_moves: ["Competitor & investor moves"],
  by_technology: ["Capital by technology", "Sum of disclosed amounts, EUR m (as reported)"],
  targets: ["Investment & partnership targets"],
  scenario: ["Scenario snapshot", "Deterministic finance-v1; not an LLM estimate"],
  suppliers: ["Supplier performance", "Synthetic contract records"],
  supplier_events: ["Supply-chain risk signals"],
  network: ["Synthetic network: load & generation", "dcpf-synthetic-v1 · 15 min · not operational Elia data"],
  affected_projects: ["Projects exposed to signals"],
  developments: ["Regulatory developments", "By legal stage: draft ≠ adopted ≠ in force"],
  deadlines: ["Upcoming deadlines"],
  by_stage: ["Legal stage distribution"],
  projects: ["Portfolio"],
  risks: ["Projects at risk"],
  alerts: ["Critical alerts awaiting decision"],
  radar: ["Technology radar", "Events, verified share and disclosed capital per technology"],
  startups: ["Start-ups to watch", "TRL with evidence; company-reported claims labelled"],
  tech_events: ["Technology signals"],
  pilots: ["Pilot candidates"],
};

function OppList({ rows }: { rows: Opp[] }) {
  if (!rows.length) return <Empty>No open opportunities.</Empty>;
  return (
    <ul className="space-y-2.5">
      {rows.map((o) => (
        <li key={o.id} className="rounded-md border border-line p-2.5">
          <div className="flex items-start justify-between gap-2">
            <div className="text-[12.5px] font-medium">{o.title}</div>
            <span className="shrink-0 text-[15px] font-semibold tabular-nums text-cyan" title="Opportunity score 0-100">{o.score}</span>
          </div>
          <div className="mt-1 flex flex-wrap gap-1"><Badge>{o.type.replace("_", " ")}</Badge><Badge>{o.status}</Badge>{o.company_id && <Link href={`/companies/${o.company_id}`}><Badge tone="blue">{o.company}</Badge></Link>}</div>
          {o.rationale?.drivers?.length ? <p className="mt-1.5 text-[11.5px] text-muted">Drivers: {o.rationale.drivers.join("; ")}</p> : null}
          {o.rationale?.uncertainties?.length ? <p className="text-[11.5px] text-warn/90">Uncertain: {o.rationale.uncertainties.join("; ")}</p> : null}
        </li>
      ))}
    </ul>
  );
}

function Events({ rows }: { rows: EventSummary[] }) {
  if (!rows.length) return <Empty>No matching events in this window.</Empty>;
  return <div className="-m-3.5">{rows.map((e) => <EventRow key={e.id} e={e} compact />)}</div>;
}

type Scenario = { name: string; id: number; results: { npv_m_eur: number; irr_pct: number; payback_years: number; baseline: { npv_m_eur: number; irr_pct: number; payback_years: number } } | null } | null;

export function Panel({ k, v, extra }: { k: string; v: unknown; extra?: Record<string, unknown> }) {
  const [title, sub] = TITLES[k] ?? [k.replace(/_/g, " ")];
  let body: React.ReactNode;
  switch (k) {
    case "opportunities": case "targets": case "pilots":
      body = <OppList rows={v as Opp[]} />; break;
    case "partner_updates": case "deals": case "competitor_moves": case "supplier_events": case "developments": case "deadlines": case "tech_events":
      body = <Events rows={(v as EventSummary[]).slice(0, 6)} />; break;
    case "by_technology":
      body = (v as unknown[]).length ? <HBar data={v as Record<string, unknown>[]} x="amount_m_eur" y="technology" unit="EUR m" color={C.blue} /> : <Empty>No disclosed amounts.</Empty>; break;
    case "scenario": {
      const s = v as Scenario;
      body = !s?.results ? <Empty>No scenario has been run yet. <Link href="/scenarios" className="text-blue">Run one</Link>.</Empty> : (
        <div>
          <Link href="/scenarios" className="text-[12.5px] font-medium hover:text-blue">{s.name}</Link>
          <table className="mt-2 w-full text-[12.5px]"><thead className="text-[11px] text-faint"><tr><th className="text-left font-medium">Metric</th><th className="text-right font-medium">Scenario</th><th className="text-right font-medium">Baseline</th></tr></thead>
            <tbody className="tabular-nums">
              <tr><td>NPV (EUR m)</td><td className="text-right">{num(s.results.npv_m_eur, 1)}</td><td className="text-right text-muted">{num(s.results.baseline.npv_m_eur, 1)}</td></tr>
              <tr><td>IRR (%)</td><td className="text-right">{num(s.results.irr_pct, 2)}</td><td className="text-right text-muted">{num(s.results.baseline.irr_pct, 2)}</td></tr>
              <tr><td>Payback (years)</td><td className="text-right">{num(s.results.payback_years, 1)}</td><td className="text-right text-muted">{num(s.results.baseline.payback_years, 1)}</td></tr>
            </tbody></table>
        </div>
      );
      break;
    }
    case "suppliers": {
      const rows = v as { company_id: number; company: string; project: string; scope: string; contract_value_m_eur: number; on_time_delivery_pct: number; lead_time_weeks: number; risk_signal: boolean }[];
      body = (
        <table className="w-full text-[12px]"><thead className="text-left text-[11px] text-faint"><tr><th className="pb-1 font-medium">Supplier</th><th className="font-medium">Project</th><th className="text-right font-medium" title="On-time delivery, %">OTD</th><th className="text-right font-medium">Lead time</th><th className="text-right font-medium">Contract</th></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i} className="border-t border-line"><td className="py-1.5"><Link href={`/companies/${r.company_id}`} className="hover:text-blue">{r.company}</Link>{r.risk_signal && <AlertTriangle className="ml-1 inline h-3 w-3 text-warn" aria-label="risk signal" />}</td>
              <td>{r.project}</td><td className="text-right tabular-nums">{num(r.on_time_delivery_pct)}%</td><td className="text-right tabular-nums">{num(r.lead_time_weeks)} wk</td><td className="text-right tabular-nums">{eurM(r.contract_value_m_eur)}</td></tr>))}
          </tbody></table>
      );
      break;
    }
    case "network": {
      const n = v as { series: Record<string, number>[]; limitations: string[] };
      body = <><SeriesChart data={n.series} xFmt={hourFmt} height={180} series={[{ key: "load_mw", label: "Load (MW)", color: C.cyan }, { key: "generation_mw", label: "Generation (MW)", color: C.accent, dashed: true }]} />
        <p className="mt-1 text-[11px] text-faint">{n.limitations?.[0]}</p></>;
      break;
    }
    case "affected_projects":
      body = (v as string[]).length ? <div className="flex flex-wrap gap-1.5">{(v as string[]).map((c) => <Link key={c} href="/projects"><Badge tone="warn">{c}</Badge></Link>)}</div> : <Empty>None.</Empty>; break;
    case "by_stage": {
      const legend = (extra?.stage_legend ?? {}) as Record<string, string>;
      body = <ul className="space-y-1.5">{(v as { stage: string; count: number }[]).map((s) => <li key={s.stage} className="flex items-center justify-between text-[12.5px]"><span>{legend[s.stage] ?? s.stage}</span><span className="tabular-nums text-muted">{s.count}</span></li>)}</ul>;
      break;
    }
    case "projects": case "risks":
      body = <div className="-m-3.5"><ProjectsTable rows={v as Project[]} /></div>; break;
    case "alerts":
      body = (v as unknown[]).length ? <ul className="space-y-1.5">{(v as { id: number; title: string; status: string; event_id: number }[]).map((a) => <li key={a.id} className="flex items-center gap-2 text-[12.5px]"><Badge tone="crit">{a.status}</Badge><Link href={`/events/${a.event_id}`} className="hover:text-blue">{a.title}</Link></li>)}</ul> : <Empty>No open critical alerts.</Empty>;
      break;
    case "radar": {
      const rows = v as { technology: string; events: number; verified: number; capital_m_eur: number }[];
      body = <table className="w-full text-[12px]"><thead className="text-left text-[11px] text-faint"><tr><th className="pb-1 font-medium">Technology</th><th className="text-right font-medium">Events</th><th className="w-[90px] font-medium">Verified share</th><th className="text-right font-medium">Capital</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.technology} className="border-t border-line"><td className="py-1.5">{r.technology}</td><td className="text-right tabular-nums">{r.events}</td><td className="px-2"><Meter value={r.verified} max={Math.max(1, r.events)} tone="ok" /></td><td className="text-right tabular-nums">{r.capital_m_eur ? eurM(r.capital_m_eur) : "—"}</td></tr>)}</tbody></table>;
      break;
    }
    case "startups": {
      const rows = v as { id: number; name: string; technologies: string[]; trl: number | null; trl_evidence: string | null; hq_country: string; data_origin: string }[];
      body = <ul className="space-y-2">{rows.map((s) => <li key={s.id}><div className="flex items-center gap-2"><Link href={`/companies/${s.id}`} className="text-[12.5px] font-medium hover:text-blue">{s.name}</Link><Badge tone="cyan" title="Technology readiness level 1-9">TRL {s.trl ?? "?"}</Badge><OriginBadge o={s.data_origin} /></div>
        <p className="text-[11.5px] text-muted">{s.technologies.join(", ")} · {s.hq_country}</p>{s.trl_evidence && <p className="text-[11px] text-faint">Evidence: {s.trl_evidence}</p>}</li>)}</ul>;
      break;
    }
    default:
      body = <pre className="overflow-x-auto text-[11px] text-muted">{JSON.stringify(v, null, 2)}</pre>;
  }
  return <Card title={title} subtitle={sub}>{body}</Card>;
}
