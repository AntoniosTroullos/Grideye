"use client";

import dynamic from "next/dynamic";
import { DataValidation } from "@/components/data-validation";
import { useEffect, useMemo, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Pause, Play } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { C } from "@/components/charts";
import { Badge, Card, Empty, OriginBadge, Page, Q, Tabs } from "@/components/ui";
import { colorFor, RAMP, type LinkInfo, type MapHour, type Metric, type ZoneInfo } from "@/components/sim-map";

const SimMap = dynamic(() => import("@/components/sim-map").then((m) => m.SimMap), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-[12px] text-faint">Loading map…</div> });

type ZoneHour = {
  production: Record<string, number>; generation_mw: number | null; ci: number | null; ci_production: number | null; renewable_pct: number | null; low_carbon_pct: number | null;
  load_mw: number | null; price: number | null; flows: Record<string, number>; imports_mw?: number; exports_mw?: number; imports_assumed_mw: number; partial: boolean;
  tso?: Record<string, number>;
};
type Frame = { t: string; zones: Record<string, ZoneHour>; flows: Record<string, number> };
type Live = {
  available: boolean; version: string; data_origin: string; zones: Record<string, { label: string; lat: number; lon: number; sources: string[] }>;
  links: LinkInfo[]; factors: Record<string, { g_per_kwh: number; source: string }>; method: string; attribution: string[]; license_notes: string[];
  notes: Record<string, string>; hours: string[]; frames: Frame[]; default_index: number | null; last_observed_at: string | null; stale: boolean;
  tso_check: null | { zone: string; hours: number; ours_avg: number; elia_avg: number; mae: number; definition: string };
};

const FUEL: Record<string, { label: string; color: string }> = {
  nuclear: { label: "Nuclear", color: "#a78bfa" }, wind: { label: "Wind", color: "#22d3ee" }, wind_onshore: { label: "Wind onshore", color: "#22d3ee" },
  wind_offshore: { label: "Wind offshore", color: "#0e7490" }, solar: { label: "Solar", color: "#facc15" }, hydro: { label: "Hydro", color: "#3b82f6" },
  biomass: { label: "Biomass", color: "#65a30d" }, geothermal: { label: "Geothermal", color: "#b45309" }, gas: { label: "Gas", color: "#f59e0b" },
  coal: { label: "Coal & lignite", color: "#78716c" }, oil: { label: "Oil", color: "#57534e" }, other: { label: "Other", color: "#64748b" },
  storage_discharge: { label: "Storage (discharge)", color: "#c084fc" },
};
const NAMES: Record<string, string> = { AT: "Austria", CH: "Switzerland", CZ: "Czechia", DK: "Denmark", ES: "Spain", IE: "Ireland", IT: "Italy", LU: "Luxembourg", NO: "Norway", PL: "Poland", SE: "Sweden", SI: "Slovenia", HU: "Hungary", SK: "Slovakia" };
const ORDER = ["nuclear", "wind", "wind_offshore", "wind_onshore", "solar", "hydro", "biomass", "geothermal", "gas", "coal", "oil", "other", "storage_discharge"];
const tip = { contentStyle: { background: "#0c1220", border: "1px solid #2a3650", borderRadius: 6, fontSize: 12 }, labelStyle: { color: "#8f9bb0" }, itemStyle: { color: "#e5eaf2" } };
const ax = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const;
const hourLabel = (t: string) => { const d = new Date(t); return `${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}, ${String(d.getHours()).padStart(2, "0")}:00`; };
const DEF = {
  ci: "Lifecycle grams of CO2-equivalent per kWh consumed in the zone in this hour: own generation weighted by IPCC AR5 factors, plus physical imports at the exporting zone's intensity (one step).",
  low: "Nuclear plus renewables as a share of the zone's own generation in this hour (storage excluded).",
  ren: "Wind, solar, hydro, biomass and geothermal as a share of the zone's own generation in this hour (storage excluded).",
  price: "Day-ahead price for the hour (ENTSO-E via Energy-Charts). Not available for Great Britain from this source.",
};

export default function LiveGridPage() {
  const q = useApi<Live>("grid/live?hours=48", { refetchInterval: 15 * 60_000 });
  return (
    <Page title="Live Grid" subtitle="Where electricity comes from, how clean it is and where it flows, hour by hour, for Belgium and its neighbours. Observed data only.">
      <Q q={q} rows={8}>
        {(d) => !d.available || d.default_index == null ? (
          <Card><Empty>No grid data stored yet. It arrives with the hourly public refresh (Energy-Charts for BE, NL, DE, FR and Elexon for GB).</Empty></Card>
        ) : <Grid d={d} />}
      </Q>
    </Page>
  );
}

function Grid({ d }: { d: Live }) {
  const [metric, setMetric] = useState<Metric>("carbon");
  const [zone, setZone] = useState("BE");
  const [i, setI] = useState(d.default_index ?? d.frames.length - 1);
  const [playing, setPlaying] = useState(false);
  const n = d.frames.length;
  const frame = d.frames[Math.min(i, n - 1)];

  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => setI((x) => (x + 1) % n), 400);
    return () => clearInterval(id);
  }, [playing, n]);

  const zones = useMemo(() => Object.fromEntries(Object.entries(d.zones).map(([z, v]) => [z, { label: v.label, lat: v.lat, lon: v.lon, modelled: true } satisfies ZoneInfo])), [d.zones]);
  const mapHour: MapHour = {
    values: Object.fromEntries(Object.keys(d.zones).map((z) => [z, metric === "carbon" ? frame.zones[z]?.ci ?? null : frame.zones[z]?.price ?? null])),
    flows: frame.flows, capacity: Object.fromEntries(d.links.map((l) => [l.key, l.capacity_mw])),
  };
  const ranked = Object.keys(d.zones).map((z) => ({ z, v: frame.zones[z]?.ci ?? null })).sort((a, b) => (a.v ?? 1e9) - (b.v ?? 1e9));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-faint">
        <OriginBadge o="live" />
        {d.stale && <Badge tone="warn" title="The newest observation is more than 6 hours old.">stale</Badge>}
        <span>Latest observation {ago(d.last_observed_at)} · carbon method {d.version} · sources: ENTSO-E Transparency Platform via Energy-Charts (BE, NL, DE, FR), Elexon BMRS (GB)</span>
      </div>

      <div className="grid gap-4 xl:grid-cols-[220px_minmax(0,1fr)_360px]">
        <Card title="Cleanest first" subtitle={hourLabel(frame.t)} bodyClass="p-0">
          <ul>
            {ranked.map(({ z, v }, k) => (
              <li key={z}>
                <button onClick={() => setZone(z)} className={`flex w-full items-center gap-2.5 border-b border-line px-3.5 py-2 text-left last:border-0 hover:bg-panel-2/60 ${z === zone ? "bg-panel-2" : ""}`}>
                  <span className="w-3 text-[11px] tabular-nums text-faint">{k + 1}</span>
                  <span className="h-3.5 w-3.5 shrink-0 rounded-sm" style={{ background: colorFor("carbon", v) }} />
                  <span className="flex-1 text-[12.5px]">{d.zones[z].label}</span>
                  <span className="text-[12px] tabular-nums text-muted">{v == null ? "n/a" : v}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="px-3.5 py-2 text-[10.5px] text-faint">gCO2eq/kWh consumed, lifecycle</p>
        </Card>

        <Card bodyClass="p-0" title="Map" actions={<Tabs value={metric} onChange={setMetric} tabs={[{ value: "carbon", label: "Carbon intensity" }, { value: "price", label: "Price" }]} />}>
          <div className="relative h-[480px]">
            <SimMap zones={zones} links={d.links} hour={mapHour} metric={metric} selected={zone} onSelect={setZone} />
            <Scale metric={metric} />
          </div>
          <div className="flex items-center gap-3 border-t border-line px-3.5 py-2.5">
            <button aria-label={playing ? "Pause" : "Play"} onClick={() => setPlaying(!playing)} className="rounded-md border border-line p-1.5 text-muted hover:text-fg">{playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}</button>
            <input type="range" min={0} max={n - 1} value={i} onChange={(e) => { setPlaying(false); setI(Number(e.target.value)); }} className="flex-1 accent-[#8b7cf6]" aria-label="Hour" />
            <span className="w-28 text-right text-[12px] tabular-nums text-muted">{hourLabel(frame.t)}</span>
          </div>
        </Card>

        <ZonePanel d={d} z={zone} frame={frame} />
      </div>

      <Card title={`${d.zones[zone].label}: last ${n} hours`} subtitle="Stacked: own generation by source (GW). White line: carbon intensity of consumption (gCO2eq/kWh); dashed green: Elia's published figure, where available.">
        <History d={d} z={zone} at={frame.t} />
      </Card>

      <GridContext zone={zone} label={d.zones[zone].label} />

      <Outages zone={zone} label={d.zones[zone].label} />
      <DataValidation />

      <Card title="Method and sources">
        <div className="grid gap-4 text-[12px] text-muted lg:grid-cols-2">
          <div className="space-y-2">
            <p className="whitespace-pre-line">{d.method}</p>
            <p>Flow arrows are physical cross-border flows reported by the transmission system operators; arrow width shows the flow against the line&apos;s indicative capacity.</p>
            {Object.entries(d.notes).map(([z, t]) => <p key={z}><b className="text-fg">{z}:</b> {t}</p>)}
          </div>
          <div>
            <table className="w-full text-[11.5px]">
              <thead><tr className="text-left text-faint"><th className="py-1 font-normal">Source</th><th className="font-normal">gCO2eq/kWh</th><th className="font-normal">Reference</th></tr></thead>
              <tbody>
                {Object.entries(d.factors).filter(([g]) => g !== "wind_onshore").map(([g, f]) => (
                  <tr key={g} className="border-t border-line"><td className="py-1">{FUEL[g]?.label ?? g}</td><td className="tabular-nums">{f.g_per_kwh}</td><td>{f.source === "assumption" ? <Badge tone="warn">assumption</Badge> : f.source}</td></tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-[11px] text-faint">{d.attribution.join(" · ")}{d.license_notes.length ? ` · Prices: ${d.license_notes.join(" · ")}` : ""}</p>
          </div>
        </div>
      </Card>
    </div>
  );
}

type Ctx = {
  zone: string; now: string; points: Record<string, string>; weather: Record<string, number | string | null>[];
  congestion: { t: string; binding_cnecs?: number | null; binding_cnecs_elia?: number | null; max_shadow_price?: number | null; min_net_pos?: number | null; max_net_pos?: number | null }[];
  gas: { t: string; entry?: number | null; exit?: number | null; lng_zeebrugge?: number | null }[];
  feeds: { key: string; label: string; configured: boolean; last_status: string | null; last_at: string | null; error: string | null }[];
  attribution: string[]; definitions: Record<string, string>;
};
const tick = (t: string) => { const d = new Date(t); return `${d.toLocaleDateString(undefined, { weekday: "short" })} ${String(d.getHours()).padStart(2, "0")}h`; };

function GridContext({ zone, label }: { zone: string; label: string }) {
  const q = useApi<Ctx>(`grid/context?zone=${zone}`, { refetchInterval: 30 * 60_000 });
  return (
    <Card title={`What drives the grid: ${label}`} subtitle="Weather forecast for this zone, and for Belgium the flow-based congestion on the Core market and gas flows. Forecasts are labelled; observed values are not.">
      <Q q={q} rows={4}>
        {(c) => {
          const pts = Object.keys(c.points);
          const feedNote = c.feeds.filter((f) => f.last_status && f.last_status !== "success").map((f) => `${f.label}: last fetch ${f.last_status}`).join(" · ");
          return (
            <div className="space-y-4">
              <div className="grid gap-4 lg:grid-cols-2">
                <div>
                  <p className="mb-1 flex items-center gap-2 text-[11.5px] text-muted">Wind at 100 m and solar radiation, last 24 h and next 4 days <Badge tone="blue" title="Open-Meteo forecast; hours before now are the model's recent values, not measurements.">forecast</Badge></p>
                  {c.weather.length ? (
                    <div className="h-[190px]">
                      <ResponsiveContainer>
                        <ComposedChart data={c.weather} margin={{ top: 6, right: 8, bottom: 0, left: -8 }}>
                          <CartesianGrid stroke={C.grid} vertical={false} />
                          <XAxis dataKey="t" tickFormatter={tick} {...ax} minTickGap={40} />
                          <YAxis yAxisId="w" {...ax} width={40} unit="" />
                          <YAxis yAxisId="s" orientation="right" {...ax} width={40} />
                          <Tooltip {...tip} labelFormatter={(t) => hourLabel(String(t))} />
                          <Area yAxisId="s" dataKey={`${pts[0]}.solar_radiation`} name={`Solar radiation, ${c.points[pts[0]]} (W/m²)`} stroke="#facc15" fill="#facc15" fillOpacity={0.18} />
                          {pts.map((p, k) => <Line key={p} yAxisId="w" dataKey={`${p}.wind100`} name={`Wind, ${c.points[p]} (km/h)`} stroke={k ? "#0e7490" : "#22d3ee"} dot={false} strokeWidth={1.6} />)}
                          <ReferenceLine yAxisId="w" x={c.weather.reduce((best, r) => (Math.abs(+new Date(String(r.t)) - +new Date(c.now)) < Math.abs(+new Date(String(best)) - +new Date(c.now)) ? String(r.t) : best), String(c.weather[0].t))} stroke="#8f9bb0" strokeDasharray="3 3" label={{ value: "now", fill: "#8f9bb0", fontSize: 10, position: "top" }} />
                        </ComposedChart>
                      </ResponsiveContainer>
                    </div>
                  ) : <Empty>No weather forecast stored yet for {label}. It is fetched every 3 hours.</Empty>}
                </div>
                <div>
                  <p className="mb-1 text-[11.5px] text-muted" title={c.definitions.binding_cnecs}>Binding Core flow-based constraints per hour (Elia elements in green)</p>
                  {zone === "BE" && c.congestion.length ? (
                    <div className="h-[190px]">
                      <ResponsiveContainer>
                        <ComposedChart data={c.congestion} margin={{ top: 6, right: 8, bottom: 0, left: -8 }}>
                          <CartesianGrid stroke={C.grid} vertical={false} />
                          <XAxis dataKey="t" tickFormatter={tick} {...ax} minTickGap={40} />
                          <YAxis {...ax} width={30} allowDecimals={false} />
                          <YAxis yAxisId="sp" orientation="right" {...ax} width={44} />
                          <Tooltip {...tip} labelFormatter={(t) => hourLabel(String(t))} />
                          <Area dataKey="binding_cnecs" name="Binding constraints, all Core TSOs" stroke="#8b7cf6" fill="#8b7cf6" fillOpacity={0.2} />
                          <Area dataKey="binding_cnecs_elia" name="of which Elia" stroke="#59b36b" fill="#59b36b" fillOpacity={0.35} />
                          <Line yAxisId="sp" dataKey="max_shadow_price" name="Highest shadow price (EUR/MW)" stroke="#f59e0b" dot={false} strokeWidth={1.4} />
                        </ComposedChart>
                      </ResponsiveContainer>
                    </div>
                  ) : <Empty>{zone === "BE" ? "No Core flow-based data stored yet. It is fetched from JAO every 6 hours." : "Flow-based congestion is shown for Belgium."}</Empty>}
                </div>
              </div>
              {zone === "BE" && (
                <div>
                  <p className="mb-1 text-[11.5px] text-muted" title={c.definitions.gas}>Gas in and out of Belgium per gas day (GWh/d)</p>
                  {c.gas.length ? (
                    <div className="flex flex-wrap gap-2">
                      {c.gas.slice(-7).map((g) => (
                        <div key={g.t} className="min-w-[110px] rounded-md border border-line px-2.5 py-1.5 text-[11px]">
                          <p className="text-faint">{new Date(g.t).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</p>
                          <p className="tabular-nums"><span className="text-faint">in</span> <b>{g.entry?.toLocaleString() ?? "n/a"}</b> <span className="text-faint">out</span> <b>{g.exit?.toLocaleString() ?? "n/a"}</b></p>
                          {g.lng_zeebrugge != null && <p className="tabular-nums text-faint">LNG Zeebrugge {g.lng_zeebrugge.toLocaleString()}</p>}
                        </div>
                      ))}
                    </div>
                  ) : <Empty>No gas flows stored yet. They are fetched from ENTSOG twice a day.</Empty>}
                </div>
              )}
              <p className="text-[10.5px] text-faint">{c.attribution.join(" · ")}{feedNote ? ` · ${feedNote}` : ""}</p>
            </div>
          );
        }}
      </Q>
    </Card>
  );
}

type OutageRow = {
  key: string; kind: string; type: "planned" | "forced" | "other"; zone: string | null; zone_to: string | null; asset: string; technology: string | null; fuel: string | null;
  nominal_mw: number | null; min_available_mw: number | null; unavailable_now_mw: number | null; start: string; end: string; ongoing: boolean; reason: string | null;
};
type OutageZone = { unavailable_mw: number; forced_mw: number; planned_mw: number; units: number; units_without_nominal: number; by_fuel: Record<string, number> };
type OutageData = {
  version: string; configured: boolean; available: boolean; attribution: string; license_note: string; method: string[];
  last_run: null | { status: string; at: string | null; outages: number; error: string | null };
  zones: Record<string, OutageZone>; ongoing: OutageRow[]; upcoming: OutageRow[]; interconnectors: OutageRow[];
  definitions?: Record<string, string>;
};
const ZONE_NAMES: Record<string, string> = { BE: "Belgium", NL: "Netherlands", DE: "Germany", FR: "France", GB: "Great Britain" };
const when = (t: string) => { const d = new Date(t); return `${d.toLocaleDateString(undefined, { day: "numeric", month: "short" })} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
const TypeBadge = ({ t }: { t: string }) => t === "forced" ? <Badge tone="warn" title="Unplanned outage (ENTSO-E business type A54).">forced</Badge> : t === "planned" ? <Badge title="Planned maintenance (ENTSO-E business type A53).">planned</Badge> : <Badge>{t}</Badge>;

function Outages({ zone, label }: { zone: string; label: string }) {
  const q = useApi<OutageData>("grid/outages", { refetchInterval: 15 * 60_000 });
  return (
    <Card title="Outages: power plants and interconnectors" subtitle="Planned maintenance and forced (unplanned) outages reported to the ENTSO-E Transparency Platform, ongoing and in the next 7 days.">
      <Q q={q} rows={4}>
        {(o) => !o.configured ? (
          <Empty>Outage data is not connected yet. It needs a free ENTSO-E Transparency Platform API token (set as ENTSOE_API_TOKEN on the API). No outages are shown until real ones are fetched.</Empty>
        ) : !o.available ? (
          <Empty>{o.last_run?.status === "failed" || o.last_run?.status === "not_configured" ? `The last outage fetch did not succeed: ${o.last_run.error ?? o.last_run.status}.` : "No active outages reported for the next 7 days, or the first fetch has not run yet (every 3 hours)."}</Empty>
        ) : <OutageBody o={o} zone={zone} label={label} />}
      </Q>
    </Card>
  );
}

function OutageBody({ o, zone, label }: { o: OutageData; zone: string; label: string }) {
  const z = o.zones[zone];
  const mine = (r: OutageRow) => r.zone === zone || r.zone_to === zone;
  const ongoing = o.ongoing.filter(mine);
  const upcoming = o.upcoming.filter(mine).slice(0, 12);
  const links = o.interconnectors;
  const table = (rows: OutageRow[], now: boolean) => (
    <table className="w-full text-[11.5px]">
      <thead><tr className="text-left text-faint"><th className="py-1 font-normal">Unit</th><th className="font-normal">Type</th><th className="text-right font-normal">{now ? "Out now (MW)" : "Nominal (MW)"}</th><th className="pl-3 font-normal">{now ? "Until" : "From – until"}</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="border-t border-line" title={r.reason ?? undefined}>
            <td className="py-1"><span className="text-fg">{r.asset}</span>{r.technology && <span className="text-faint"> · {r.technology}</span>}</td>
            <td><TypeBadge t={r.type} /></td>
            <td className="text-right tabular-nums">{(now ? r.unavailable_now_mw : r.nominal_mw)?.toLocaleString() ?? "n/a"}</td>
            <td className="pl-3 tabular-nums text-muted">{now ? when(r.end) : `${when(r.start)} – ${when(r.end)}`}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {Object.entries(o.zones).map(([k, v]) => (
          <div key={k} className={`rounded-md border px-3 py-2 ${k === zone ? "border-accent" : "border-line"}`} title={o.definitions?.unavailable_mw}>
            <p className="text-[11px] text-faint">{ZONE_NAMES[k] ?? k}: out of service now</p>
            <p className="text-[18px] font-semibold tabular-nums">{v.unavailable_mw.toLocaleString()} <span className="text-[11px] font-normal text-faint">MW</span></p>
            <p className="text-[10.5px] text-muted" title={`${o.definitions?.forced_mw ?? ""} ${o.definitions?.planned_mw ?? ""}`}>{v.forced_mw.toLocaleString()} forced · {v.planned_mw.toLocaleString()} planned · {v.units} units</p>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <p className="mb-1 text-[11.5px] text-muted">{label}: out of service now {z && Object.keys(z.by_fuel).length > 0 && <span className="text-faint">({Object.entries(z.by_fuel).map(([f, mw]) => `${FUEL[f]?.label ?? f} ${mw.toLocaleString()} MW`).join(", ")})</span>}</p>
          {ongoing.length ? table(ongoing.slice(0, 15), true) : <p className="text-[11.5px] text-faint">No ongoing outages reported for {label}.</p>}
        </div>
        <div>
          <p className="mb-1 text-[11.5px] text-muted">{label}: starting in the next 7 days</p>
          {upcoming.length ? table(upcoming, false) : <p className="text-[11.5px] text-faint">None reported.</p>}
        </div>
      </div>
      <div>
        <p className="mb-1 text-[11.5px] text-muted">Belgian interconnectors</p>
        {links.length ? (
          <ul className="space-y-1 text-[11.5px]">
            {links.map((r) => (
              <li key={r.key} className="flex flex-wrap items-center gap-2" title={r.reason ?? undefined}>
                <TypeBadge t={r.type} /><span className="text-fg">{r.asset}</span>
                <span className="text-faint">{ZONE_NAMES[r.zone ?? ""] ?? r.zone} → {ZONE_NAMES[r.zone_to ?? ""] ?? r.zone_to}</span>
                {r.min_available_mw != null && <span className="text-muted">{r.min_available_mw.toLocaleString()} MW still available</span>}
                <span className="tabular-nums text-muted">{r.ongoing ? `until ${when(r.end)}` : `${when(r.start)} – ${when(r.end)}`}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-[11.5px] text-faint">No interconnector outages reported on Belgium&apos;s borders.</p>}
      </div>
      <div className="space-y-1 text-[10.5px] text-faint">
        {o.method.map((m) => <p key={m}>{m}</p>)}
        <p>{o.attribution} · {o.license_note} · method {o.version}{o.last_run?.at ? ` · fetched ${ago(o.last_run.at)}` : ""}</p>
      </div>
    </div>
  );
}

function Scale({ metric }: { metric: Metric }) {
  const r = RAMP[metric];
  const max = r.stops[r.stops.length - 1][0];
  const label = metric === "carbon" ? "Carbon intensity (gCO2eq/kWh)" : "Day-ahead price (EUR/MWh)";
  return (
    <div className="pointer-events-none absolute left-3 top-3 rounded-md border border-line bg-panel/90 px-2.5 py-1.5 text-[10.5px] text-muted">
      <div className="mb-1">{label}</div>
      <div className="h-2 w-52 rounded-sm" style={{ background: `linear-gradient(90deg, ${r.stops.map(([v, c]) => `${c} ${(v / max) * 100}%`).join(", ")})` }} />
      <div className="mt-0.5 flex w-52 justify-between tabular-nums"><span>{r.stops[0][0]}</span><span>{r.stops[Math.floor(r.stops.length / 2)][0]}</span><span>{max}+</span></div>
    </div>
  );
}

function Ring({ value, label, color, definition, unit }: { value: number | null; label: string; color: string; definition: string; unit?: string }) {
  return (
    <div className="flex flex-col items-center gap-1.5" title={definition}>
      <div className="flex h-[72px] w-[72px] flex-col items-center justify-center rounded-full border-[5px]" style={{ borderColor: color }}>
        <span className="text-[19px] font-semibold tabular-nums leading-none">{value == null ? "n/a" : Math.round(value)}</span>
        {unit && <span className="mt-0.5 text-[9.5px] text-faint">{unit}</span>}
      </div>
      <span className="text-[11px] text-muted">{label}</span>
    </div>
  );
}

function ZonePanel({ d, z, frame }: { d: Live; z: string; frame: Frame }) {
  const h = frame.zones[z];
  if (!h) return <Card title={d.zones[z].label}><Empty>No data for this hour.</Empty></Card>;
  const rows = [
    ...ORDER.filter((g) => h.production[g]).map((g) => ({ key: g, label: FUEL[g]?.label ?? g, mw: h.production[g], color: FUEL[g]?.color ?? "#64748b" })),
    ...Object.entries(h.flows).map(([nb, mw]) => ({ key: `f-${nb}`, label: `${mw >= 0 ? "Import from" : "Export to"} ${d.zones[nb]?.label ?? NAMES[nb] ?? nb}`, mw, color: mw >= 0 ? "#94a3b8" : "#475569" })),
  ];
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.mw)));
  const neg = rows.some((r) => r.mw < 0);
  const zero = neg ? 30 : 0; // percent of width left of the zero line
  return (
    <Card title={<span>{d.zones[z].label} {h.partial && <Badge tone="warn" title="Some sources had not reported for this hour yet; figures may change.">partial hour</Badge>}</span>} subtitle={`${hourLabel(frame.t)} · ${d.zones[z].sources.join(", ")}`}>
      <div className="flex justify-around pb-3">
        <Ring value={h.ci} label="Carbon intensity" unit="g/kWh" color={colorFor("carbon", h.ci)} definition={DEF.ci} />
        <Ring value={h.low_carbon_pct} label="Low-carbon" unit="%" color="#59b36b" definition={DEF.low} />
        <Ring value={h.renewable_pct} label="Renewable" unit="%" color="#22d3ee" definition={DEF.ren} />
      </div>
      <div className="mb-3 flex justify-between border-y border-line py-2 text-[11.5px] text-muted">
        <span title={DEF.price}>Price <b className="tabular-nums text-fg">{h.price == null ? "n/a" : `${h.price.toFixed(1)} EUR/MWh`}</b></span>
        <span title="Mean load in the hour as reported to ENTSO-E.">Load <b className="tabular-nums text-fg">{h.load_mw == null ? "n/a" : `${(h.load_mw / 1000).toFixed(1)} GW`}</b></span>
      </div>
      <p className="mb-1.5 text-[11px] text-faint">Electricity production and cross-border flows (MW, hourly mean)</p>
      <ul className="space-y-1">
        {rows.map((r) => {
          const w = (Math.abs(r.mw) / max) * (r.mw >= 0 ? 100 - zero : zero);
          return (
            <li key={r.key} className="grid grid-cols-[118px_1fr_56px] items-center gap-2 text-[11.5px]">
              <span className="truncate text-muted" title={r.label}>{r.label}</span>
              <span className="relative h-3">
                {neg && <span className="absolute inset-y-[-2px] w-px bg-line" style={{ left: `${zero}%` }} />}
                <span className="absolute inset-y-0 rounded-sm" style={{ background: r.color, width: `${w}%`, left: `${r.mw >= 0 ? zero : zero - w}%` }} />
              </span>
              <span className="text-right tabular-nums text-fg">{r.mw.toLocaleString()}</span>
            </li>
          );
        })}
      </ul>
      {h.tso && <TsoFigures t={h.tso} check={z === d.tso_check?.zone ? d.tso_check : null} />}
      {h.imports_assumed_mw > 0 && <p className="mt-2 text-[10.5px] text-faint">{h.imports_assumed_mw.toLocaleString()} MW of imports come from zones outside the map and are counted at {d.zones[z].label}&apos;s own intensity.</p>}
      {d.notes[z] && <p className="mt-2 text-[10.5px] text-faint">{d.notes[z]}</p>}
    </Card>
  );
}

function TsoFigures({ t, check }: { t: Record<string, number>; check: Live["tso_check"] }) {
  const row = (label: string, v: number | undefined, unit: string, sub?: string, def?: string) => v == null ? null : (
    <li className="flex justify-between gap-2" title={def}><span className="text-muted">{label}{sub && <span className="text-faint"> · {sub}</span>}</span><b className="tabular-nums text-fg">{Math.round(v).toLocaleString()} {unit}</b></li>
  );
  const fc = (m?: number, f?: number) => (m != null && f != null ? `forecast ${Math.round(f).toLocaleString()}` : undefined);
  return (
    <div className="mt-3 rounded-md border border-line p-2.5">
      <p className="mb-1.5 text-[11px] text-faint">Elia&apos;s own figures for this hour (Elia Open Data)</p>
      <ul className="space-y-1 text-[11.5px]">
        {row("CO2 intensity, consumption", t["co2.consumption"], "g/kWh", t["co2.production"] != null ? `production ${Math.round(t["co2.production"])}` : undefined, "Elia's published consumption-based CO2 intensity (dataset ods192).")}
        {row("Wind output", t["wind.measured"], "MW", fc(t["wind.measured"], t["wind.dayahead"]), "Measured wind output, all Belgian regions; day-ahead forecast alongside (ods086).")}
        {row("Solar output", t["solar.measured"], "MW", fc(t["solar.measured"], t["solar.dayahead"]), "Estimated PV output for Belgium; day-ahead forecast alongside (ods210).")}
        {row("Total load", t["load.measured"], "MW", fc(t["load.measured"], t["load.dayahead"]), "Measured total load on the Belgian grid; day-ahead forecast alongside (ods002).")}
        {row("Imbalance price", t["imbalance.price"], "EUR/MWh", undefined, "Hourly mean of Elia's quarter-hour imbalance prices (ods134 / ods162).")}
      </ul>
      {check && <p className="mt-2 text-[10.5px] text-faint" title={check.definition}>Over the last {check.hours} complete hours this page averaged {check.ours_avg} g/kWh for Belgium against Elia&apos;s {check.elia_avg} g/kWh (mean difference {check.mae} g/kWh). Elia uses its own factors and full flow tracing.</p>}
    </div>
  );
}

function History({ d, z, at }: { d: Live; z: string; at: string }) {
  const groups = ORDER.filter((g) => d.frames.some((f) => f.zones[z]?.production[g]));
  const hasTso = d.frames.some((f) => f.zones[z]?.tso?.["co2.consumption"] != null);
  const data = d.frames.map((f) => ({ t: f.t, ci: f.zones[z]?.ci ?? null, tso: f.zones[z]?.tso?.["co2.consumption"] ?? null, ...Object.fromEntries(groups.map((g) => [g, (f.zones[z]?.production[g] ?? 0) / 1000])) }));
  return (
    <ResponsiveContainer width="100%" height={280}>
      <ComposedChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: -10 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="t" {...ax} tickFormatter={hourLabel} minTickGap={60} />
        <YAxis yAxisId="gw" {...ax} unit=" GW" />
        <YAxis yAxisId="ci" orientation="right" {...ax} unit=" g" />
        <Tooltip {...tip} labelFormatter={(t) => hourLabel(String(t))} formatter={(v, k) => [k === "ci" || k === "tso" ? `${v} gCO2eq/kWh` : `${Number(v).toFixed(2)} GW`, k === "ci" ? "Carbon intensity (this page)" : k === "tso" ? "Carbon intensity (Elia, published)" : FUEL[String(k)]?.label ?? String(k)]} />
        {groups.map((g) => <Area key={g} yAxisId="gw" type="monotone" dataKey={g} stackId="g" stroke="none" fill={FUEL[g]?.color ?? "#64748b"} fillOpacity={0.85} isAnimationActive={false} />)}
        <Line yAxisId="ci" type="monotone" dataKey="ci" stroke="#e5eaf2" dot={false} strokeWidth={1.6} isAnimationActive={false} connectNulls />
        {hasTso && <Line yAxisId="ci" type="monotone" dataKey="tso" stroke="#59b36b" strokeDasharray="4 3" dot={false} strokeWidth={1.4} isAnimationActive={false} connectNulls />}
        <ReferenceLine yAxisId="gw" x={at} stroke="#e5eaf2" strokeOpacity={0.5} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
