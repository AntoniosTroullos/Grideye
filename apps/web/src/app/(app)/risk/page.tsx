"use client";

import Link from "next/link";
import { useState } from "react";
import { api, useAction, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { Badge, Button, Card, Kpi, Meter, OriginBadge, Page, PriorityBadge, Q, Select, StatusBadge, Tabs } from "@/components/ui";

type Signal = {
  id: number; title: string; status: string; priority: string; data_origin: string; published_at: string | null; independent_sources: number;
  categories: Record<string, string[]>; top_category: string | null; permit_stage: string | null; permit_stage_label: string | null; weight: number; reason: string;
};
type Project = {
  key: string; name: string; kind: string; stage: string; operator: string; description: string; refs: string[]; data_origin: string;
  risk_index: { value: number; level: string; unit: string; reason: string };
  categories: { key: string; label: string; weight: number; share: number }[];
  permit_stage: { value: string; label: string; as_reported_by: number; published_at: string | null; status: string } | null;
  signals: Signal[]; signal_count: number;
};
type Radar = {
  version: string; taxonomy_version: string; days: number; definition: string; note: string; projects: Project[];
  categories: { key: string; label: string; weight: number; definition: string }[]; permit_stages: { key: string; label: string }[];
};
type Threat = Signal & { security_categories: string[]; near_project: { name: string; distance_km: number } | null; near_substation: { name: string; distance_km: number; kv?: number } | null };
type Threats = { days: number; threats: Threat[]; counts: Record<string, number>; definition: string; privacy: string };
type SitingPoint = { i: number; lat: number; lon: number; score: { value: number; level: string; reason: string }; signals: { id: number; title: string; status: string; distance_km: number; top_category: string }[];
  nearest_substation: { name: string; distance_km: number } | null };
type Siting = { version: string; score: { value: number; level: string; reason: string }; points: SitingPoint[]; layers: Record<string, string>; definition: string };

const LEVEL_TONE: Record<string, "crit" | "warn" | "blue" | "neutral"> = { high: "crit", elevated: "warn", low: "blue", quiet: "neutral" };
const METER_TONE: Record<string, "crit" | "warn" | "cyan" | "ok"> = { high: "crit", elevated: "warn", low: "cyan", quiet: "ok" };
const LADDER = ["public_inquiry", "permit_granted", "appeal_filed", "appeal_rejected", "suspended", "annulled"];

// Illustrative corridors for the siting screen: city waypoints, not Elia route plans.
const ROUTES: Record<string, { label: string; route: { lat: number; lon: number }[] }> = {
  wf_inland: { label: "West Flanders: Bruges to Avelgem via Izegem", route: [{ lat: 51.21, lon: 3.22 }, { lat: 50.92, lon: 3.21 }, { lat: 50.83, lon: 3.27 }, { lat: 50.77, lon: 3.44 }] },
  wf_west: { label: "West Flanders: Bruges to Avelgem via Roeselare and Kortrijk west", route: [{ lat: 51.21, lon: 3.22 }, { lat: 50.95, lon: 3.12 }, { lat: 50.85, lon: 3.17 }, { lat: 50.77, lon: 3.44 }] },
  hainaut: { label: "Hainaut: Avelgem to Courcelles", route: [{ lat: 50.77, lon: 3.44 }, { lat: 50.61, lon: 3.8 }, { lat: 50.5, lon: 4.1 }, { lat: 50.46, lon: 4.37 }] },
};

export default function RiskRadarPage() {
  const [tab, setTab] = useState<"radar" | "threats" | "siting">("radar");
  const [days, setDays] = useState("180");
  return (
    <Page
      title="Project Risk Radar"
      subtitle="What could delay Elia Group's build projects, how sure we are, and where to look first. Public news, court and permit decisions, read every day."
      actions={tab === "radar" ? <Select label="Window" value={days} onChange={setDays} options={["30", "90", "180", "365"].map((d) => ({ value: d, label: `Last ${d} days` }))} /> : undefined}
    >
      <div className="mb-4"><Tabs value={tab} onChange={setTab} tabs={[{ value: "radar", label: "Projects" }, { value: "threats", label: "Threats near assets" }, { value: "siting", label: "Corridor siting" }]} /></div>
      {tab === "radar" && <RadarView days={days} />}
      {tab === "threats" && <ThreatsView />}
      {tab === "siting" && <SitingView />}
    </Page>
  );
}

function RadarView({ days }: { days: string }) {
  const q = useApi<Radar>(`risk/radar?days=${days}`);
  return (
    <Q q={q} rows={6}>
      {(d) => {
        const high = d.projects.filter((p) => p.risk_index.level === "high").length;
        const suspended = d.projects.filter((p) => p.permit_stage && ["suspended", "annulled"].includes(p.permit_stage.value)).length;
        const signals = d.projects.reduce((n, p) => n + p.signal_count, 0);
        return (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <Kpi label="Projects at high risk" value={high} unit={`of ${d.projects.length} tracked`} tone={high ? "crit" : null} definition="Projects whose risk index is 60 or more. The index is a weighted signal score, not a probability." />
              <Kpi label="Permits suspended or annulled" value={suspended} unit="latest permit stage reported" tone={suspended ? "warn" : null} definition="Projects whose most recent permit-related signal reports a suspension, halted works or an annulment." />
              <Kpi label="Risk signals" value={signals} unit={`last ${d.days} days`} definition="Non-noise public items that name a tracked project and match at least one risk category (risk-taxonomy-v1)." />
            </div>
            <p className="text-[11.5px] text-faint">{d.definition} {d.note}</p>
            <div className="grid gap-3 xl:grid-cols-2">
              {d.projects.map((p) => <ProjectCard key={p.key} p={p} />)}
            </div>
          </div>
        );
      }}
    </Q>
  );
}

function ProjectCard({ p }: { p: Project }) {
  const [open, setOpen] = useState(false);
  const lvl = p.risk_index.level;
  return (
    <Card
      title={<span>{p.name}<span className="ml-1.5 text-[11.5px] font-normal text-faint">{p.operator} · {p.kind.replace("_", " ")} · {p.stage}</span></span>}
      actions={<Badge tone={LEVEL_TONE[lvl]} title={p.risk_index.reason}>{lvl} · {p.risk_index.value}</Badge>}
      bodyClass="p-0"
    >
      <div className="space-y-2 px-3.5 py-2.5 text-[12.5px]">
        <div title={p.risk_index.reason}><Meter value={p.risk_index.value} tone={METER_TONE[lvl]} /></div>
        <p className="text-muted">{p.description}</p>
        <PermitLadder current={p.permit_stage?.value ?? null} />
        {p.permit_stage && (
          <p className="text-[11.5px] text-faint">
            Latest permit stage: <span className="font-medium text-text">{p.permit_stage.label}</span> as reported {p.permit_stage.published_at ? ago(p.permit_stage.published_at) : ""} (<StatusBadge s={p.permit_stage.status} />, <Link className="text-blue hover:underline" href={`/events/${p.permit_stage.as_reported_by}`}>source</Link>)
          </p>
        )}
        {p.categories.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {p.categories.map((c) => <Badge key={c.key} tone={c.key === "sabotage_physical" || c.key === "cyber_hybrid" ? "warn" : "neutral"} title={`Share of this project's risk weight: ${Math.round(c.share * 100)}%`}>{c.label} {Math.round(c.share * 100)}%</Badge>)}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-faint"><OriginBadge o={p.data_origin} /> project facts as publicly reported · {p.refs.map((r, i) => <a key={r} className="text-blue hover:underline" href={r} target="_blank" rel="noreferrer">source {i + 1}</a>)}</div>
      </div>
      {p.signals.length ? (
        <div className="border-t border-line">
          {(open ? p.signals : p.signals.slice(0, 3)).map((s) => <SignalRow key={s.id} s={s} />)}
          {p.signals.length > 3 && <button className="w-full px-3.5 py-1.5 text-left text-[11.5px] text-blue hover:underline" onClick={() => setOpen(!open)}>{open ? "Show fewer" : `Show all ${p.signal_count} signals`}</button>}
        </div>
      ) : (
        <p className="border-t border-line px-3.5 py-2.5 text-[11.5px] text-faint">Quiet: no risk signals name this project in the window.</p>
      )}
    </Card>
  );
}

function PermitLadder({ current }: { current: string | null }) {
  const labels: Record<string, string> = { public_inquiry: "Inquiry", permit_granted: "Granted", appeal_filed: "Appeal", appeal_rejected: "Appeal rejected", suspended: "Suspended", annulled: "Annulled" };
  return (
    <div className="flex flex-wrap items-center gap-1 text-[10.5px]" aria-label="Permit stage ladder">
      {LADDER.map((k) => (
        <span key={k} className={`rounded border px-1.5 py-0.5 ${current === k ? (k === "suspended" || k === "annulled" ? "border-crit/60 bg-crit/10 font-semibold text-crit" : "border-blue/50 bg-blue/10 font-semibold text-blue") : "border-line text-faint"}`}>{labels[k]}</span>
      ))}
    </div>
  );
}

function SignalRow({ s }: { s: Signal }) {
  return (
    <div className="border-b border-line px-3.5 py-2 text-[12px] last:border-b-0">
      <div className="flex flex-wrap items-center gap-1.5">
        <PriorityBadge p={s.priority} />
        <StatusBadge s={s.status} />
        {s.status === "unverified" && <span className="text-[10.5px] font-semibold uppercase text-warn">UNVERIFIED</span>}
        {s.permit_stage_label && <Badge tone={s.permit_stage === "suspended" || s.permit_stage === "annulled" ? "crit" : "blue"}>{s.permit_stage_label}</Badge>}
        <span className="text-[11px] text-faint">{s.published_at ? ago(s.published_at) : ""}</span>
      </div>
      <Link href={`/events/${s.id}`} className="mt-0.5 block font-medium hover:underline">{s.title}</Link>
      <p className="text-[10.5px] text-faint" title={Object.entries(s.categories).map(([k, v]) => `${k}: ${v.join(", ")}`).join(" · ")}>Weight {s.weight}: {s.reason}</p>
    </div>
  );
}

function ThreatsView() {
  const q = useApi<Threats>("risk/threats");
  return (
    <Q q={q} rows={6}>
      {(d) => (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Kpi label="Sabotage, theft and physical attacks" value={d.counts.sabotage_physical ?? 0} unit={`items, last ${d.days} days`} definition="Public items tagged sabotage_physical (risk-taxonomy-v1) in BE, NL, DE, northern France and the southern North Sea, or not located." />
            <Kpi label="Cyber, drones and subsea threats" value={d.counts.cyber_hybrid ?? 0} unit={`items, last ${d.days} days`} definition="Public items tagged cyber_hybrid (risk-taxonomy-v1) in the same region." />
          </div>
          <p className="text-[11.5px] text-faint">{d.definition} {d.privacy}</p>
          <Card bodyClass="p-0" title="Threat signals">
            {d.threats.length ? d.threats.map((t) => (
              <div key={t.id}>
                <SignalRow s={t} />
                {(t.near_project || t.near_substation) && (
                  <p className="-mt-1 border-b border-line px-3.5 pb-2 text-[10.5px] text-faint">
                    {t.near_substation && <>Nearest substation: {t.near_substation.name}{t.near_substation.kv ? ` (${t.near_substation.kv} kV)` : ""}, {t.near_substation.distance_km} km. </>}
                    {t.near_project && <>Nearest tracked project: {t.near_project.name}, {t.near_project.distance_km} km.</>}
                  </p>
                )}
              </div>
            )) : <p className="px-3.5 py-3 text-[12px] text-faint">No threat signals in this window.</p>}
          </Card>
        </div>
      )}
    </Q>
  );
}

function SitingView() {
  const [a, setA] = useState("wf_inland");
  const [b, setB] = useState("wf_west");
  const run = useAction((key: string) => api<Siting>("risk/siting", { body: { route: ROUTES[key].route, radius_km: 10 } }), []);
  const [res, setRes] = useState<Record<string, Siting>>({});
  const go = async () => {
    const ra = await run.mutateAsync(a);
    const rb = await run.mutateAsync(b);
    setRes({ [a]: ra, [b]: rb });
  };
  const opts = Object.entries(ROUTES).map(([value, r]) => ({ value, label: r.label }));
  return (
    <div className="space-y-3">
      <p className="text-[12px] text-muted">Compare two candidate corridors against the public record of permit fights, opposition, protected nature and security incidents within 10 km of each waypoint. Waypoints are illustrative city points, not Elia route plans.</p>
      <div className="flex flex-wrap items-end gap-2">
        <Select label="Option A" value={a} onChange={setA} options={opts} />
        <Select label="Option B" value={b} onChange={setB} options={opts} />
        <Button onClick={go} loading={run.isPending}>Compare</Button>
      </div>
      {run.error ? <p className="text-[12px] text-crit">{String((run.error as Error).message)}</p> : null}
      <div className="grid gap-3 lg:grid-cols-2">
        {[a, b].filter((k) => res[k]).map((k) => {
          const s = res[k];
          return (
            <Card key={k} title={ROUTES[k].label} actions={<Badge tone={LEVEL_TONE[s.score.level]} title={s.score.reason}>{s.score.level} · {s.score.value}</Badge>} bodyClass="p-0">
              {s.points.map((p) => (
                <div key={p.i} className="border-b border-line px-3.5 py-2 text-[12px] last:border-b-0">
                  <div className="flex items-center justify-between gap-2"><span className="font-medium">Waypoint {p.i + 1} ({p.lat.toFixed(2)}, {p.lon.toFixed(2)})</span><Badge tone={LEVEL_TONE[p.score.level]}>{p.score.value}</Badge></div>
                  <p className="text-[10.5px] text-faint">{p.score.reason}{p.nearest_substation ? ` · nearest substation ${p.nearest_substation.name}, ${p.nearest_substation.distance_km} km` : ""}</p>
                  {p.signals.slice(0, 3).map((e) => <Link key={e.id} href={`/events/${e.id}`} className="block truncate text-[11.5px] text-blue hover:underline">{e.title} ({e.distance_km} km, {e.status})</Link>)}
                </div>
              ))}
              <p className="px-3.5 py-2 text-[10.5px] text-faint">{s.definition} Natura 2000: {s.layers.natura2000}. Flood zones: {s.layers.flood_zones}.</p>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
