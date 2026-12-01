"use client";

import Link from "next/link";
import { useApi } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { EventFeed } from "@/components/events";
import { Badge, Card, Page, Q, StatusBadge } from "@/components/ui";

const STAGES: [string, string, string][] = [
  ["draft_proposal", "Draft proposal", "Not law. May change substantially."],
  ["consultation", "Open consultation", "Stakeholders can respond before the deadline."],
  ["adopted", "Adopted", "Formally agreed; may not yet apply."],
  ["in_force", "In force", "A legal requirement that applies now."],
];

export default function RegulatoryPage() {
  const q = useApi<{ items: EventSummary[] }>("events?event_type=regulatory&days=365&limit=100");
  return (
    <Page title="Regulatory & Policy" subtitle="Developments are classified by legal stage so a draft is never presented as a legal requirement.">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Card title="Regulatory developments" bodyClass="p-0"><EventFeed fixed={{ event_type: "regulatory" }} limit={100} /></Card>
        <div className="space-y-4">
          <Card title="Legal stages">
            <Q q={q}>
              {(d) => (
                <ul className="space-y-2.5">{STAGES.map(([k, label, help]) => {
                  const n = d.items.filter((e) => e.legal_stage === k).length;
                  return <li key={k}><div className="flex items-center justify-between"><Badge tone="accent">{label}</Badge><span className="tabular-nums text-[12.5px]">{n}</span></div><p className="mt-0.5 text-[11.5px] text-faint">{help}</p></li>;
                })}</ul>
              )}
            </Q>
          </Card>
          <Card title="Deadlines" subtitle="Consultation responses and compliance dates">
            <Q q={q} isEmpty={(d) => !d.items.some((e) => e.deadline)} empty="No upcoming deadlines.">
              {(d) => <ul className="space-y-2 text-[12.5px]">{d.items.filter((e) => e.deadline).sort((a, b) => a.deadline!.localeCompare(b.deadline!)).map((e) => (
                <li key={e.id}><div className="text-[11.5px] font-semibold text-warn">{fmtDate(e.deadline)} · {Math.ceil((+new Date(e.deadline!) - Date.now()) / 86400000)} days</div><Link href={`/events/${e.id}`} className="hover:text-blue">{e.title}</Link> <StatusBadge s={e.status} /></li>))}</ul>}
            </Q>
          </Card>
        </div>
      </div>
    </Page>
  );
}
