"use client";

import Link from "next/link";
import { Database, Radio } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago, ROLE_LABELS } from "@/lib/format";
import type { EventSummary, Kpi as KpiT } from "@/lib/types";
import { useShell } from "@/components/shell-context";
import { Card, ErrorState, Kpi, Loading, OriginBadge, Badge } from "@/components/ui";
import { Panel } from "@/components/dashboard-panels";
import { MarketPanel } from "@/components/market-panel";
import { EventRow } from "@/components/events";
import { HBar, TimelineChart, C } from "@/components/charts";
import { DailyBrief } from "@/components/brief";
import { DepartmentAI, FullMarketIntel, type DeptAI } from "@/components/department-ai";

type Dash = {
  role: string; kpis: KpiT[]; panels: Record<string, unknown>; feed: EventSummary[]; as_of: string; window_days: number;
  freshness: { id: number; name: string; adapter: string; last_success_at: string | null; last_error: string | null; items: number; data_origin: string; is_active: boolean }[];
  by_type: { type: string; count: number }[]; timeline: { date: string; events: number }[]; ai?: DeptAI;
};

export default function Home() {
  const { me, filters } = useShell();
  const q = useApi<Dash>(`dashboards/${me.active_role}?days=${filters.days}`);
  const d = q.data;
  const panelEntries = d ? Object.entries(d.panels).filter(([k]) => k !== "stage_legend") : [];
  return (
    <div className="mx-auto w-full max-w-[1600px] px-5 py-5">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-semibold tracking-tight">{ROLE_LABELS[me.active_role]}</h1>
          <p className="text-[12.5px] text-muted">Good {greeting()}, {me.name.split(" ")[0]}. Showing the last {filters.days} days{d ? ` · as of ${new Date(d.as_of).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : ""}. Switch department with the role selector.</p>
        </div>
        <FullMarketIntel />
      </div>
      {q.isLoading && <Loading rows={6} />}
      {q.error && <ErrorState error={q.error} retry={q.refetch} />}
      {d && (
        <>
          {d.ai && <div className="mb-4"><DepartmentAI ai={d.ai} /></div>}
          <div className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-2.5">
            {d.kpis.map((k) => <Kpi key={k.key} label={k.label} value={typeof k.value === "number" ? k.value.toLocaleString("en-GB", { maximumFractionDigits: 2 }) : k.value} unit={k.unit} definition={k.definition} href={k.link} tone={k.tone} />)}
          </div>
          <div className="mt-4"><MarketPanel /></div>
          <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              <Card title="Relevant intelligence for your team" subtitle="Ranked by priority and relevance to your department" actions={<Link href="/market" className="text-[11.5px] text-blue hover:underline">Open feed</Link>} bodyClass="p-0">
                {d.feed.length ? d.feed.slice(0, 8).map((e) => <EventRow key={e.id} e={e} />) : <div className="p-6 text-center text-[12px] text-faint">No events in this window. Run ingestion in Settings or widen the time window.</div>}
              </Card>
              <div className="grid gap-4 lg:grid-cols-2">
                {panelEntries.map(([k, v]) => <Panel key={k} k={k} v={v} extra={d.panels} />)}
              </div>
            </div>
            <div className="space-y-4">
              <DailyBrief />
              <Card title="Event volume" subtitle="Unique events per day (after deduplication)"><TimelineChart data={d.timeline} /></Card>
              <Card title="By event type"><HBar data={d.by_type as unknown as Record<string, unknown>[]} x="count" y="type" color={C.accent} /></Card>
              <Card title="Source freshness" subtitle="Last successful retrieval per source">
                <ul className="space-y-1.5">
                  {d.freshness.map((s) => (
                    <li key={s.id} className="flex items-center gap-2 text-[12px]">
                      {s.adapter === "rss" ? <Radio className="h-3.5 w-3.5 text-faint" /> : <Database className="h-3.5 w-3.5 text-faint" />}
                      <span className="min-w-0 flex-1 truncate">{s.name}</span>
                      <OriginBadge o={s.data_origin} />
                      {s.last_error ? <Badge tone="crit" title={s.last_error}>error</Badge> : <span className="tabular-nums text-faint">{ago(s.last_success_at)}</span>}
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "morning" : h < 18 ? "afternoon" : "evening";
}
