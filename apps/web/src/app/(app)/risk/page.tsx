"use client";

import Link from "next/link";
import { useState } from "react";
import { api, useAction, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import dynamic from "next/dynamic";
import { Badge, Button, Card, Kpi, Meter, OriginBadge, Page, PriorityBadge, Q, Select, StatusBadge, Tabs, Textarea } from "@/components/ui";
import { DelayBudgetView } from "@/components/delay-budget";
import type { ImpactLine, ImpactPoint } from "@/components/impact-map";

const ImpactMap = dynamic(() => import("@/components/impact-map").then((m) => m.ImpactMap), { ssr: false });

type Signal = {
  id: number; title: string; status: string; priority: string; data_origin: string; published_at: string | null; independent_sources: number;
  categories: Record<string, string[]>; top_category: string | null; permit_stage: string | null; permit_stage_label: string | null; weight: number; reason: string;
  lat?: number | null; lon?: number | null;
};
type SocialPost = { id: number; event_id: number | null; title: string; publisher: string; url: string; published_at: string; categories: string[]; permit_stage: string | null; status: string };
type SocialPulseItem = {
  version: string; data_origin: string; corroborates: boolean; project_key: string; project_name: string; operator: string;
  pulse_index: { value: number; level: string; unit: string; reason: string };
  post_count: number; recent_14d_count: number; communities: string[];
  categories: { key: string; label: string; count: number }[];
  suggested_stress_test: { label: string; extra_delay_months: number; reason: string } | null;
  recent_posts: SocialPost[]; evidence_note: string;
};
type SocialPulseOverview = {
  version: string; scoring_rule: string; data_origin: string; days: number; definition: string; privacy: string;
  impact_channels: { key: string; label: string; horizon: string; mechanism: string; grideye_link: string }[];
  connectors: { key: string; name: string; adapter: string; is_active: boolean; connected: boolean; item_count: number; last_fetched_at: string | null; last_error: string | null; note: string }[];
  totals: { total_posts: number; recent_14d_posts: number; distinct_communities: number; communities: string[]; surging_projects: number; active_projects: number; connected_sources: number; configured_sources: number };
  projects: SocialPulseItem[];
};
type Project = {
  key: string; name: string; kind: string; stage: string; operator: string; description: string; refs: string[]; data_origin: string;
  risk_index: { value: number; level: string; unit: string; reason: string };
  categories: { key: string; label: string; weight: number; share: number }[];
  permit_stage: { value: string; label: string; as_reported_by: number; published_at: string | null; status: string } | null;
  signals: Signal[]; signal_count: number;
  social_pulse?: SocialPulseItem;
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

const LEVEL_TONE: Record<string, "crit" | "warn" | "blue" | "neutral"> = { high: "crit", elevated: "warn", low: "blue", quiet: "neutral", surging: "warn", active: "warn", watch: "blue" };
const METER_TONE: Record<string, "crit" | "warn" | "cyan" | "ok"> = { high: "crit", elevated: "warn", low: "cyan", quiet: "ok", surging: "warn", active: "warn", watch: "cyan" };
const LADDER = ["public_inquiry", "permit_granted", "appeal_filed", "appeal_rejected", "suspended", "annulled"];

// Illustrative corridors for the siting screen: city waypoints, not Elia route plans.
const ROUTES: Record<string, { label: string; route: { lat: number; lon: number }[] }> = {
  wf_inland: { label: "West Flanders: Bruges to Avelgem via Izegem", route: [{ lat: 51.21, lon: 3.22 }, { lat: 50.92, lon: 3.21 }, { lat: 50.83, lon: 3.27 }, { lat: 50.77, lon: 3.44 }] },
  wf_west: { label: "West Flanders: Bruges to Avelgem via Roeselare and Kortrijk west", route: [{ lat: 51.21, lon: 3.22 }, { lat: 50.95, lon: 3.12 }, { lat: 50.85, lon: 3.17 }, { lat: 50.77, lon: 3.44 }] },
  hainaut: { label: "Hainaut: Avelgem to Courcelles", route: [{ lat: 50.77, lon: 3.44 }, { lat: 50.61, lon: 3.8 }, { lat: 50.5, lon: 4.1 }, { lat: 50.46, lon: 4.37 }] },
};

export default function RiskRadarPage() {
  const [tab, setTab] = useState<"radar" | "delay" | "social" | "threats" | "siting" | "lab">("radar");
  const [days, setDays] = useState("180");
  const [delayProject, setDelayProject] = useState("ventilus");
  const openDelay = (key: string) => {
    setDelayProject(key);
    setTab("delay");
  };
  return (
    <Page
      title="Project Risk Radar"
      subtitle="What could delay Elia Group's build projects, how sure we are, and where to look first. Public news, court and permit decisions, read every day."
      actions={tab === "radar" || tab === "delay" || tab === "social" ? <Select label="Window" value={days} onChange={setDays} options={["30", "90", "180", "365"].map((d) => ({ value: d, label: `Last ${d} days` }))} /> : undefined}
    >
      <div className="mb-4"><Tabs value={tab} onChange={setTab} tabs={[{ value: "radar", label: "Projects" }, { value: "delay", label: "Delay & budget" }, { value: "social", label: "Social pulse" }, { value: "threats", label: "Threats near assets" }, { value: "siting", label: "Corridor siting" }, { value: "lab", label: "Scenario lab" }]} /></div>
      {tab === "radar" && <RadarView days={days} onOpenDelay={openDelay} />}
      {tab === "delay" && <DelayBudgetView key={`${delayProject}-${days}`} projectKey={delayProject} onSelectProject={setDelayProject} days={days} />}
      {tab === "social" && <SocialPulseView days={days} onOpenDelay={openDelay} />}
      {tab === "threats" && <ThreatsView />}
      {tab === "siting" && <SitingView />}
      {tab === "lab" && <ScenarioLab />}
    </Page>
  );
}

function RadarView({ days, onOpenDelay }: { days: string; onOpenDelay: (key: string) => void }) {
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
              {d.projects.map((p) => <ProjectCard key={p.key} p={p} onOpenDelay={onOpenDelay} />)}
            </div>
          </div>
        );
      }}
    </Q>
  );
}

