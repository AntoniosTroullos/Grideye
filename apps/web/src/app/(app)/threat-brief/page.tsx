"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useState } from "react";
import { Copy, ExternalLink, Zap } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { Badge, Button, Card, Kpi, Page, Q, Select } from "@/components/ui";
import type { BriefOffice, BriefPoint } from "@/components/brief-map";

const BriefMap = dynamic(() => import("@/components/brief-map").then((m) => m.BriefMap), { ssr: false });

type Source = { publisher: string; url: string; title: string; published_at: string | null; trust_tier: number; category: string };
type Item = {
  event_id: number; section: string; severity: number; severity_reason: string[]; label: "confirmed" | "reported" | "unconfirmed"; status: string;
  what_happened: { headline: string; summary: string }; what_it_means: string; what_to_do: string; matched: string[];
  sources: Source[]; source_count: number; independent_sources: number; evidence_note: string; published_at: string | null; new: boolean; developing: boolean;
  place: { country: string | null; region: string | null; lat: number; lon: number; precision: string } | null;
  km_from: Record<string, number> | null; nearest_site: { name: string; kind: string; distance_km: number } | null; data_origin: string;
  region: "BE" | "50HZ" | "OTHER"; region_label: string;
};
type Section = { key: string; title: string; items: Item[]; quiet: boolean; quiet_text: string | null; max_severity: number };
type Brief = {
  version: string; generated_at: string; window_hours: number; lang: string;
  status: { value: "stay_alert" | "calm"; label: string; reason: string }; bottom_line: string;
  counts: { items: number; attention: number; new: number; by_label: Record<string, number>; by_region: Record<string, number> };
  regions: { key: string; label: string }[];
  sections: Section[]; map: { offices: BriefOffice[]; points: BriefPoint[] };
  definition: Record<string, string>; privacy: string; text: string;
};

const SEV_TONE = ["neutral", "cyan", "warn", "crit"] as const;
const LABEL_TONE = { confirmed: "ok", reported: "blue", unconfirmed: "warn" } as const;

