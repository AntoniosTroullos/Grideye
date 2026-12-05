"use client";

import Link from "next/link";
import { ExternalLink } from "lucide-react";
import { useApi } from "@/lib/api";
import { Badge, Card, OriginBadge, PriorityBadge, Q } from "./ui";

type Tracked = {
  version: string; as_of: string; days: number; definition: string;
  sources: { label: string; url: string }[];
  projects: { key: string; name: string; kind: string; stage: string; description: string; refs: string[]; data_origin: string; events: number;
    latest: { id: number; title: string; status: string; priority: string; published_at: string | null }[] }[];
};

const STAGE_TONE: Record<string, "blue" | "warn" | "accent" | "ok"> = { planning: "blue", permitting: "warn", procurement: "accent", construction: "accent", commissioning: "ok", operational: "ok" };

/** Public Belgian grid projects GRIDEYE follows, with the news that names them. */
export function TrackedGridProjects() {
  const q = useApi<Tracked>("grid/projects");
  return (
    <Q q={q} rows={3}>
      {(d) => (
        <Card title="Belgian grid projects we track" subtitle={`Public reference as of ${d.as_of}. Stage as publicly reported; events from the last ${d.days} days.`}
          actions={<span className="flex gap-2 text-[11px]">{d.sources.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="flex items-center gap-0.5 text-blue hover:underline">{s.label}<ExternalLink className="h-3 w-3" /></a>)}</span>}>
          <div className="grid gap-2.5 md:grid-cols-2 xl:grid-cols-3" title={d.definition}>
            {d.projects.map((p) => (
              <div key={p.key} className="flex flex-col rounded-md border border-line p-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[13px] font-medium">{p.name}</span>
                  <Badge tone={STAGE_TONE[p.stage] ?? "neutral"}>{p.stage}</Badge>
                  <Badge>{p.kind.replace("_", " ")}</Badge>
                  <OriginBadge o={p.data_origin} />
                </div>
                <p className="mt-1 text-[12px] leading-snug text-muted">{p.description}</p>
                <div className="mt-2 text-[11.5px]">
                  <span className="text-faint">{p.events} {p.events === 1 ? "event" : "events"} mention it</span>
                  <ul className="mt-1 space-y-1">
                    {p.latest.map((e) => (
                      <li key={e.id} className="flex items-start gap-1.5"><PriorityBadge p={e.priority} /><Link href={`/events/${e.id}`} className="text-blue hover:underline">{e.title}</Link></li>
                    ))}
                  </ul>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </Q>
  );
}