function ProjectCard({ p, onOpenDelay }: { p: Project; onOpenDelay: (key: string) => void }) {
  const [open, setOpen] = useState(false);
  const lvl = p.risk_index.level;
  return (
    <Card
      title={<span>{p.name}<span className="ml-1.5 text-[11.5px] font-normal text-faint">{p.operator} · {p.kind.replace("_", " ")} · {p.stage}</span></span>}
      actions={<div className="flex items-center gap-1.5"><Badge tone={LEVEL_TONE[lvl]} title={p.risk_index.reason}>{lvl} · {p.risk_index.value}</Badge><Button size="sm" variant="ghost" onClick={() => onOpenDelay(p.key)}>Delay &amp; budget</Button></div>}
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
        {p.social_pulse && p.social_pulse.post_count > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-1.5 rounded border border-warn/30 bg-warn/5 px-2.5 py-1.5 text-[11.5px]">
            <div className="flex flex-wrap items-center gap-1.5" title={p.social_pulse.pulse_index.reason}>
              <span className="font-semibold uppercase text-warn">UNVERIFIED</span>
              <span className="text-text">Community pulse: {p.social_pulse.pulse_index.level} ({p.social_pulse.pulse_index.value})</span>
              <span className="text-faint">· {p.social_pulse.post_count} post(s) in {p.social_pulse.communities.join(", ")} (never corroborates)</span>
            </div>
            {p.social_pulse.suggested_stress_test && (
              <Button size="sm" variant="ghost" onClick={() => onOpenDelay(p.key)} title={p.social_pulse.suggested_stress_test.reason}>
                {p.social_pulse.suggested_stress_test.label}
              </Button>
            )}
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

function SocialPulseView({ days, onOpenDelay }: { days: string; onOpenDelay: (key: string) => void }) {
  const q = useApi<SocialPulseOverview>(`risk/social-pulse?days=${days}`);
  return (
    <Q q={q} rows={6}>
      {(d) => (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi label="Social posts (unverified)" value={d.totals.total_posts} unit={`last ${d.days} days`} definition="Community & institutional social posts naming tracked projects. Under scoring-v2, social posts never corroborate or confirm facts." />
            <Kpi label="Recent 14d velocity" value={d.totals.recent_14d_posts} unit="posts in last 14 days" tone={d.totals.recent_14d_posts > 0 ? "warn" : null} definition="Short-window community chatter velocity used as an early opposition/security lead indicator." />
            <Kpi label="Active / surging projects" value={d.totals.active_projects + d.totals.surging_projects} unit={`of ${d.projects.length} tracked`} tone={d.totals.surging_projects > 0 ? "warn" : null} definition="Projects with unverified community pulse >= 30 (social-pulse-v1). Not a probability of delay." />
            <Kpi label="Connected social feeds" value={d.totals.connected_sources} unit={`of ${d.totals.configured_sources} configured`} definition="Official community/institutional social APIs currently connected with credentials (Reddit free OAuth / X institutional / Meta off until licensed)." />
          </div>
          <p className="text-[11.5px] text-faint">
            <span className="font-semibold uppercase text-warn">UNVERIFIED LEAD SIGNAL ONLY · </span>
            {d.definition} {d.privacy}
          </p>
          <Card title="Social listening connectors (communities & institutions only)" bodyClass="p-0">
            {d.connectors.length ? (
              <div className="divide-y divide-line">
                {d.connectors.map((c) => (
                  <div key={c.key} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 text-[12px]">
                    <div>
                      <span className="font-medium">{c.name}</span>
                      <span className="ml-1.5 text-[11px] text-faint">({c.adapter})</span>
                      <p className="text-[11px] text-faint">{c.note}</p>
                    </div>
                    <Badge tone={c.connected ? "blue" : "neutral"}>{c.connected ? `connected · ${c.item_count} items` : "not connected"}</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="px-3.5 py-2.5 text-[12px] text-faint">No social sources configured in this tenant.</p>
            )}
          </Card>
          <div className="grid gap-3 xl:grid-cols-2">
            {d.projects.map((p) => (
              <Card
                key={p.project_key}
                title={<span>{p.project_name}<span className="ml-1.5 text-[11.5px] font-normal text-faint">{p.operator}</span></span>}
                actions={
                  <div className="flex items-center gap-1.5">
                    <Badge tone={LEVEL_TONE[p.pulse_index.level] ?? "neutral"} title={p.pulse_index.reason}>UNVERIFIED · {p.pulse_index.level} · {p.pulse_index.value}</Badge>
                    {p.suggested_stress_test && (
                      <Button size="sm" variant="ghost" onClick={() => onOpenDelay(p.project_key)} title={p.suggested_stress_test.reason}>
                        {p.suggested_stress_test.label}
                      </Button>
                    )}
                  </div>
                }
                bodyClass="p-0"
              >
                <div className="space-y-2 px-3.5 py-2.5 text-[12px]">
                  <div title={p.pulse_index.reason}><Meter value={p.pulse_index.value} tone={METER_TONE[p.pulse_index.level] ?? "ok"} /></div>
                  <p className="text-[11.5px] text-muted">{p.pulse_index.reason}</p>
                  {p.communities.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {p.communities.map((c) => <Badge key={c} tone="neutral">{c}</Badge>)}
                      {p.categories.map((cat) => <Badge key={cat.key} tone="warn">{cat.label} ({cat.count})</Badge>)}
                    </div>
                  )}
                  <p className="text-[10.5px] text-faint">{p.evidence_note}</p>
                </div>
                {p.recent_posts.length > 0 && (
                  <div className="border-t border-line divide-y divide-line">
                    {p.recent_posts.map((post) => (
                      <div key={post.id} className="px-3.5 py-2 text-[11.5px]">
                        <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] text-faint">
                          <span className="font-semibold uppercase text-warn">UNVERIFIED</span>
                          <Badge tone="neutral">{post.publisher}</Badge>
                          <span>{ago(post.published_at)}</span>
                        </div>
                        {post.event_id ? (
                          <Link href={`/events/${post.event_id}`} className="mt-0.5 block font-medium hover:underline">{post.title}</Link>
                        ) : (
                          <a href={post.url} target="_blank" rel="noreferrer" className="mt-0.5 block font-medium hover:underline">{post.title}</a>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            ))}
          </div>
          <Card title="How social media & community news impact the grid (5 TSO risk channels)" bodyClass="p-0">
            <div className="divide-y divide-line">
              {d.impact_channels.map((ch) => (
                <div key={ch.key} className="px-3.5 py-2.5 text-[12px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{ch.label}</span>
                    <Badge tone="neutral">{ch.horizon}</Badge>
                  </div>
                  <p className="mt-0.5 text-[11.5px] text-muted">{ch.mechanism}</p>
                  <p className="mt-0.5 text-[11px] text-faint">GRIDEYE workflow: {ch.grideye_link}</p>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </Q>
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

/* ------------------------------------------------------------------ scenario lab: steps 3-7 */

type Params = { disruption: string; line_id?: number; bus_id?: number; plant_name?: string; capacity_reduction_pct?: number; duration_hours: number; conditions: string; country?: string; mw?: number };
type Exposure = {
  center: { lat: number; lon: number }; radius_km: number; note: string;
  event: { id?: number; title: string; status?: string; categories?: Record<string, string[]> };
  substations: { bus_id: number; name: string; kv: number; distance_km: number }[];
  lines: { id: number; name: string; kv: number; distance_km: number }[];
  plants: { name: string; fuel: string; capacity_mw: number; distance_km: number }[];
  projects: { key: string; name: string; distance_km: number }[];
  proposals: (Params & { label: string })[];
};
type Parsed = { params: Params; why: Record<string, string>; missing: string[]; conditions_available: string[]; note: string };
type ChangeRow = ImpactLine & { kv: number; base_mw: number; risk_mw: number; base_loading_pct: number };
type SimResult = {
  engine: string; params: Params; definition: string; assumptions: string[]; limitations: string[];
  disruption: { open_branches: { name: string }[]; lost_plants: string[]; lost_substations: { name: string; kv: number; lat: number; lon: number }[]; derated: { name: string; remaining_rating_pct: number }[] };
  baseline: { overloaded_lines: number }; risk: { overloaded_lines: number; islanded_substations: number; unserved_mw: number; unserved_mwh: number;
    value_of_lost_load: { country: string; unserved_mwh: number; voll_eur_mwh: number; eur: number; source: string; url: string }[]; value_of_lost_load_note: string };
  generation_trip: { country: string; mw: number; exceeds_reference_incident: boolean; reason: string } | null;
  impact: { headline: string; new_overloads: ChangeRow[]; largest_flow_changes: ChangeRow[]; flow_change_by_country_mw: Record<string, number> };
};
type Grid = { lines?: GeoJSON.FeatureCollection };

const EXAMPLES = [
  "Zeebrugge substation out of service for 3 days with low wind",
  "Cyber attack trips 3.5 GW of solar inverters in Germany",
  "Doel nuclear plant unavailable for 2 weeks in a cold spell",
  "Storm reduces the Van Eyck line capacity by 40% for 12 hours",
];

function ScenarioLab() {
  const threats = useApi<Threats>("risk/threats");
  const grid = useApi<Grid>("infra/grid", { staleTime: Infinity });
  const [exp, setExp] = useState<Exposure | null>(null);
  const [text, setText] = useState("");
  const [parsed, setParsed] = useState<Parsed | null>(null);
  const [params, setParams] = useState<Params | null>(null);
  const [res, setRes] = useState<SimResult | null>(null);
  const pick = useAction((id: number) => api<Exposure>(`risk/exposure?event_id=${id}&radius_km=25`), []);
  const parse = useAction((t: string) => api<Parsed>("risk/scenario/parse", { body: { text: t } }), []);
  const run = useAction((p: Params) => api<SimResult>("risk/scenario/run", { body: p }), []);
  const located = (threats.data?.threats ?? []).filter((t) => t.lat != null && t.lon != null);

  const doParse = async (t: string) => {
    setText(t);
    const r = await parse.mutateAsync(t);
    setParsed(r);
    setParams(r.params);
    setRes(null);
  };
  const doRun = async (p: Params) => { setParams(p); setRes(await run.mutateAsync(p)); };
  const err = (pick.error || parse.error || run.error) as Error | null;

  const lines: ImpactLine[] = res ? [...res.impact.largest_flow_changes, ...res.impact.new_overloads] : [];
  const points: ImpactPoint[] = [
    ...(exp ? [{ lon: exp.center.lon, lat: exp.center.lat, label: exp.event.title, kind: "event" as const }] : []),
    ...(res?.disruption.lost_substations ?? []).map((s) => ({ lon: s.lon, lat: s.lat, label: `${s.name} out`, kind: "lost" as const })),
  ];

  return (
    <div className="space-y-3">
      <p className="text-[12px] text-muted">From a real or hypothetical event to its effect on the grid: pick an event, describe the disruption, run baseline and risk scenario on the 220-380 kV grid model, and read the impact. Everything here is <b>model output</b> for screening, not an Elia measurement.</p>
      {err ? <p className="text-[12px] text-crit">{err.message}</p> : null}
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="space-y-3">
          <Card title="3 · Pick an event" subtitle="AI-detected threats with a location. Being near an asset does not mean it fails.">
            {located.length ? (
              <div className="max-h-48 space-y-1 overflow-auto text-[12px]">
                {located.slice(0, 15).map((t) => (
                  <button key={t.id} className="block w-full truncate rounded px-1.5 py-1 text-left hover:bg-panel-2" onClick={async () => setExp(await pick.mutateAsync(t.id))}>
                    <StatusBadge s={t.status} /> {t.title}
                  </button>
                ))}
              </div>
            ) : <p className="text-[12px] text-faint">No located threat events yet. Describe a hypothetical event below.</p>}
            {exp && (
              <div className="mt-2 border-t border-line pt-2 text-[12px]">
                <p className="font-medium">{exp.event.title}</p>
                <p className="text-[11px] text-faint">{exp.note}</p>
                <p className="mt-1 text-[11.5px] text-muted">Within {exp.radius_km} km: {exp.substations.length} substations, {exp.lines.length} lines, {exp.plants.length} plants{exp.projects.length ? `, near ${exp.projects.map((p) => p.name).join(", ")}` : ""}.</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {exp.proposals.map((p) => <Button key={p.label} size="sm" variant="ghost" onClick={() => { setParsed(null); setText(p.label); void doRun(p); }}>What if: {p.label}</Button>)}
                </div>
              </div>
            )}
          </Card>
          <Card title="4 · Describe the scenario" subtitle="Plain language. GRIDEYE turns it into simulation parameters and shows why.">
            <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Zeebrugge substation out of service for 3 days with low wind" />
            <div className="mt-1.5 flex flex-wrap gap-1">
              {EXAMPLES.map((x) => <button key={x} className="rounded border border-line px-1.5 py-0.5 text-[10.5px] text-muted hover:border-line-strong" onClick={() => void doParse(x)}>{x}</button>)}
            </div>
            <div className="mt-2 flex gap-2">
              <Button size="sm" onClick={() => void doParse(text)} loading={parse.isPending} disabled={text.trim().length < 3}>Build scenario</Button>
              {params && <Button size="sm" onClick={() => void doRun(params)} loading={run.isPending} disabled={!!parsed?.missing.length}>5 · Run baseline vs risk</Button>}
            </div>
            {parsed && (
              <div className="mt-2 space-y-0.5 border-t border-line pt-2 text-[11.5px]">
                {Object.entries(parsed.params).map(([k, v]) => <p key={k}><span className="text-faint">{k.replace(/_/g, " ")}:</span> <b>{String(v)}</b> <span className="text-faint">({parsed.why[k] ?? ""})</span></p>)}
                {parsed.missing.length > 0 && <p className="text-warn">Missing: {parsed.missing.join(", ")}. Name the asset as it appears on the map, or pick an event above.</p>}
                <Select label="Conditions" value={params?.conditions ?? "normal"} onChange={(c) => params && setParams({ ...params, conditions: c })} options={parsed.conditions_available.map((c) => ({ value: c, label: c.replace(/_/g, " ") }))} />
              </div>
            )}
          </Card>
          {res && <ImpactSummary r={res} />}
        </div>
        <Card title="6 · Impact on the grid" subtitle="Amber = more flow, cyan = less, dashed = out of service, red = over its typical rating. Click a line." bodyClass="p-0">
          <div className="h-[560px]"><ImpactMap grid={grid.data?.lines} lines={lines} points={points} center={exp ? [exp.center.lon, exp.center.lat] : undefined} /></div>
        </Card>
      </div>
      {res && <PypsaConfirm params={res.params} title={text || "Risk scenario"} />}
      {res && <ChangesTable r={res} />}
    </div>
  );
}

function ImpactSummary({ r }: { r: SimResult }) {
  const t = r.generation_trip;
  return (
    <Card title="Result" actions={<OriginBadge o="model" />}>
      <p className="text-[12.5px] font-medium">{r.impact.headline}</p>
      <div className="mt-2 grid grid-cols-2 gap-2">
        <Kpi label="Unserved load" value={r.risk.unserved_mw.toLocaleString()} unit={`MW · ${r.risk.unserved_mwh.toLocaleString()} MWh over ${r.params.duration_hours} h`} tone={r.risk.unserved_mw > 0 ? "crit" : null} definition="Load at substations cut off from the main modelled grid (equal share of national demand per substation), times the duration." />
        <Kpi label="Lines over typical rating" value={`${r.baseline.overloaded_lines} → ${r.risk.overloaded_lines}`} unit="baseline → risk scenario" tone={r.risk.overloaded_lines > r.baseline.overloaded_lines ? "warn" : null} definition="Modelled lines whose |flow| exceeds the typical thermal rating for their voltage level. The base case is a stylised average hour, so some baseline overloads are model artefacts." />
        {t && <Kpi label="Generation lost at once" value={t.mw.toLocaleString()} unit={`MW in ${t.country} vs 3,000 MW reference incident`} tone={t.exceeds_reference_incident ? "crit" : null} definition="Continental Europe sizes its frequency containment reserve for a 3,000 MW reference incident. Above it, frequency stability is at risk; dynamics are not modelled here." />}
        {r.risk.value_of_lost_load.map((v) => (
          <Kpi key={v.country} label={`Value of lost load (${v.country})`} value={`€${(v.eur / 1e6).toLocaleString(undefined, { maximumFractionDigits: 0 })}M`} unit={`${v.unserved_mwh.toLocaleString()} MWh × €${v.voll_eur_mwh.toLocaleString()}/MWh`} tone="crit"
            definition={`${r.risk.value_of_lost_load_note} Source: ${v.source}.`} />
        ))}
        <Kpi label="Islanded substations" value={r.risk.islanded_substations} unit="cut off from the main grid" definition="Modelled buses with no path to the main synchronous network after the disruption." />
      </div>
      <p className="mt-2 text-[11px] text-faint">7 · Next: compare a second contingency (e.g. same event with low wind) and add the cost of delay or disruption from the finance models.</p>
    </Card>
  );
}

function ChangesTable({ r }: { r: SimResult }) {
  return (
    <Card title="Largest flow changes" subtitle={r.definition} bodyClass="p-0">
      <div className="overflow-x-auto">
        <table className="w-full text-[12px]">
          <thead className="text-left text-[11px] text-faint"><tr><th className="px-3 py-1.5">Line</th><th>kV</th><th className="text-right">Baseline MW</th><th className="text-right">Risk MW</th><th className="text-right">Change MW</th><th className="px-3 text-right">Risk loading %</th></tr></thead>
          <tbody>
            {r.impact.largest_flow_changes.map((l) => (
              <tr key={l.id} className="border-t border-line">
                <td className="px-3 py-1">{l.name}{l.out_of_service && <Badge className="ml-1">out</Badge>}</td><td>{l.kv}</td>
                <td className="text-right tabular-nums">{l.base_mw}</td><td className="text-right tabular-nums">{l.risk_mw}</td>
                <td className="text-right tabular-nums">{l.delta_mw > 0 ? "+" : ""}{l.delta_mw}</td>
                <td className={`px-3 text-right tabular-nums ${l.risk_loading_pct > 100 ? "text-crit" : ""}`}>{l.risk_loading_pct}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="grid gap-2 px-3.5 py-2.5 text-[11px] text-faint md:grid-cols-2">
        <div><b className="text-muted">Assumptions</b><ul className="list-disc pl-4">{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></div>
        <div><b className="text-muted">Limitations</b><ul className="list-disc pl-4">{r.limitations.map((a) => <li key={a}>{a}</li>)}</ul></div>
      </div>
    </Card>
  );
}

type PypsaReq = { id: number; status: string; mapping_note: string; dispatch?: string; error: string | null;
  result: { vs_base?: { system_cost_meur: number; co2_kt: number; shed_mwh: number; avg_price: Record<string, number> }; period?: string[]; note?: string } };

function PypsaConfirm({ params, title }: { params: Params; title: string }) {
  const [id, setId] = useState<number | null>(null);
  const [first, setFirst] = useState<PypsaReq | null>(null);
  const queue = useAction((p: Params) => api<PypsaReq>("risk/scenario/pypsa", { body: { ...p, title: title.slice(0, 300) } }), []);
  const q = useApi<PypsaReq>(id ? `risk/scenario/pypsa/${id}` : null, { refetchInterval: (qq) => (["queued", "running"].includes(qq.state.data?.status ?? "queued") ? 15000 : false) });
  const r = q.data ?? first;
  const d = r?.result?.vs_base;
  return (
    <Card title="5b · PyPSA confirmation (zonal market model)" actions={<OriginBadge o="model" />}>
      {!id && (
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          <Button size="sm" onClick={async () => { const x = await queue.mutateAsync(params); setFirst(x); setId(x.id); }} loading={queue.isPending}>Confirm with PyPSA</Button>
          <span className="text-faint">Runs the same disruption through the calibrated PyPSA model of BE, DE, NL, FR and GB over the latest week (a few minutes, on GitHub Actions).</span>
        </div>
      )}
      {queue.error ? <p className="text-[12px] text-warn">{(queue.error as Error).message}</p> : null}
      {r && (
        <div className="space-y-1 text-[12px]">
          <p><Badge tone={r.status === "success" ? "ok" : r.status === "failed" ? "crit" : "blue"}>{r.status}</Badge> <span className="text-faint">{r.dispatch ?? ""}</span></p>
          <p className="text-[11.5px] text-muted">{r.mapping_note}</p>
          {d && (
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
              <Kpi label="System cost change" value={`${d.system_cost_meur > 0 ? "+" : ""}${d.system_cost_meur}`} unit="M EUR over the modelled week" definition="Risk scenario minus base case total generation and load-shedding cost in the zonal PyPSA model (pypsa-zonal-v1)." />
              <Kpi label="Load shed change" value={d.shed_mwh.toLocaleString()} unit="MWh" definition="Extra demand the market model could not serve (valued at VOLL)." />
              <Kpi label="CO2 change" value={d.co2_kt} unit="kt" definition="Emissions of the replacement dispatch, risk minus base." />
              <Kpi label="Belgian price change" value={d.avg_price?.BE ?? "—"} unit="EUR/MWh, weekly average" definition="Average model price in Belgium, risk minus base." />
            </div>
          )}
          {r.result?.note && <p className="text-[10.5px] text-faint">{r.result.note}</p>}
          {r.error && <p className="text-[11.5px] text-crit">{r.error}</p>}
        </div>
      )}
    </Card>
  );
}