function ItemCard({ i, focused }: { i: Item; focused: boolean }) {
  return (
    <div id={`item-${i.event_id}`} className={`rounded-lg border p-3 ${focused ? "border-[var(--color-accent)]" : "border-[var(--color-line)]"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={SEV_TONE[i.severity] ?? "neutral"} title={i.severity_reason.join("; ")}>Severity {i.severity}</Badge>
        <Badge tone={LABEL_TONE[i.label]} title={i.evidence_note}>{i.label.toUpperCase()}</Badge>
        <Badge tone="neutral" title={i.region_label}>{i.region === "50HZ" ? "50Hertz" : i.region === "BE" ? "Belgium" : "Elsewhere"}</Badge>
        {i.new && <Badge tone="accent">New</Badge>}
        {i.developing && <Badge>Developing</Badge>}
        {i.km_from && <span className="text-xs text-[var(--color-muted)]">{i.km_from["elia-hq"]} km from Elia HQ · {i.km_from["50hertz-hq"]} km from 50Hertz HQ</span>}
        <span className="ml-auto text-xs text-[var(--color-muted)]">{i.published_at ? ago(i.published_at) : ""}</span>
      </div>
      <dl className="mt-2 space-y-1.5 text-sm">
        <div><dt className="inline font-medium">What happened: </dt><dd className="inline">{i.what_happened.headline}{i.what_happened.summary ? `. ${i.what_happened.summary}` : ""}</dd></div>
        <div><dt className="inline font-medium">What it means for Elia: </dt><dd className="inline text-[var(--color-muted)]">{i.what_it_means}</dd></div>
        <div><dt className="inline font-medium">What to do or watch: </dt><dd className="inline text-[var(--color-muted)]">{i.what_to_do}</dd></div>
      </dl>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--color-muted)]">
        <span>{i.evidence_note}</span>
        {i.sources.map((s) => (
          <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline decoration-dotted hover:text-[var(--color-fg)]">
            {s.publisher}<ExternalLink size={11} />
          </a>
        ))}
        <Link href={`/events/${i.event_id}`} className="underline decoration-dotted hover:text-[var(--color-fg)]">Event</Link>
        <Link href={`/cases?event=${i.event_id}`} className="underline decoration-dotted hover:text-fg">Open case</Link>
        <Link href={`/scenario-builder?event=${i.event_id}&run=1`} className="inline-flex items-center gap-1 underline decoration-dotted hover:text-[var(--color-fg)]"><Zap size={11} />Impact now</Link>
      </div>
    </div>
  );
}

export default function ThreatBriefPage() {
  const [hours, setHours] = useState("48");
  const [lang, setLang] = useState("en");
  const [region, setRegion] = useState("");
  const [focus, setFocus] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const q = useApi<Brief>(`risk/threat-brief?hours=${hours}&lang=${lang}${region ? `&region=${region}` : ""}`, { refetchInterval: 5 * 60_000 });

  const pick = (id: number) => {
    setFocus(id);
    document.getElementById(`item-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  return (
    <Page title="Daily Threat Brief" subtitle="What happened, what it means for Elia, what to do. Public sources only; every claim keeps its source and label."
      actions={<div className="flex flex-wrap items-center gap-2">
        <Select value={hours} onChange={setHours} options={[{ value: "24", label: "Last 24 h" }, { value: "48", label: "Last 48 h" }, { value: "72", label: "Last 72 h" }, { value: "168", label: "Last 7 days" }]} />
        <Select label="Region" value={region} onChange={setRegion} options={[{ value: "", label: "All Elia Group regions" }, { value: "BE", label: "Belgium (Elia)" },
          { value: "50HZ", label: "Eastern Germany and Hamburg (50Hertz)" }, { value: "OTHER", label: "Elsewhere (context)" }]} />
        <Select value={lang} onChange={setLang} options={[{ value: "en", label: "English" }, { value: "nl", label: "Nederlands" }, { value: "fr", label: "Français" }]} />
        <Button size="sm" variant="ghost" disabled={!q.data} onClick={() => { if (q.data) { navigator.clipboard.writeText(q.data.text); setCopied(true); setTimeout(() => setCopied(false), 1500); } }}>
          <Copy size={14} />{copied ? "Copied" : "Copy as text"}
        </Button>
      </div>}>
      <Q q={q}>{(b) => (
        <div className="space-y-4">
          <Card>
            <div className="flex flex-wrap items-center gap-3">
              <span className={`rounded-md px-3 py-1 text-sm font-semibold ${b.status.value === "stay_alert" ? "bg-[var(--color-warn)]/20 text-[var(--color-warn)]" : "bg-[var(--color-ok)]/15 text-[var(--color-ok)]"}`}
                title={`${b.status.reason}. ${b.definition.status}`}>{b.status.label}</span>
              <p className="min-w-0 flex-1 text-base">{b.bottom_line}</p>
              <span className="text-xs text-[var(--color-muted)]">Generated {ago(b.generated_at)} · {b.version}</span>
            </div>
          </Card>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi label="Items in brief" value={b.counts.items} unit="items" definition="Distinct events that match one of the five sections in the window; copies of one story count once." />
            <Kpi label="Need attention" value={b.counts.attention} unit="items" definition={b.definition.status} />
            <Kpi label="New in 24 h" value={b.counts.new} unit="items" definition="First detected in the last 24 hours." />
            <Kpi label="Confirmed / reported / unconfirmed" value={`${b.counts.by_label.confirmed} / ${b.counts.by_label.reported} / ${b.counts.by_label.unconfirmed}`} unit="items" definition={b.definition.labels} />
          </div>
          <div className="grid gap-4 lg:grid-cols-[1fr_420px]">
            <div className="space-y-4">
              {b.sections.map((s) => (
                <Card key={s.key} title={s.title} actions={!s.quiet && <Badge tone={SEV_TONE[s.max_severity] ?? "neutral"}>max severity {s.max_severity}</Badge>}>
                  {s.quiet ? <p className="text-sm text-[var(--color-muted)]">{s.quiet_text}</p>
                    : <div className="space-y-2">{s.items.map((i) => <ItemCard key={i.event_id} i={i} focused={focus === i.event_id} />)}</div>}
                </Card>
              ))}
            </div>
            <div className="space-y-4 lg:sticky lg:top-4 lg:self-start">
              <Card title="Map" subtitle="White: Elia HQ and 50Hertz HQ. Dots: located items, colour and size by severity." bodyClass="p-0">
                <div className="h-[360px] overflow-hidden rounded-b-lg"><BriefMap offices={b.map.offices} points={b.map.points} onPick={pick} /></div>
              </Card>
              <Card title="How to read this brief">
                <ul className="space-y-2 text-xs text-[var(--color-muted)]">
                  <li><b className="text-[var(--color-fg)]">Severity:</b> {b.definition.severity}</li>
                  <li><b className="text-[var(--color-fg)]">Labels:</b> {b.definition.labels}</li>
                  <li><b className="text-[var(--color-fg)]">Distance:</b> {b.definition.distance}</li>
                  <li><b className="text-[var(--color-fg)]">Privacy:</b> {b.privacy}</li>
                </ul>
              </Card>
            </div>
          </div>
        </div>
      )}</Q>
    </Page>
  );
}
