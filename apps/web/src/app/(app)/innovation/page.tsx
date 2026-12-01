"use client";

import Link from "next/link";
import { useApi } from "@/lib/api";
import type { Company } from "@/lib/types";
import { EventFeed } from "@/components/events";
import { Badge, Card, OriginBadge, Page, Q } from "@/components/ui";

export default function InnovationPage() {
  const startups = useApi<(Company & { trl_evidence?: string })[]>("companies?company_type=startup");
  return (
    <Page title="Innovation & Technology" subtitle="Start-ups, technology developments and pilots. Readiness levels show their evidence; company claims are labelled as such.">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card title="Technology signals" bodyClass="p-0"><EventFeed fixed={{ event_type: "technology" }} limit={50} /></Card>
        <div className="space-y-4">
          <Card title="Start-ups">
            <Q q={startups} empty="No start-ups recorded.">
              {(rows) => <ul className="space-y-2.5">{rows.map((c) => (
                <li key={c.id}><div className="flex items-center gap-1.5"><Link href={`/companies/${c.id}`} className="text-[12.5px] font-medium hover:text-blue">{c.name}</Link><Badge tone="cyan" title="Technology readiness level">TRL {c.technology_readiness ?? "?"}</Badge><OriginBadge o={c.data_origin} /></div>
                  <p className="text-[11.5px] text-muted">{c.technologies.join(", ")} · {c.hq_city}, {c.hq_country}</p><p className="text-[11.5px] text-faint">{c.description}</p></li>))}</ul>}
            </Q>
          </Card>
          <Card title="Investment signals in new technologies" bodyClass="p-0"><EventFeed fixed={{ event_type: "investment" }} hideFilters compact limit={8} /></Card>
        </div>
      </div>
    </Page>
  );
}
