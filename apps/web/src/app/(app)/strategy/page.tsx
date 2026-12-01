"use client";

import Link from "next/link";
import { useState } from "react";
import { useApi } from "@/lib/api";
import type { EventSummary } from "@/lib/types";
import { EventRow } from "@/components/events";
import { Badge, Card, OriginBadge, Page, Q, Select } from "@/components/ui";

type Pillar = {
  key: string; title: string; description: string; geography?: string; keywords: string[]; match_count: number;
  companies: { id: number; name: string; relationship: string; data_origin: string }[];
  events: (EventSummary & { match_reasons: string[] })[];
};
type Profile = {
  version: string; updated: string; provided_by: string; context: string; window_days: number; events_considered: number; matching_note: string;
  sections: { key: string; title: string; intro: string; pillars: Pillar[] }[];
};

const REL_TONE: Record<string, "warn" | "cyan" | "accent" | "neutral"> = { competitor: "warn", partner: "cyan", self: "accent" };

export default function StrategyPage() {
  const [days, setDays] = useState("90");
  const q = useApi<Profile>(`strategy/profile?days=${days}`);
  return (
    <Page
      title="Strategy Profile"
      subtitle="Who we compete with, who we partner with and what we would buy, matched against current intelligence."
      actions={<Select label="Window" value={days} onChange={setDays} options={["30", "90", "180", "365"].map((d) => ({ value: d, label: `Last ${d} days` }))} />}
    >
      <Q q={q} rows={6}>
        {(d) => (
          <div className="space-y-5">
            <div className="rounded-lg border border-line bg-panel px-3.5 py-3 text-[12.5px]">
              <div className="mb-1 flex flex-wrap items-center gap-1.5">
                <OriginBadge o="user" />
                <span className="text-[11.5px] text-faint">{d.provided_by} · {d.version}. The organization&apos;s own assessment, not reported fact.</span>
              </div>
              <p className="text-muted">{d.context}</p>
              <p className="mt-1 text-[11.5px] text-faint">{d.events_considered} events in the last {d.window_days} days were checked. {d.matching_note}</p>
            </div>
            {d.sections.map((s) => (
              <section key={s.key}>
                <h2 className="text-[14px] font-semibold">{s.title}</h2>
                <p className="mb-2 text-[12px] text-muted">{s.intro}</p>
                <div className="grid gap-3 lg:grid-cols-2">
                  {s.pillars.map((p) => <PillarCard key={p.key} p={p} days={d.window_days} />)}
                </div>
              </section>
            ))}
          </div>
        )}
      </Q>
    </Page>
  );
}

function PillarCard({ p, days }: { p: Pillar; days: number }) {
  return (
    <Card
      title={<span>{p.title}{p.geography && <span className="ml-1.5 text-[11.5px] font-normal text-faint">{p.geography}</span>}</span>}
      actions={<Badge tone={p.match_count ? "blue" : "neutral"} title={`Events in the last ${days} days that name a linked company or contain a keyword`}>{p.match_count} matching event{p.match_count === 1 ? "" : "s"}</Badge>}
      bodyClass="p-0"
    >
      <div className="space-y-1.5 px-3.5 py-2.5 text-[12.5px]">
        <p className="text-muted">{p.description}</p>
        {p.companies.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {p.companies.map((c) => (
              <Link key={c.id} href={`/companies/${c.id}`} className="hover:opacity-80"><Badge tone={REL_TONE[c.relationship] ?? "neutral"} title={`Relationship: ${c.relationship}`}>{c.name}</Badge></Link>
            ))}
          </div>
        )}
        <p className="text-[11px] text-faint">Keywords: {p.keywords.map((k) => k.trim()).join(", ")}</p>
      </div>
      {p.events.length ? (
        <div className="border-t border-line">
          {p.events.slice(0, 3).map((e) => (
            <div key={e.id}>
              <EventRow e={e} compact />
              <p className="-mt-1.5 px-3.5 pb-2 text-[10.5px] text-faint">Matched on {e.match_reasons.join(", ")}</p>
            </div>
          ))}
        </div>
      ) : (
        <p className="border-t border-line px-3.5 py-2.5 text-[11.5px] text-faint">No matching events in this window.</p>
      )}
    </Card>
  );
}
