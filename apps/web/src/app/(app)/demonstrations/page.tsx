"use client";

import Link from "next/link";
import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Badge, Card, Empty, Kpi, Page, Q, Select } from "@/components/ui";

type Row = {
  id: string; city: "Berlin" | "Brussels"; office: string; date: string; from: string; to: string; topic: string; postcode: string; place: string; route: string;
  label: string; source: string; source_url: string | null; event_id?: number; relevance: number; why: string[];
};
type Forecast = {
  version: string; generated_at: string; from: string; to: string; agenda: Row[];
  per_day: { date: string; berlin: number; brussels: number; dresden?: number; relevant: number; max_relevance: number }[];
  counts: { berlin_notified: number; brussels_announced: number; dresden_notified?: number; relevant: number };
  sources: { berlin: { label: string; url: string; terms: string; snapshot_at: string | null; snapshots_kept: number; note: string | null }; brussels: { label: string; note: string };
    dresden?: { label: string; url: string; snapshot_at: string | null; note: string | null } };
  definition: string; privacy: string;
};

const TONE = ["neutral", "cyan", "warn", "crit"] as const;
const LABEL_TONE: Record<string, "ok" | "blue" | "warn"> = { confirmed: "ok", reported: "blue", unconfirmed: "warn" };
const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

export default function DemonstrationsPage() {
  const [city, setCity] = useState("all");
  const [pick, setPick] = useState<string | null>(null);
  const q = useApi<Forecast>("risk/demo-forecast?days=7", { refetchInterval: 10 * 60_000 });
  return (
    <Page title="Demonstration Forecast" subtitle="The next 7 days near Elia HQ (Brussels) and 50Hertz HQ (Berlin): what is planned, and what matters for us."
      actions={<Select value={city} onChange={setCity} options={[{ value: "all", label: "Brussels and Berlin" }, { value: "Brussels", label: "Brussels" }, { value: "Berlin", label: "Berlin" }]} />}>
      <Q q={q}>{(f) => {
        const rows = f.agenda.filter((a) => (city === "all" || a.city === city) && (!pick || a.date === pick));
        return (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Kpi label="Relevant for Elia" value={f.counts.relevant} unit="items" definition={f.definition} />
              <Kpi label="Notified in Berlin" value={f.counts.berlin_notified} unit="assemblies" definition="All assemblies on the Berlin police list in the window, relevant or not." />
              <Kpi label="Announced in Brussels" value={f.counts.brussels_announced} unit="items" definition={f.sources.brussels.note} />
              <Kpi label="Berlin list snapshots" value={f.sources.berlin.snapshots_kept} unit="snapshots" definition="Every 6-hour snapshot of the police list is kept, so GridEye builds its own history." />
            </div>
            <div className="grid grid-cols-4 gap-2 md:grid-cols-8">
              {f.per_day.map((d) => (
                <button key={d.date} onClick={() => setPick(pick === d.date ? null : d.date)}
                  className={cn("rounded-lg border p-2 text-left", pick === d.date ? "border-accent bg-panel-2" : "border-line hover:border-line-strong")}>
                  <div className="text-xs text-muted">{day(d.date)}</div>
                  <div className="mt-1 text-lg font-semibold">{d.relevant}</div>
                  <div className="text-[11px] text-faint">relevant · {d.berlin + d.brussels + (d.dresden ?? 0)} total</div>
                  {d.max_relevance > 0 && <Badge tone={TONE[d.max_relevance]} className="mt-1">max {d.max_relevance}</Badge>}
                </button>
              ))}
            </div>
            <Card title={pick ? `Agenda for ${day(pick)}` : "Agenda"} subtitle="Only items with relevance 1 or more. Hover the score for the reasons.">
              {rows.length === 0 ? <Empty>Nothing relevant for Elia in this window.</Empty> : (
                <ul className="divide-y divide-line">
                  {rows.map((a) => (
                    <li key={a.id} className="flex flex-wrap items-start gap-3 py-2.5 text-sm">
                      <div className="w-28 shrink-0 text-xs text-muted">{day(a.date)}{a.from ? ` · ${a.from}${a.to ? `-${a.to}` : ""}` : ""}</div>
                      <div className="min-w-0 flex-1">
                        <div>{a.topic}</div>
                        <div className="mt-0.5 text-xs text-muted">{a.city}{a.postcode ? ` ${a.postcode}` : ""}{a.place && a.place !== a.city ? ` · ${a.place}` : ""}{a.route ? ` · route: ${a.route}` : ""}</div>
                        <div className="mt-1 flex flex-wrap gap-2 text-xs text-faint">
                          <span>{a.why.join(" · ")}</span>
                          {a.source_url ? <a href={a.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline decoration-dotted">{a.source}<ExternalLink size={11} /></a> : <span>{a.source}</span>}
                          {a.event_id && <Link href={`/events/${a.event_id}`} className="underline decoration-dotted">Event</Link>}
                          {a.event_id && <Link href={`/cases?event=${a.event_id}`} className="underline decoration-dotted">Open case</Link>}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <Badge tone={LABEL_TONE[a.label] ?? "warn"}>{a.label.toUpperCase()}</Badge>
                        <Badge tone={TONE[a.relevance]} title={a.why.join("; ")}>Relevance {a.relevance}</Badge>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="Sources">
              <ul className="space-y-2 text-xs text-muted">
                <li><b className="text-fg">Berlin:</b> <a href={f.sources.berlin.url} target="_blank" rel="noreferrer" className="underline decoration-dotted">{f.sources.berlin.label}</a>.
                  {" "}{f.sources.berlin.snapshot_at ? `Last snapshot ${ago(f.sources.berlin.snapshot_at)}.` : f.sources.berlin.note} {f.sources.berlin.terms}</li>
                {f.sources.dresden && <li><b className="text-fg">Dresden (50Hertz area):</b> <a href={f.sources.dresden.url} target="_blank" rel="noreferrer" className="underline decoration-dotted">{f.sources.dresden.label}</a>.
                  {" "}{f.sources.dresden.snapshot_at ? `Last snapshot ${ago(f.sources.dresden.snapshot_at)}.` : f.sources.dresden.note}</li>}
                <li><b className="text-fg">Brussels:</b> {f.sources.brussels.label}. {f.sources.brussels.note}</li>
                <li><b className="text-fg">Privacy:</b> {f.privacy}</li>
              </ul>
            </Card>
          </div>
        );
      }}</Q>
    </Page>
  );
}
