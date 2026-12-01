"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Pause, Play } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { C } from "@/components/charts";
import { Badge, Card, Empty, Kpi, OriginBadge, Page, Q, Tabs } from "@/components/ui";
import { colorFor, RAMP, type LinkInfo, type MapHour, type Metric, type ZoneInfo } from "@/components/sim-map";

const SimMap = dynamic(() => import("@/components/sim-map").then((m) => m.SimMap), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-[12px] text-faint">Loading map…</div> });

type ZoneSum = { avg_price: number; max_price: number; min_price: number; load_gwh: number; generation_gwh: number; net_imports_gwh: number; renewable_share: number | null; shed_mwh: number; co2_kt: number; mix_gwh: Record<string, number> };
type Validation = { mae_eur_mwh: number; correlation: number | null; observed_avg: number; model_avg: number; hours: number; observed: (number | null)[] };
type Summary = {
  zones: Record<string, ZoneSum>; links: Record<string, { capacity_mw: number; avg_flow_mw: number; congested_hours: number }>; system_cost_meur: number; co2_kt: number; shed_mwh: number; hours: number;
  validation?: Record<string, Validation>; vs_base?: { system_cost_meur: number; co2_kt: number; shed_mwh: number; avg_price: Record<string, number> };
};
type Scenario = { id: number; key: string; title: string; kind: string; description: string; changes: Record<string, unknown>[]; summary: Summary;
  trigger: null | { event_id: number; title: string; priority: string; status: string; data_origin: string; rule: string; rules_version: string } };
type Inputs = {
  period: [string, string]; hours: number; zones: Record<string, ZoneInfo>; links: LinkInfo[]; fleet: Record<string, Record<string, { wri_mw: number; model_mw: number; reason: string }>>;
  marginal_cost_eur_mwh: Record<string, number>; emissions_t_per_mwh: Record<string, number>; voll_eur_mwh: number; gb_price_eur_mwh: number; assumptions: string; notes: string[];
  sources: { name: string; use: string }[]; news_rules: string; events_considered: number;
};
type Latest = { run: null | { id: number; model_version: string; finished_at: string; runner: string; period_start: string; period_end: string }; inputs: Inputs | null; scenarios: Scenario[] };
type Hourly = { t: string[]; price: Record<string, number[]>; load: Record<string, number[]>; dispatch: Record<string, Record<string, number[]>>; flow: Record<string, number[]>; shed: Record<string, number[]> };

const FUEL: Record<string, { label: string; color: string }> = {
  nuclear: { label: "Nuclear", color: "#a78bfa" }, coal: { label: "Coal & lignite", color: "#78716c" }, gas: { label: "Gas", color: "#f59e0b" }, oil: { label: "Oil", color: "#57534e" },
  biomass: { label: "Biomass", color: "#65a30d" }, hydro: { label: "Hydro", color: "#3b82f6" }, other: { label: "Other", color: "#64748b" },
  wind_onshore: { label: "Wind onshore", color: "#22d3ee" }, wind_offshore: { label: "Wind offshore", color: "#0e7490" }, solar: { label: "Solar", color: "#facc15" },
};
const ORDER = ["nuclear", "hydro", "biomass", "other", "wind_offshore", "wind_onshore", "solar", "coal", "gas", "oil"];
const KIND_TONE: Record<string, "neutral" | "blue" | "warn"> = { base: "neutral", standard: "blue", news: "warn" };
const tip = { contentStyle: { background: "#0c1220", border: "1px solid #2a3650", borderRadius: 6, fontSize: 12 }, labelStyle: { color: "#8f9bb0" }, itemStyle: { color: "#e5eaf2" } };
const ax = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const;
const hourLabel = (t: string) => { const d = new Date(t); return `${d.toLocaleDateString(undefined, { weekday: "short", day: "2-digit" })} ${String(d.getHours()).padStart(2, "0")}h`; };
const signed = (v: number, d = 1) => `${v > 0 ? "+" : ""}${v.toFixed(d)}`;

export default function SimulationPage() {
  const latest = useApi<Latest>("sim/latest");
  return (
    <Page title="Market Simulation" subtitle="PyPSA dispatch model of Belgium and its neighbours, run on this week's live data and on scenarios drawn from the news.">
      <Q q={latest} rows={8}>
        {(d) => !d.run || !d.inputs || !d.scenarios.length ? (
          <Card><Empty>No simulation run yet. Runs happen daily in GitHub Actions (workflow &quot;Market simulation (PyPSA)&quot;) once the repository secret GRIDEYE_DATABASE_URL is set; they can also be started by hand from the Actions tab.</Empty></Card>
        ) : <Simulation d={d as Required<Latest> & { run: NonNullable<Latest["run"]>; inputs: Inputs }} />}
      </Q>
    </Page>
  );
}

function Simulation({ d }: { d: { run: NonNullable<Latest["run"]>; inputs: Inputs; scenarios: Scenario[] } }) {
  const [sid, setSid] = useState(d.scenarios[0].id);
  const [metric, setMetric] = useState<Metric>("price");
  const [zone, setZone] = useState("BE");
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const sc = d.scenarios.find((s) => s.id === sid) ?? d.scenarios[0];
  const base = d.scenarios.find((s) => s.kind === "base") ?? d.scenarios[0];
  const hq = useApi<{ hourly: Hourly }>(`sim/scenarios/${sc.id}`, { staleTime: Infinity });
  const bq = useApi<{ hourly: Hourly }>(`sim/scenarios/${base.id}`, { staleTime: Infinity });
  const h = hq.data?.hourly;
  const n = h?.t.length ?? 0;

  useEffect(() => {
    if (!playing || !n) return;
    const id = setInterval(() => setHour((x) => (x + 1) % n), 350);
    return () => clearInterval(id);
  }, [playing, n]);

  const carbon = useMemo(() => (h ? carbonIntensity(h, d.inputs.emissions_t_per_mwh) : {}), [h, d.inputs.emissions_t_per_mwh]);
  const capacity = useMemo(() => Object.fromEntries(d.inputs.links.map((l) => [l.key, sc.summary.links[l.key]?.capacity_mw ?? l.capacity_mw])), [d.inputs.links, sc]);
  const mapHour: MapHour | null = h ? {
    values: Object.fromEntries(Object.keys(d.inputs.zones).map((z) => [z, metric === "price" ? h.price[z]?.[hour] ?? null : carbon[z]?.[hour] ?? null])),
    flows: Object.fromEntries(Object.entries(h.flow).map(([k, v]) => [k, v[hour] ?? 0])), capacity,
  } : null;
  const zs = sc.summary.zones[zone];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-faint">
        <OriginBadge o="model" />
        <span>{d.run.model_version} · run {ago(d.run.finished_at)} · {d.inputs.hours} hours from {new Date(d.inputs.period[0]).toLocaleDateString()} to {new Date(d.inputs.period[1]).toLocaleDateString()} · {d.scenarios.length} scenarios · {d.run.runner}</span>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card bodyClass="p-0" title={<span>{sc.title} <Badge tone={KIND_TONE[sc.kind]}>{sc.kind}</Badge></span>}
          actions={<Tabs value={metric} onChange={setMetric} tabs={[{ value: "price", label: "Price" }, { value: "carbon", label: "Carbon" }]} />}>
          <div className="relative h-[460px]">
            <SimMap zones={d.inputs.zones} links={d.inputs.links} hour={mapHour} metric={metric} selected={zone} onSelect={setZone} />
            <Legend2 metric={metric} />
          </div>
          <div className="flex items-center gap-3 border-t border-line px-3.5 py-2.5">
            <button aria-label={playing ? "Pause" : "Play"} onClick={() => setPlaying(!playing)} className="rounded-md border border-line p-1.5 text-muted hover:text-fg">{playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}</button>
            <input type="range" min={0} max={Math.max(0, n - 1)} value={hour} onChange={(e) => { setPlaying(false); setHour(Number(e.target.value)); }} className="flex-1 accent-[#8b7cf6]" aria-label="Hour" />
            <span className="w-28 text-right text-[12px] tabular-nums text-muted">{h ? hourLabel(h.t[hour]) : "…"}</span>
          </div>
        </Card>

        <div className="space-y-4">
          <Card title="Scenarios" subtitle="Click one to show it on the map. Differences are against the base case." bodyClass="p-0">
            <ul>
              {d.scenarios.map((s) => (
                <li key={s.id}>
                  <button onClick={() => setSid(s.id)} className={`w-full border-b border-line px-3.5 py-2 text-left last:border-0 hover:bg-panel-2/60 ${s.id === sc.id ? "bg-panel-2" : ""}`}>
                    <div className="flex items-center gap-1.5"><Badge tone={KIND_TONE[s.kind]}>{s.kind}</Badge><span className="text-[12.5px] font-medium">{s.title}</span></div>
                    <p className="mt-0.5 text-[11.5px] text-muted">{s.description}</p>
                    {s.trigger && <p className="mt-0.5 text-[11px] text-faint">From the news: <Link href={`/events/${s.trigger.event_id}`} onClick={(e) => e.stopPropagation()} className="text-blue hover:underline">{s.trigger.title.slice(0, 90)}</Link> · {s.trigger.status}{s.trigger.status === "unverified" ? " (UNVERIFIED)" : ""} · rule {s.trigger.rule}</p>}
                    {s.summary.vs_base && (
                      <p className="mt-0.5 text-[11px] tabular-nums text-faint">
                        BE price {signed(s.summary.vs_base.avg_price.BE ?? 0)} EUR/MWh · system cost {signed(s.summary.vs_base.system_cost_meur, 1)} M EUR · CO2 {signed(s.summary.vs_base.co2_kt, 0)} kt{s.summary.vs_base.shed_mwh > 0 ? ` · unserved ${num(s.summary.vs_base.shed_mwh)} MWh` : ""}
                      </p>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label={`${zone} average price`} value={zs ? zs.avg_price.toFixed(1) : "n/a"} unit="EUR/MWh" definition="Load-weighted average of the model's hourly marginal price in this zone (shadow price of the power balance). Model output, not a market price." />
        <Kpi label={`${zone} renewable share`} value={zs?.renewable_share ?? "n/a"} unit="%" definition="Wind, solar, hydro and biomass as a share of the zone's modelled generation over the period." />
        <Kpi label={`${zone} net imports`} value={zs ? zs.net_imports_gwh.toFixed(0) : "n/a"} unit="GWh" definition="Load minus modelled generation (positive = net importer) over the period." />
        <Kpi label="System cost" value={sc.summary.system_cost_meur.toFixed(1)} unit="M EUR" definition="Total modelled generation cost (incl. unserved energy at the VOLL) over all zones and hours: the optimizer's objective." />
        <Kpi label="CO2" value={num(sc.summary.co2_kt)} unit="kt" definition="Modelled emissions of coal, gas and oil generation, using the emission factors in the assumptions." />
        <Kpi label="Unserved energy" value={num(sc.summary.shed_mwh)} unit="MWh" definition={`Load the model could not serve with available plants and imports, priced at ${d.inputs.voll_eur_mwh} EUR/MWh. Non-zero means the scenario is tight.`} tone={sc.summary.shed_mwh > 0 ? "warn" : null} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`${d.inputs.zones[zone]?.label ?? zone}: dispatch and price`} subtitle="Stacked modelled generation by fuel (GW) and model price (EUR/MWh). Click a country on the map to switch.">
          {h ? <DispatchChart h={h} zone={zone} hour={hour} /> : <div className="h-[300px]" />}
        </Card>
        <Card title="Calibration check" subtitle="Base-case model price against the observed day-ahead price. Large gaps mean the simplified model misses something (storage, ramping, bidding).">
          {bq.data ? <ValidationChart h={bq.data.hourly} v={base.summary.validation ?? {}} /> : <div className="h-[300px]" />}
        </Card>
      </div>

      <Card title="Scenario comparison" subtitle="Average model price per zone (EUR/MWh) and system totals; differences against the base case in brackets." bodyClass="p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-faint">
              <th className="px-3.5 py-2">Scenario</th>{Object.keys(base.summary.zones).map((z) => <th key={z} className="px-2 py-2 text-right">{z}</th>)}
              <th className="px-2 py-2 text-right">Cost M EUR</th><th className="px-2 py-2 text-right">CO2 kt</th><th className="px-3.5 py-2 text-right">Unserved MWh</th>
            </tr></thead>
            <tbody>
              {d.scenarios.map((s) => (
                <tr key={s.id} onClick={() => setSid(s.id)} className={`cursor-pointer border-b border-line last:border-0 hover:bg-panel-2/60 ${s.id === sc.id ? "bg-panel-2" : ""}`}>
                  <td className="px-3.5 py-1.5"><Badge tone={KIND_TONE[s.kind]}>{s.kind}</Badge> {s.title}</td>
                  {Object.keys(base.summary.zones).map((z) => (
                    <td key={z} className="px-2 py-1.5 text-right tabular-nums">
                      <span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: colorFor("price", s.summary.zones[z]?.avg_price) }} />
                      {s.summary.zones[z]?.avg_price.toFixed(1)}{s.summary.vs_base && <span className="text-faint"> ({signed(s.summary.vs_base.avg_price[z] ?? 0)})</span>}
                    </td>
                  ))}
                  <td className="px-2 py-1.5 text-right tabular-nums">{s.summary.system_cost_meur.toFixed(1)}{s.summary.vs_base && <span className="text-faint"> ({signed(s.summary.vs_base.system_cost_meur)})</span>}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{num(s.summary.co2_kt)}{s.summary.vs_base && <span className="text-faint"> ({signed(s.summary.vs_base.co2_kt, 0)})</span>}</td>
                  <td className={`px-3.5 py-1.5 text-right tabular-nums ${s.summary.shed_mwh > 0 ? "text-warn" : ""}`}>{num(s.summary.shed_mwh)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Interconnectors in this scenario" bodyClass="p-0">
          <table className="w-full text-[12px]">
            <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-faint"><th className="px-3.5 py-2">Link</th><th className="px-2 py-2 text-right">Capacity MW</th><th className="px-2 py-2 text-right">Avg flow MW</th><th className="px-3.5 py-2 text-right" title="Hours at 99% or more of capacity">Congested h</th></tr></thead>
            <tbody>{d.inputs.links.map((l) => { const s = sc.summary.links[l.key]; return s && (
              <tr key={l.key} className="border-b border-line last:border-0"><td className="px-3.5 py-1.5">{l.label} <span className="text-faint">{l.kind}</span></td>
                <td className={`px-2 py-1.5 text-right tabular-nums ${s.capacity_mw === 0 ? "text-warn" : ""}`}>{s.capacity_mw === 0 ? "out" : num(s.capacity_mw)}</td>
                <td className="px-2 py-1.5 text-right tabular-nums" title="Positive = first-named zone exports">{num(s.avg_flow_mw)}</td><td className="px-3.5 py-1.5 text-right tabular-nums">{s.congested_hours}</td></tr>
            ); })}</tbody>
          </table>
        </Card>
        <Card title="Assumptions and sources" subtitle="Model output: compare scenarios, do not read it as a forecast.">
          <div className="space-y-2 text-[12px]">
            <p className="text-muted">{d.inputs.assumptions}</p>
            <ul className="space-y-0.5 text-[11.5px]">{d.inputs.sources.map((s) => <li key={s.name}><b className="font-medium">{s.name}</b> <span className="text-faint">· {s.use}</span></li>)}</ul>
            <p className="text-[11.5px] text-faint">Marginal costs (EUR/MWh): {Object.entries(d.inputs.marginal_cost_eur_mwh).map(([k, v]) => `${k} ${v}`).join(", ")}. GB external price {d.inputs.gb_price_eur_mwh}. Value of lost load {d.inputs.voll_eur_mwh}. News rules {d.inputs.news_rules} over {d.inputs.events_considered} noise-filtered events.</p>
            <details className="text-[11.5px]">
              <summary className="cursor-pointer text-muted">Fleet calibration per zone</summary>
              <ul className="mt-1 space-y-0.5">{Object.entries(d.inputs.fleet).flatMap(([z, f]) => Object.entries(f).map(([fuel, r]) => <li key={z + fuel} className="text-faint"><b className="text-muted">{z} {fuel}</b>: {r.reason}</li>))}</ul>
            </details>
            {d.inputs.notes.length > 0 && <p className="text-[11.5px] text-warn">{d.inputs.notes.join(" · ")}</p>}
          </div>
        </Card>
      </div>
    </div>
  );
}

function carbonIntensity(h: Hourly, ef: Record<string, number>): Record<string, number[]> {
  const out: Record<string, number[]> = {};
  for (const [z, by] of Object.entries(h.dispatch)) {
    out[z] = h.t.map((_, i) => {
      let gen = 0, co2 = 0;
      for (const [f, v] of Object.entries(by)) { if (f === "external") continue; gen += Math.max(0, v[i]); co2 += Math.max(0, v[i]) * (ef[f] ?? 0); }
      return gen > 0 ? (co2 / gen) * 1000 : 0;
    });
  }
  return out;
}

function Legend2({ metric }: { metric: Metric }) {
  const r = RAMP[metric];
  const max = r.stops[r.stops.length - 1][0];
  return (
    <div className="pointer-events-none absolute bottom-3 left-3 rounded-md border border-line bg-panel/90 px-2.5 py-1.5 text-[10.5px] text-muted">
      <div className="mb-1">{r.label} ({r.unit}) · arrows: interconnector flow, width = utilisation</div>
      <div className="h-2 w-56 rounded-sm" style={{ background: `linear-gradient(90deg, ${r.stops.map(([v, c]) => `${c} ${(v / max) * 100}%`).join(", ")})` }} />
      <div className="mt-0.5 flex w-56 justify-between tabular-nums"><span>{r.stops[0][0]}</span><span>{r.stops[Math.floor(r.stops.length / 2)][0]}</span><span>{max}+</span></div>
    </div>
  );
}

function DispatchChart({ h, zone, hour }: { h: Hourly; zone: string; hour: number }) {
  const by = h.dispatch[zone] ?? {};
  const fuels = ORDER.filter((f) => by[f]);
  const data = h.t.map((t, i) => ({ t, price: h.price[zone]?.[i], load: (h.load[zone]?.[i] ?? 0) / 1000, ...Object.fromEntries(fuels.map((f) => [f, (by[f][i] ?? 0) / 1000])) }));
  return (
    <ResponsiveContainer width="100%" height={300}>
      <ComposedChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: -10 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="t" {...ax} tickFormatter={hourLabel} minTickGap={50} />
        <YAxis yAxisId="gw" {...ax} unit=" GW" />
        <YAxis yAxisId="p" orientation="right" {...ax} unit=" €" />
        <Tooltip {...tip} labelFormatter={(t) => hourLabel(String(t))} formatter={(v, k) => [k === "price" ? `${Number(v).toFixed(1)} EUR/MWh` : `${Number(v).toFixed(2)} GW`, k === "price" ? "Model price" : k === "load" ? "Load" : FUEL[String(k)]?.label ?? String(k)]} />
        <Legend wrapperStyle={{ fontSize: 11 }} formatter={(k) => (k === "price" ? "Model price" : k === "load" ? "Load" : FUEL[String(k)]?.label ?? k)} />
        {fuels.map((f) => <Area key={f} yAxisId="gw" type="stepAfter" dataKey={f} stackId="g" stroke="none" fill={FUEL[f]?.color ?? "#64748b"} fillOpacity={0.85} isAnimationActive={false} />)}
        <Line yAxisId="gw" type="stepAfter" dataKey="load" stroke="#e5eaf2" strokeDasharray="3 3" dot={false} strokeWidth={1.2} isAnimationActive={false} />
        <Line yAxisId="p" type="stepAfter" dataKey="price" stroke={C.accent} dot={false} strokeWidth={1.5} isAnimationActive={false} />
        <ReferenceLine yAxisId="gw" x={h.t[hour]} stroke="#e5eaf2" strokeOpacity={0.5} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

function ValidationChart({ h, v }: { h: Hourly; v: Record<string, Validation> }) {
  const zones = Object.keys(v);
  if (!zones.length) return <Empty>No observed prices were available for this run.</Empty>;
  const data = h.t.map((t, i) => ({ t, ...Object.fromEntries(zones.flatMap((z) => [[`${z} model`, h.price[z]?.[i]], [`${z} observed`, v[z].observed[i]]])) }));
  const colors = [C.accent, C.cyan, C.warn, C.blue];
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-3 text-[11.5px] text-muted">
        {zones.map((z) => <span key={z}><b className="text-fg">{z}</b> model avg {v[z].model_avg} vs observed {v[z].observed_avg} EUR/MWh · mean abs. error {v[z].mae_eur_mwh} · correlation {v[z].correlation ?? "n/a"}</span>)}
      </div>
      <ResponsiveContainer width="100%" height={270}>
        <ComposedChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: -10 }}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey="t" {...ax} tickFormatter={hourLabel} minTickGap={50} />
          <YAxis {...ax} unit=" €" />
          <Tooltip {...tip} labelFormatter={(t) => hourLabel(String(t))} formatter={(val, k) => [val == null ? "n/a" : `${Number(val).toFixed(1)} EUR/MWh`, String(k)]} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          {zones.flatMap((z, i) => [
            <Line key={`${z}m`} type="stepAfter" dataKey={`${z} model`} stroke={colors[i % 4]} dot={false} strokeWidth={1.5} isAnimationActive={false} />,
            <Line key={`${z}o`} type="monotone" dataKey={`${z} observed`} stroke={colors[i % 4]} strokeDasharray="4 3" strokeOpacity={0.7} dot={false} isAnimationActive={false} connectNulls />,
          ])}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
