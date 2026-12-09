"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { Activity, Layers, MapPin, Search, Sparkles, X, Zap } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { num } from "@/lib/format";
import { cn } from "@/lib/cn";
import { useShell } from "@/components/shell-context";
import { SyntheticModel } from "@/components/synthetic-model";
import { FUEL_COLOR, KV_COLOR, OPERATOR_COLOR, REL_COLOR, fuelGroup, priceColor, BIG_PLANT_MW, type Impact, type InfraData, type InfraToggle } from "@/components/infra-map";
import { Badge, Button, Card, Empty, ErrorState, Input, Kpi, Meter, OriginBadge, PriorityBadge, Q, Select, StatusBadge, Tabs, useDebounced } from "@/components/ui";

const InfraMap = dynamic(() => import("@/components/infra-map").then((m) => m.InfraMap), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-[12px] text-faint">Loading map…</div> });

type FC = GeoJSON.FeatureCollection;
type Grid = { lines: FC; links: FC; substations: FC; tyndp: FC; source: { dataset: string; license: string; attribution: string; as_of: string }; tyndp_attribution: string };
type Sub = { bus_id: number; name: string; kv: number; country: string | null; lat: number; lon: number };
type LineRow = { id: number; name: string; kv: number | null; rating_mw: number | null; countries: string[]; delta_mw: number; delta_pct_of_rating: number; n1_delta_mw: number; n1_pct_of_rating: number; n1_outage: string | null };
type Conn = {
  engine: string; inputs: { bus_id: number; substation: string; country: string | null; kv: number; lat: number; lon: number; mw: number; kind: string; balance: string; free_headroom_pct: number };
  results: { hosting_capacity_n0_mw: number; limiting_line_n0: string; hosting_capacity_n1_mw: number; limiting_line_n1: string; lines_over_10pct: number; max_delta_pct_of_rating: number; verdict: { value: string; reason: string } };
  lines: LineRow[]; line_flows: Record<string, number>; method: string; limitations: string[];
};
type Outage = { line: { id: number; name: string; kv: number | null; rating_mw: number | null }; radial?: boolean; note?: string; lines: (LineRow & { share_pct: number })[]; line_shares?: Record<string, number>; limitations: string[] };
type Nearby = { substations: (Sub & { distance_km: number })[]; plants: { name: string; fuel: string; capacity_mw: number; owner: string | null; company_id: number | null; distance_km: number }[];
  grid_projects: { key: string; name: string; kind: string; stage: string; distance_km: number }[]; events: { id: number; title: string; status: string; priority: string; distance_km: number; data_origin: string }[]; plants_total_mw: number };
type Tab = "map" | "data" | "scenarios" | "model";

export default function Page() {
  return <Suspense><Infrastructure /></Suspense>;
}

function Infrastructure() {
  const sp = useSearchParams();
  const router = useRouter();
  const tab = (sp.get("tab") as Tab) || "map";
  const setTab = (t: Tab) => { const p = new URLSearchParams(sp.toString()); p.set("tab", t); router.replace(`/infrastructure?${p}`); };
  const grid = useApi<Grid>("infra/grid", { staleTime: Infinity });
  // Scenario state lives here so the map and the Scenarios tab share it.
  const [conn, setConn] = useState<Conn | null>(null);
  const [outage, setOutage] = useState<Outage | null>(null);

  return (
    <div className="flex flex-col md:h-[calc(100vh-76px)]">
      <div className="flex flex-col gap-2 border-b border-line bg-panel px-4 pt-3 md:flex-row md:items-end md:justify-between md:gap-4">
        <div className="pb-2">
          <h1 className="text-[15px] font-semibold">Infrastructure & Grid</h1>
          <p className="text-[11.5px] text-muted">Real 220–380 kV transmission grid of the continental core, plants, projects and events, with physics-informed screening. Model results are screening, not Elia measurements.</p>
        </div>
        <Tabs value={tab} onChange={setTab} tabs={[{ value: "map", label: "Map" }, { value: "data", label: "Data" }, { value: "scenarios", label: "Scenarios" }, { value: "model", label: "Synthetic model" }]} />
      </div>
      <div className="min-h-0 flex-1">
        {grid.error ? <div className="p-4"><ErrorState error={grid.error} retry={grid.refetch} /></div> : null}
        {tab === "map" && <MapTab grid={grid.data} conn={conn} outage={outage} setConn={setConn} setOutage={setOutage} />}
        {tab === "data" && <div className="h-full overflow-y-auto p-4"><DataTab /></div>}
        {tab === "scenarios" && <div className="h-full overflow-y-auto p-4"><ScenariosTab grid={grid.data} conn={conn} setConn={setConn} /></div>}
        {tab === "model" && <div className="h-full overflow-y-auto p-4"><SyntheticModel /></div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------- Map

type Metric = { v: string; label: string; def: string };
type LayerDef = { key: string; label: string; swatch: React.ReactNode; note: string };

const GRID_LAYERS: { group: string; items: (LayerDef & { key: keyof InfraToggle })[] }[] = [
  { group: "Elia Group", items: [
    { key: "elia", label: "Elia Group assets", swatch: <span className="flex gap-0.5"><span className="h-1.5 w-2.5 rounded" style={{ background: OPERATOR_COLOR.Elia }} /><span className="h-1.5 w-2.5 rounded" style={{ background: OPERATOR_COLOR["50Hertz"] }} /></span>,
      note: "Elia (Belgium, orange) and 50Hertz (north-east Germany, green) lines, substations and HVDC links. Assigned by location, approximate." },
    { key: "eliaProjects", label: "Elia Group projects", swatch: <span className="h-2.5 w-2.5 rounded-full border-2" style={{ borderColor: OPERATOR_COLOR.Elia }} />,
      note: "Tracked projects (Princess Elisabeth Island, Ventilus, Boucle du Hainaut, …) and TYNDP 2020 lines ending in the Elia or 50Hertz area." },
  ] },
  { group: "Relationships", items: [
    { key: "partners", label: "Partners & relationships", swatch: <span className="h-2.5 w-2.5 rounded-full border-2" style={{ borderColor: REL_COLOR.partner }} />,
      note: "Companies by relationship to us (partner, supplier, competitor, …) and the links between them." },
  ] },
  { group: "Transmission grid", items: [
    { key: "lines", label: "Transmission lines", swatch: <span className="flex gap-0.5">{[380, 300, 220].map((k) => <span key={k} className="h-1 w-2.5 rounded" style={{ background: KV_COLOR[k] }} />)}</span>, note: "380 / 300 / 220 kV, all TSOs. Dashed = under construction." },
    { key: "links", label: "HVDC links", swatch: <span className="h-1 w-5 rounded bg-[#e879f9]" />, note: "Interconnectors and offshore links." },
    { key: "substations", label: "Substations", swatch: <span className="h-2 w-2 rounded-full border border-cyan bg-white" />, note: "220 kV and above. Click one to screen a connection." },
    { key: "tyndp", label: "Other planned lines (TYNDP 2020)", swatch: <span className="h-0.5 w-5 border-t-2 border-dashed border-[#94a3b8]" />, note: "Outside the Elia Group area. Straight line between project ends, not the route." },
  ] },
];
const MARKET_LAYERS: (LayerDef & { key: keyof InfraToggle })[] = [
  { key: "prices", label: "Day-ahead price by zone", swatch: <span className="h-2.5 w-4 rounded-sm bg-gradient-to-r from-[#0891b2] to-[#db2777]" />, note: "Latest complete hour, EUR/MWh (ENTSO-E via Energy-Charts)." },
  { key: "bigPlants", label: "Largest generators (≥ 1 GW)", swatch: <span className="h-3 w-3 rounded-full border-2 border-[#a78bfa]" />,
    note: "Every plant of 1 GW or more in the WRI database, ringed in its fuel colour, whatever the generation filter below. Data to 2021." },
  { key: "consumers", label: "Large consumers", swatch: <span className="h-2.5 w-2.5 rounded-full border-2 border-[#f472b6] bg-bg" />,
    note: "Publicly known energy-intensive sites in Belgium (refineries, crackers, steel, zinc, chlor-alkali, LNG). Curated; site demand is not published, so none is shown. Locations approximate." },
  { key: "dataCentres", label: "Data centres", swatch: <span className="h-2.5 w-2.5 rounded-full border border-[#67e8f9] bg-white shadow-[0_0_6px_#22d3ee]" />,
    note: "Sites tagged as data centres in OpenStreetMap (ODbL), refreshed weekly. Filled = mapped as existing, hollow = planned or under construction. Volunteer-mapped, so incomplete." },
  { key: "events", label: "Located events", swatch: <span className="h-2.5 w-2.5 rounded-full bg-crit/60" />, note: "Events placed at city precision or better. Colour = priority." },
];
const FUEL_NOTE: Record<string, string> = {
  Nuclear: "Baseload; the largest sites set the reference incident.", Gas: "CCGT/OCGT, the main flexible thermal fleet.", Coal: "Hard coal and lignite.", Oil: "Mostly peakers and reserve.",
  Hydro: "Run-of-river, reservoir and pumped hydro (WRI does not split them).", Storage: "Battery and other storage in WRI (sparse).", Wind: "Onshore and offshore wind farms.",
  Solar: "Utility-scale PV ≥ 50 MW (rooftop not included).", Bioenergy: "Biomass and waste-to-energy.", Other: "Cogeneration, tidal and unclassified.",
};

const fmtGW = (mw: number) => (mw >= 1000 ? `${num(mw / 1000, 1)} GW` : `${num(mw)} MW`);

/** The 2–3 numbers a grid engineer looks at first for each layer, computed from the data on the map. */
function layerMetrics(d: { grid?: Grid; plants?: FC; projects?: Projects; companies?: FC; relationships?: FC; events?: FC; prices: Record<string, number | null> }) {
  const out: Record<string, Metric[]> = {};
  const props = (fc?: FC) => (fc?.features ?? []).map((f) => f.properties as Record<string, unknown>);
  const lines = props(d.grid?.lines), links = props(d.grid?.links), subs = props(d.grid?.substations), tyndp = props(d.grid?.tyndp);
  const ckm = (ls: Record<string, unknown>[]) => ls.reduce((a, l) => a + Number(l.km || 0) * Number(l.circuits || 1), 0);
  if (lines.length) {
    const tot = ckm(lines);
    out.lines = [
      { v: `${num(tot)} km`, label: "circuit", def: "Route length × circuits, all 220–380 kV lines on the map." },
      { v: `${num((100 * ckm(lines.filter((l) => l.kv === 380))) / (tot || 1))}%`, label: "380 kV", def: "Share of circuit length at 380 kV, the bulk-transfer backbone." },
      { v: num(lines.filter((l) => l.tie_line).length), label: "cross-border", def: "AC lines that cross a national border (interconnection)." },
    ];
  }
  if (links.length) out.links = [
    { v: num(links.length), label: "links", def: "HVDC links on the map." },
    { v: num(links.filter((l) => l.status !== "in_service").length), label: "building", def: "HVDC links under construction in the dataset (2022). The extract carries no reliable MW rating, so none is shown." },
    { v: `${num(links.reduce((a, l) => a + Number(l.km || 0), 0))} km`, label: "length", def: "Total route length of the HVDC links." },
  ];
  if (subs.length) out.substations = [
    { v: num(subs.length), label: "total", def: "Substations of 220 kV and above." },
    { v: num(subs.filter((x) => x.kv === 380).length), label: "380 kV", def: "Substations on the 380 kV backbone, where large connections usually land." },
    { v: num(subs.filter((x) => x.hvdc).length), label: "HVDC conv.", def: "Substations with an HVDC converter." },
  ];
  const el = lines.filter((l) => l.operator), elSubs = subs.filter((x) => x.operator), elLinks = links.filter((l) => l.operator);
  if (el.length) out.elia = [
    { v: `${num(ckm(el.filter((l) => l.operator === "Elia")))} km`, label: "Elia circuit", def: `220–380 kV circuit length in Belgium (${num(elSubs.filter((x) => x.operator === "Elia").length)} substations). Elia's 150 kV and lower grid is not in the dataset.` },
    { v: `${num(ckm(el.filter((l) => l.operator === "50Hertz")))} km`, label: "50Hertz circuit", def: `220–380 kV circuit length in the 50Hertz control area, assigned by location (${num(elSubs.filter((x) => x.operator === "50Hertz").length)} substations).` },
    { v: num(el.filter((l) => l.tie_line).length + elLinks.length), label: "interconn.", def: "Cross-border AC lines plus HVDC links that end in the Elia Group area." },
  ];
  const elT = tyndp.filter((t) => t.operator);
  out.eliaProjects = [
    { v: num(d.projects?.projects.length ?? 0), label: "tracked", def: "Elia Group projects GRIDEYE follows with their news." },
    { v: num(elT.length), label: "TYNDP lines", def: "TYNDP 2020 transmission projects with an end in the Elia or 50Hertz area." },
    { v: `${num(elT.reduce((a, t) => a + Number(t.km || 0), 0))} km`, label: "planned", def: "Route length of those TYNDP projects (straight-line where no route is given)." },
  ];
  const oT = tyndp.filter((t) => !t.operator);
  if (oT.length) out.tyndp = [
    { v: num(oT.length), label: "projects", def: "Other TYNDP 2020 transmission projects on the map." },
    { v: num(oT.filter((t) => t.status === "under_construction").length), label: "building", def: "Of those, under construction in TYNDP 2020." },
  ];
  const cos = props(d.companies);
  if (cos.length) out.partners = [
    { v: num(cos.filter((c) => c.relationship === "partner").length), label: "partners", def: "Companies we partner or co-invest with." },
    { v: num(cos.filter((c) => c.relationship === "supplier").length), label: "suppliers", def: "Suppliers of equipment and services." },
    { v: num(cos.filter((c) => c.relationship === "competitor").length), label: "competitors", def: "Competitors from the strategy brief." },
  ];
  const pl = props(d.plants);
  for (const g of Object.keys(FUEL_COLOR)) {
    const ps = pl.filter((p) => p.group === g);
    if (!ps.length) continue;
    const mw = ps.reduce((a, p) => a + Number(p.capacity_mw || 0), 0);
    out[`fuel:${g}`] = [
      { v: fmtGW(mw), label: "installed", def: "Installed capacity of plants ≥ 50 MW (WRI GPPD, data to 2021)." },
      { v: num(ps.length), label: "sites", def: "Number of plants ≥ 50 MW." },
      { v: fmtGW(Math.max(...ps.map((p) => Number(p.capacity_mw || 0)))), label: "largest", def: "Largest single site: the biggest possible infeed loss from this technology (compare with the 3 GW Continental Europe reference incident)." },
    ];
  }
  const ev = props(d.events);
  if (ev.length) out.events = [
    { v: num(ev.length), label: "located", def: "Events of the last 90 days placed at city precision or better." },
    { v: num(ev.filter((e) => e.priority === "P0" || e.priority === "P1").length), label: "P0/P1", def: "Of those, critical or high priority." },
  ];
  const pv = Object.values(d.prices).filter((x): x is number => x != null);
  if (pv.length) out.prices = [
    { v: num(Math.min(...pv), 0), label: "min €/MWh", def: "Lowest zone price in the latest complete hour." },
    { v: num(Math.max(...pv), 0), label: "max €/MWh", def: "Highest zone price in the latest complete hour." },
    { v: num(Math.max(...pv) - Math.min(...pv), 0), label: "spread", def: "Max minus min: a large spread points to congested interconnection." },
  ];
  return out;
}

function LayerRow({ def, checked, onChange, count, metrics }: { def: LayerDef; checked: boolean; onChange: (v: boolean) => void; count?: number; metrics?: Metric[] }) {
  return (
    <li>
      <label className="flex cursor-pointer items-center gap-2 text-[12.5px]">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span className="flex w-6 items-center">{def.swatch}</span>{def.label}
        {count != null && <span className="ml-auto font-mono text-[10.5px] tabular-nums text-faint">{num(count)}</span>}
      </label>
      <p className="ml-6 text-[10.5px] leading-snug text-faint">{def.note}</p>
      {metrics && metrics.length > 0 && (
        <div className="ml-6 mt-1 grid grid-cols-3 gap-1">
          {metrics.map((m) => (
            <div key={m.label} title={m.def} className="cursor-help rounded border border-line bg-bg/50 px-1.5 py-1">
              <div className="truncate font-mono text-[11px] tabular-nums text-cyan">{m.v}</div>
              <div className="truncate text-[9.5px] uppercase tracking-wide text-faint">{m.label}</div>
            </div>
          ))}
        </div>
      )}
    </li>
  );
}

type Live = { available: boolean; frames: { t: string; zones: Record<string, { price: number | null }> }[]; default_index: number | null };
type Projects = { projects: { key: string; name: string; kind: string; stage: string; lat: number; lon: number; events: number; description: string }[] };

function MapTab({ grid, conn, outage, setConn, setOutage }: { grid?: Grid; conn: Conn | null; outage: Outage | null; setConn: (c: Conn | null) => void; setOutage: (o: Outage | null) => void }) {
  const sp = useSearchParams();
  const [show, setShow] = useState<InfraToggle>({ lines: true, links: true, substations: true, elia: true, eliaProjects: true, tyndp: false, partners: false, events: false, prices: true, dataCentres: true, bigPlants: true, consumers: true });
  const [fuels, setFuels] = useState<string[]>(["Nuclear", "Gas", "Coal", "Hydro", "Wind", "Solar"]);
  const [sel, setSel] = useState<{ kind: string; p: Record<string, unknown>; at: { lng: number; lat: number } } | null>(null);
  const [center, setCenter] = useState<{ lon: number; lat: number; z?: number } | null>(() => {
    const lat = Number(sp.get("lat")), lon = Number(sp.get("lon"));
    return lat && lon ? { lat, lon, z: Number(sp.get("z")) || 8 } : null;
  });
  const plants = useApi<FC>("reference/power-plants", { staleTime: Infinity });
  const projects = useApi<Projects>("grid/projects", { staleTime: 600_000 });
  const companies = useApi<{ companies: FC; relationships: FC }>(show.partners ? "map/layers?layers=companies" : null, { staleTime: 600_000 });
  const events = useApi<{ events: FC }>(show.events ? "map/layers?layers=events&days=90" : null);
  const dcs = useApi<FC & { available: boolean; note: string | null }>(show.dataCentres ? "reference/data-centres" : null, { staleTime: 3_600_000 });
  const consumers = useApi<FC & { definition: string }>(show.consumers ? "reference/large-consumers" : null, { staleTime: Infinity });
  const live = useApi<Live>(show.prices ? "grid/live?hours=24" : null, { staleTime: 600_000 });
  const frame = live.data?.available && live.data.default_index != null ? live.data.frames[live.data.default_index] : null;
  const prices = useMemo(() => Object.fromEntries(Object.entries(frame?.zones ?? {}).map(([k, v]) => [k, v.price])), [frame]);

  const data: InfraData = useMemo(() => ({
    lines: grid?.lines, links: grid?.links, substations: grid?.substations, tyndp: grid?.tyndp,
    plants: plants.data && { type: "FeatureCollection", features: plants.data.features.map((f) => ({ ...f, properties: { ...f.properties, group: fuelGroup(String((f.properties as { fuel: string }).fuel)) } })) },
    dataCentres: dcs.data, consumers: consumers.data, companies: companies.data?.companies, relationships: companies.data?.relationships,
    events: events.data ? { type: "FeatureCollection", features: events.data.events.features.filter((f) => ["point", "city", "exact"].includes(String((f.properties as Record<string, unknown>).geo_precision))) } : undefined,
    projects: projects.data ? { type: "FeatureCollection", features: projects.data.projects.map((p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] }, properties: { ...p } })) } : undefined,
  }), [grid, plants.data, projects.data, events.data, companies.data, dcs.data, consumers.data]);

  const impact: Impact = useMemo(() => {
    if (outage?.line_shares) return { values: Object.fromEntries(Object.entries(outage.line_shares).map(([k, v]) => [Number(k), v])), unit: "%" };
    if (conn) {
      const pct: Record<number, number> = {};
      const ratingKv: Record<number, number> = { 220: 490, 300: 1000, 380: 1700 };
      const byId = new Map((grid?.lines.features ?? []).map((f) => [(f.properties as { id: number }).id, f.properties as { kv: number; circuits: number }]));
      for (const [k, v] of Object.entries(conn.line_flows)) { const l = byId.get(Number(k)); if (l) pct[Number(k)] = (100 * Math.abs(v)) / ((ratingKv[l.kv] ?? 1700) * (l.circuits || 1)); }
      return { values: Object.fromEntries(Object.entries(conn.line_flows).map(([k, v]) => [Number(k), v])), pct, unit: "MW", bus: { lon: conn.inputs.lon, lat: conn.inputs.lat } };
    }
    return null;
  }, [conn, outage, grid]);

  const metrics = useMemo(() => layerMetrics({ grid, plants: data.plants, projects: projects.data, companies: data.companies, relationships: data.relationships, events: data.events, prices }), [grid, data, projects.data, prices]);
  const props = (fc?: FC) => (fc?.features ?? []).map((f) => f.properties as Record<string, unknown>);
  const counts: Partial<Record<keyof InfraToggle, number>> = { lines: grid?.lines.features.length, links: grid?.links.features.length, substations: grid?.substations.features.length,
    tyndp: props(grid?.tyndp).filter((t) => !t.operator).length, elia: props(grid?.lines).filter((l) => l.operator).length, eliaProjects: (projects.data?.projects.length ?? 0) + props(grid?.tyndp).filter((t) => t.operator).length,
    partners: data.companies?.features.length, events: data.events?.features.length, dataCentres: dcs.data?.features.length, consumers: consumers.data?.features.length,
    bigPlants: props(plants.data).filter((p) => Number(p.capacity_mw) >= BIG_PLANT_MW).length };
  const fuelCount = (g: string) => props(data.plants).filter((p) => p.group === g).length;

  return (
    <div className="flex flex-col md:h-full md:flex-row">
      <aside className="order-2 w-full shrink-0 bg-panel p-3.5 md:order-none md:w-[310px] md:overflow-y-auto md:border-r md:border-line">
        <SubstationSearch onPick={(s) => { setCenter({ lon: s.lon, lat: s.lat, z: 9 }); setSel({ kind: "substations", p: { id: s.bus_id, name: s.name, kv: s.kv, country: s.country }, at: { lng: s.lon, lat: s.lat } }); }} />
        <div className="mt-3 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-faint"><Layers className="h-3.5 w-3.5" />Layers<span className="ml-auto normal-case tracking-normal font-normal">hover a number for its definition</span></div>
        {GRID_LAYERS.map((g) => (
          <div key={g.group} className="mt-3">
            <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">{g.group}</div>
            <ul className="space-y-2">
              {g.items.map((l) => <LayerRow key={l.key} def={l} checked={show[l.key]} onChange={(v) => setShow({ ...show, [l.key]: v })} count={counts[l.key]} metrics={show[l.key] ? metrics[l.key] : undefined} />)}
            </ul>
          </div>
        ))}
        <div className="mt-3">
          <div className="mb-1 flex items-center text-[10.5px] uppercase tracking-wide text-faint">Generation (plants ≥ 50 MW)
            <button className="ml-auto normal-case tracking-normal text-blue hover:underline" onClick={() => setFuels(fuels.length ? [] : Object.keys(FUEL_COLOR))}>{fuels.length ? "none" : "all"}</button>
          </div>
          <ul className="space-y-2">
            {Object.entries(FUEL_COLOR).map(([g, c]) => (
              <LayerRow key={g} def={{ key: g, label: g, swatch: <span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} />, note: FUEL_NOTE[g] }}
                checked={fuels.includes(g)} onChange={(v) => setFuels(v ? [...fuels, g] : fuels.filter((x) => x !== g))} count={fuelCount(g)} metrics={fuels.includes(g) ? metrics[`fuel:${g}`] : undefined} />
            ))}
          </ul>
        </div>
        <div className="mt-3">
          <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">Markets & intelligence</div>
          <ul className="space-y-2">
            {MARKET_LAYERS.map((l) => <LayerRow key={l.key} def={l} checked={show[l.key]} onChange={(v) => setShow({ ...show, [l.key]: v })} count={counts[l.key]} metrics={show[l.key] ? metrics[l.key] : undefined} />)}
          </ul>
        </div>
        {show.prices && frame && (
          <div className="mt-3 rounded-md border border-line bg-panel-2 p-2.5 text-[11.5px]">
            <div className="mb-1 text-faint">Day-ahead price · {new Date(frame.t).toLocaleString(undefined, { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" })}</div>
            <div className="grid grid-cols-2 gap-1">{Object.entries(prices).map(([z, p]) => <div key={z} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: priceColor(p) }} /><span className="font-mono">{z}</span><span className="ml-auto tabular-nums">{p == null ? "—" : `${num(p, 1)}`}</span></div>)}</div>
            <div className="mt-1 text-[10px] text-faint">EUR/MWh</div>
          </div>
        )}
        {show.dataCentres && dcs.data && !dcs.data.available && <p className="mt-2 text-[10.5px] text-faint">Data centres: {dcs.data.note}</p>}
        {grid && <p className="mt-3 text-[10px] leading-snug text-faint">{grid.source.attribution} Data as of {grid.source.as_of}. Coordinates follow the ENTSO-E map and are indicative.</p>}
      </aside>
      <div className="relative order-1 h-[62vh] min-w-0 flex-none md:order-none md:h-auto md:flex-1">
        <InfraMap data={data} show={show} fuels={fuels} impact={impact} prices={prices} center={center}
          onSelect={(kind, p, at) => setSel({ kind, p, at })} onMapClick={(at) => setSel({ kind: "point", p: {}, at })} />
        {(conn || outage) && (
          <div className="absolute left-2 right-2 top-2 rounded-lg border border-line-strong bg-panel/95 p-3 text-[12px] shadow-xl md:left-3 md:right-auto md:top-3 md:max-w-[420px]">
            <div className="flex items-start gap-2">
              <Activity className="mt-0.5 h-4 w-4 text-accent" />
              <div className="min-w-0 flex-1">
                {conn && <><div className="font-medium">{num(conn.inputs.mw)} MW {conn.inputs.kind} at {conn.inputs.substation}</div><VerdictLine c={conn} /><div className="mt-1 text-[10.5px] text-faint">Coloured lines: flow change, % of rating (yellow ≥ 5 %, red ≥ 30 %). Model screening.</div></>}
                {outage && <><div className="font-medium">Outage of {outage.line.name}</div><div className="text-muted">Lines show the share of its flow they pick up.</div></>}
              </div>
              <button aria-label="Clear scenario" onClick={() => { setConn(null); setOutage(null); }} className="text-faint hover:text-fg"><X className="h-4 w-4" /></button>
            </div>
          </div>
        )}
      </div>
      {sel && <AssetPanel sel={sel} onClose={() => setSel(null)} setConn={(c) => { setOutage(null); setConn(c); }} setOutage={(o) => { setConn(null); setOutage(o); }} />}
    </div>
  );
}

function VerdictLine({ c }: { c: Conn }) {
  const v = c.results.verdict.value;
  return (
    <div className="mt-1 flex items-center gap-2">
      <Badge tone={v === "fits" ? "ok" : v === "n1_risk" ? "warn" : "crit"}>{v === "fits" ? "Fits" : v === "n1_risk" ? "N-1 risk" : "Exceeds"}</Badge>
      <span className="text-muted">limit ≈ {num(c.results.hosting_capacity_n1_mw)} MW (N-1) · {num(c.results.hosting_capacity_n0_mw)} MW (N-0)</span>
    </div>
  );
}

function SubstationSearch({ onPick }: { onPick: (s: Sub) => void }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 200);
  const res = useApi<{ substations: Sub[] }>(dq.length >= 2 ? `infra/substations?q=${encodeURIComponent(dq)}` : null);
  return (
    <div className="relative">
      <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-faint" />
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a substation (e.g. Doel, Zandvliet)" className="pl-8" />
      {dq.length >= 2 && res.data && (
        <ul className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-md border border-line-strong bg-panel-2 py-1 text-[12px] shadow-xl">
          {res.data.substations.length === 0 && <li className="px-3 py-1.5 text-faint">No match</li>}
          {res.data.substations.map((s) => (
            <li key={s.bus_id}><button className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-raised" onClick={() => { onPick(s); setQ(""); }}>
              <MapPin className="h-3.5 w-3.5 text-cyan" /><span className="truncate">{s.name}</span><span className="ml-auto font-mono text-[10.5px] text-faint">{s.kv} kV · {s.country ?? "—"}</span></button></li>
          ))}
        </ul>
      )}
    </div>
  );
}

function AssetPanel({ sel, onClose, setConn, setOutage }: { sel: { kind: string; p: Record<string, unknown>; at: { lng: number; lat: number } }; onClose: () => void; setConn: (c: Conn) => void; setOutage: (o: Outage) => void }) {
  const { openAssistant, me } = useShell();
  const p = sel.p as Record<string, string | number | boolean | null>;
  const isSub = sel.kind === "substations";
  const isLine = sel.kind === "lines";
  const lat = sel.at.lat, lon = sel.at.lng;
  const near = useApi<Nearby>(isLine ? null : `infra/nearby?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}&radius_km=20`);
  const [mw, setMw] = useState("300");
  const [kind, setKind] = useState("load");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const canRun = me.permissions?.includes?.("scenarios:create") ?? true;
  const title = isSub ? String(p.name) : isLine ? String(p.name) : sel.kind === "plants" ? String(p.name) : sel.kind === "projects" || sel.kind === "companies" ? String(p.name) : sel.kind === "events" ? String(p.title) : sel.kind === "data-centres" ? String(p.name ?? "Data centre (unnamed)") : sel.kind === "consumers" ? String(p.name) : `${lat.toFixed(3)}, ${lon.toFixed(3)}`;

  async function runConn() {
    setBusy(true); setErr(null);
    try { setConn(await api<Conn>("infra/scenario/connection", { body: isSub ? { mw: Number(mw), bus_id: Number(p.id), kind } : { mw: Number(mw), lat, lon, kind } })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  async function runOutage() {
    setBusy(true); setErr(null);
    try { setOutage(await api<Outage>("infra/scenario/outage", { body: { line_id: Number(p.id) } })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <aside className="shrink-0 overflow-y-auto bg-panel p-3.5 text-[12.5px] max-md:fixed max-md:inset-x-0 max-md:bottom-0 max-md:z-[45] max-md:max-h-[45vh] max-md:rounded-t-xl max-md:border-t max-md:border-line-strong max-md:pb-[max(0.875rem,env(safe-area-inset-bottom))] max-md:shadow-2xl md:w-[330px] md:border-l md:border-line">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-[10.5px] uppercase tracking-wide text-faint">{{ substations: "Substation", lines: "Transmission line", links: "HVDC link", plants: "Power plant", projects: "Grid project", events: "Event", tyndp: "TYNDP project", companies: "Company", "data-centres": "Data centre", consumers: "Large consumer", point: "Location" }[sel.kind] ?? sel.kind}</div>
          <div className="text-[14px] font-semibold leading-snug">{title}</div>
        </div>
        <button aria-label="Close" onClick={onClose} className="text-faint hover:text-fg max-md:-m-2 max-md:p-2"><X className="h-4 w-4 max-md:h-5 max-md:w-5" /></button>
      </div>
      <div className="flex flex-wrap gap-1">
        {p.operator && <Badge tone="accent">{String(p.operator)} · Elia Group</Badge>}
        {sel.kind === "companies" && <Badge>{String(p.relationship)}</Badge>}
        {p.kv != null && <Badge tone="cyan">{String(p.kv)} kV</Badge>}
        {p.country && <Badge>{String(p.country)}</Badge>}
        {p.status && sel.kind !== "events" && <Badge>{String(p.status).replace("_", " ")}</Badge>}
        {sel.kind === "plants" && <><Badge>{String(p.fuel)}</Badge><Badge>{num(Number(p.capacity_mw))} MW</Badge></>}
        {sel.kind === "events" && <><PriorityBadge p={String(p.priority)} /><StatusBadge s={String(p.status)} /></>}
        <OriginBadge o={sel.kind === "events" || sel.kind === "companies" ? String(p.data_origin) : "public_reference"} />
      </div>
      {isLine && <p className="mt-2 text-muted">{num(Number(p.km), 1)} km · {String(p.circuits)} circuit(s){p.underground ? " · cable" : ""}{p.tie_line ? " · cross-border" : ""}</p>}
      {sel.kind === "plants" && <p className="mt-2 text-muted">Owner: {p.company_id ? <Link className="text-blue hover:underline" href={`/companies/${p.company_id}`}>{String(p.company)}</Link> : String(p.owner ?? "not reported")}</p>}
      {sel.kind === "projects" && <p className="mt-2 text-muted">{String(p.description ?? "")}</p>}
      {sel.kind === "companies" && <Link href={`/companies/${p.id}`} className="mt-2 block text-blue hover:underline">Open company profile</Link>}
      {sel.kind === "data-centres" && <p className="mt-2 text-muted">{p.operator ? `Operator: ${p.operator}. ` : ""}{p.mw ? `${num(Number(p.mw))} MW as mapped. ` : "Power demand not mapped. "}
        {p.source === "OpenStreetMap" ? <><a href={String(p.url)} target="_blank" rel="noreferrer" className="text-blue hover:underline">View in OpenStreetMap</a> (© OpenStreetMap contributors, ODbL).</>
          : <>Curated public reference, approximate location, shown until the OpenStreetMap snapshot loads. <a href={String(p.url)} target="_blank" rel="noreferrer" className="text-blue hover:underline">Source</a></>}</p>}
      {sel.kind === "consumers" && <p className="mt-2 text-muted">{String(p.sector)} · {String(p.operator)}. {String(p.basis)} Electricity demand for this site is not published. Location approximate.{" "}
        <a href={String(p.url)} target="_blank" rel="noreferrer" className="text-blue hover:underline">Company page</a></p>}
      {sel.kind === "events" && <Link href={`/events/${p.id}`} className="mt-2 block text-blue hover:underline">Open event</Link>}
      {sel.kind === "tyndp" && p.url && <a href={String(p.url)} target="_blank" rel="noreferrer" className="mt-2 block text-blue hover:underline">TYNDP 2020 project sheet {String(p.tyndp_id ?? "")}</a>}

      {!isLine && !["links", "tyndp", "companies"].includes(sel.kind) && (
        <div className="mt-3 rounded-md border border-accent/30 bg-accent/5 p-2.5">
          <div className="mb-1.5 flex items-center gap-1.5 font-medium"><Zap className="h-3.5 w-3.5 text-accent" />Screen a new connection {isSub ? "here" : "at the nearest substation"}</div>
          <div className="grid grid-cols-[1fr_1fr] gap-2">
            <Input type="number" min={1} max={5000} value={mw} onChange={(e) => setMw(e.target.value)} aria-label="MW" />
            <Select value={kind} onChange={setKind} options={[{ value: "load", label: "MW load (data centre, electrolyser)" }, { value: "generation", label: "MW generation (wind, solar, battery)" }]} />
          </div>
          <Button className="mt-2 w-full" variant="primary" size="sm" loading={busy} disabled={!canRun || !Number(mw)} onClick={runConn}>Run physics screening</Button>
          {!canRun && <p className="mt-1 text-[10.5px] text-faint">Your role cannot run scenarios.</p>}
        </div>
      )}
      {isLine && <Button className="mt-3 w-full" size="sm" loading={busy} onClick={runOutage}>Where does the flow go if this line trips?</Button>}
      {err && <p className="mt-2 text-[11.5px] text-crit">{err}</p>}
      <Button className="mt-2 w-full" size="sm" variant="ghost" onClick={() => openAssistant({ prompt: isSub ? `What is near ${p.name} and could we connect a 300 MW data centre there?` : `What is near ${lat.toFixed(3)}, ${lon.toFixed(3)} on the grid?` })}>
        <Sparkles className="h-3.5 w-3.5" />Ask GRIDEYE about this place
      </Button>

      {near.data && (
        <div className="mt-4 space-y-3">
          <NearList title={`Substations within 20 km (${near.data.substations.length})`} items={near.data.substations.slice(0, 6).map((s) => `${s.name} · ${s.kv} kV · ${s.distance_km} km`)} />
          <NearList title={`Plants within 20 km · ${num(near.data.plants_total_mw)} MW`} items={near.data.plants.slice(0, 6).map((s) => `${s.name} · ${s.fuel} ${num(s.capacity_mw)} MW · ${s.distance_km} km`)} />
          {near.data.grid_projects.length > 0 && <NearList title="Tracked grid projects" items={near.data.grid_projects.map((g) => `${g.name} · ${g.stage} · ${g.distance_km} km`)} />}
          <div>
            <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">Events nearby (90 days)</div>
            {near.data.events.length === 0 ? <p className="text-faint">None located here.</p> : near.data.events.slice(0, 5).map((e) => (
              <Link key={e.id} href={`/events/${e.id}`} className="mb-1 block hover:text-blue"><PriorityBadge p={e.priority} /> {e.title}</Link>))}
          </div>
        </div>
      )}
    </aside>
  );
}

function NearList({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">{title}</div>
      {items.length === 0 ? <p className="text-faint">None.</p> : <ul className="space-y-0.5 text-muted">{items.map((i) => <li key={i} className="truncate">{i}</li>)}</ul>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------- Data

type Summary = { countries: { country: string; name: string; tso: string | null; elia_group: string | null; circuit_km: Record<string, number>; total_circuit_km: number; substations: number; cross_border_lines: number; under_construction_km: number; plants_mw: Record<string, number>; plants_total_mw: number; plants: number }[];
  definitions: Record<string, string>; grid_source: { attribution: string; as_of: string }; plants_source: { attribution: string } };

function DataTab() {
  const s = useApi<Summary>("infra/summary", { staleTime: Infinity });
  const [cc, setCc] = useState("BE");
  return (
    <Q q={s} rows={6}>
      {(d) => {
        const row = d.countries.find((r) => r.country === cc) ?? d.countries[0];
        const maxFuel = Math.max(1, ...Object.values(row.plants_mw));
        return (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
              <Kpi label={`Circuit-km · ${row.country}`} value={num(row.total_circuit_km)} unit="km, 220–380 kV" definition={d.definitions.circuit_km} />
              <Kpi label="380 kV" value={num(row.circuit_km["380"] ?? 0)} unit="circuit-km" />
              <Kpi label="220 kV" value={num(row.circuit_km["220"] ?? 0)} unit="circuit-km" />
              <Kpi label="Substations" value={num(row.substations)} unit="≥ 220 kV" definition={d.definitions.substations} />
              <Kpi label="Cross-border lines" value={num(row.cross_border_lines)} unit="AC lines" />
              <Kpi label="Plants ≥ 50 MW" value={num(row.plants_total_mw)} unit={`MW · ${row.plants} plants`} definition={d.definitions.plants_mw} />
            </div>
            <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
              <Card title="Countries" subtitle="Click a row to focus it. Elia Group control areas first." bodyClass="p-0">
                <table className="w-full text-[12px]">
                  <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line">
                    <th className="px-3.5 py-2 font-medium">Country</th><th className="font-medium">TSO</th><th className="text-right font-medium">380 kV km</th><th className="text-right font-medium">220 kV km</th>
                    <th className="text-right font-medium">Substations</th><th className="text-right font-medium">Cross-border</th><th className="px-3.5 text-right font-medium">Plants MW</th></tr></thead>
                  <tbody>{d.countries.map((r) => (
                    <tr key={r.country} onClick={() => setCc(r.country)} className={cn("cursor-pointer border-b border-line last:border-0 hover:bg-raised", r.country === cc && "bg-accent/10")}>
                      <td className="px-3.5 py-1.5">{r.name} {r.elia_group && <Badge tone="accent">Elia Group</Badge>}</td><td className="text-muted">{r.tso}</td>
                      <td className="text-right tabular-nums">{num(r.circuit_km["380"] ?? 0)}</td><td className="text-right tabular-nums">{num(r.circuit_km["220"] ?? 0)}</td>
                      <td className="text-right tabular-nums">{num(r.substations)}</td><td className="text-right tabular-nums">{num(r.cross_border_lines)}</td><td className="px-3.5 text-right tabular-nums">{num(r.plants_total_mw)}</td></tr>))}</tbody>
                </table>
              </Card>
              <Card title={`Plant capacity by fuel · ${row.name}`} subtitle="MW, plants ≥ 50 MW (WRI GPPD, data to 2021)">
                <ul className="space-y-1.5">{Object.entries(row.plants_mw).map(([f, v]) => (
                  <li key={f} className="grid grid-cols-[80px_1fr_70px] items-center gap-2 text-[12px]"><span>{f}</span>
                    <span className="h-2 rounded" style={{ width: `${(100 * v) / maxFuel}%`, background: FUEL_COLOR[f] ?? "#64748b" }} /><span className="text-right tabular-nums">{num(v)}</span></li>))}</ul>
                {Object.keys(row.plants_mw).length === 0 && <Empty>No plants in the reference set.</Empty>}
              </Card>
            </div>
            <p className="text-[10.5px] text-faint">{d.grid_source.attribution} · {d.plants_source.attribution}</p>
          </div>
        );
      }}
    </Q>
  );
}

// ------------------------------------------------------------------------------------------- Scenarios

type Ranking = { substations: (Sub & { hosting_capacity_n0_mw: number; limiting_line: string })[]; count: number; free_headroom_pct: number; limitations: string[] };

function ScenariosTab({ grid, conn, setConn }: { grid?: Grid; conn: Conn | null; setConn: (c: Conn | null) => void }) {
  const sp = useSearchParams();
  const router = useRouter();
  const { openAssistant } = useShell();
  const [sub, setSub] = useState<Sub | null>(null);
  const [mw, setMw] = useState(sp.get("mw") ?? "300");
  const [kind, setKind] = useState(sp.get("kind") ?? "load");
  const [free, setFree] = useState("30");
  const [balance, setBalance] = useState("country");
  const [country, setCountry] = useState(sp.get("country") ?? "BE");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const rank = useApi<Ranking>(`infra/hosting?country=${country}&free_headroom_pct=${Number(free) || 30}`);

  async function run(busId?: number) {
    const id = busId ?? sub?.bus_id;
    if (!id) { setErr("Pick a substation first."); return; }
    setBusy(true); setErr(null);
    try { setConn(await api<Conn>("infra/scenario/connection", { body: { mw: Number(mw), bus_id: id, kind, balance, free_headroom_pct: Number(free) || 30 } })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  // Deep link from the AI: ?tab=scenarios&bus=..&mw=..&kind=..
  const busParam = Number(sp.get("bus"));
  useEffect(() => {
    if (busParam && (!conn || conn.inputs.bus_id !== busParam)) run(busParam);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busParam]);
  useEffect(() => {
    if (!sub && conn) setSub({ bus_id: conn.inputs.bus_id, name: conn.inputs.substation, kv: conn.inputs.kv, country: conn.inputs.country, lat: conn.inputs.lat, lon: conn.inputs.lon });
  }, [conn, sub]);

  return (
    <div className="space-y-4">
      <Card title="New connection screening" subtitle="Physics-informed: DC load flow on the real 220–380 kV topology, PTDF and N-1 (LODF). Answers: how much would this connection move power, and how much could the node take?">
        <div className="grid gap-3 md:grid-cols-[2fr_1fr_1.4fr_1fr_1fr_auto] md:items-end">
          <div><div className="mb-1 text-[11px] text-faint">Substation</div>{sub ? (
            <div className="flex h-9 items-center gap-2 rounded-md border border-line bg-panel-2 px-2.5 text-[12.5px]"><MapPin className="h-3.5 w-3.5 text-cyan" /><span className="truncate">{sub.name}</span><span className="font-mono text-[10.5px] text-faint">{sub.kv} kV · {sub.country}</span><button className="ml-auto text-faint hover:text-fg" onClick={() => setSub(null)} aria-label="Change"><X className="h-3.5 w-3.5" /></button></div>
          ) : <SubstationSearch onPick={setSub} />}</div>
          <div><div className="mb-1 text-[11px] text-faint">MW</div><Input type="number" min={1} max={5000} value={mw} onChange={(e) => setMw(e.target.value)} /></div>
          <Select label="Type" value={kind} onChange={setKind} options={[{ value: "load", label: "Load (data centre, electrolyser)" }, { value: "generation", label: "Generation (wind, solar, battery)" }]} />
          <Select label="Balanced by" value={balance} onChange={setBalance} options={[{ value: "country", label: "Same country" }, { value: "area", label: "Whole synchronous area" }]} />
          <div><div className="mb-1 text-[11px] text-faint">Assumed free headroom %</div><Input type="number" min={5} max={100} value={free} onChange={(e) => setFree(e.target.value)} /></div>
          <Button variant="primary" loading={busy} onClick={() => run()}>Run</Button>
        </div>
        {err && <p className="mt-2 text-[12px] text-crit">{err}</p>}
      </Card>

      {conn && (
        <div className="grid gap-4 xl:grid-cols-[1.3fr_1fr]">
          <Card title={`${num(conn.inputs.mw)} MW ${conn.inputs.kind} at ${conn.inputs.substation} (${conn.inputs.kv} kV, ${conn.inputs.country})`} subtitle={`${conn.engine} · model screening, not an Elia connection study`}
            actions={<div className="flex gap-1.5"><Button size="sm" onClick={() => router.push(`/infrastructure?tab=map&lat=${conn.inputs.lat}&lon=${conn.inputs.lon}&z=8`)}>Show on map</Button>
              <Button size="sm" variant="primary" onClick={() => openAssistant({ prompt: `Explain the grid screening of ${Math.round(conn.inputs.mw)} MW ${conn.inputs.kind} at ${conn.inputs.substation} and what we should do next.` })}><Sparkles className="h-3.5 w-3.5" />Explain</Button></div>}>
            <div className={cn("mb-3 rounded-md border p-2.5 text-[12.5px]", conn.results.verdict.value === "fits" ? "border-ok/40 bg-ok/10" : conn.results.verdict.value === "n1_risk" ? "border-warn/40 bg-warn/10" : "border-crit/40 bg-crit/10")}>
              <VerdictLine c={conn} /><p className="mt-1 text-muted">{conn.results.verdict.reason}</p>
            </div>
            <div className="mb-3 grid grid-cols-2 gap-2.5 md:grid-cols-4">
              <Kpi label="Hosting capacity N-0" value={num(conn.results.hosting_capacity_n0_mw)} unit="MW · model" definition={`MW until the first line uses its assumed free headroom (${conn.inputs.free_headroom_pct}% of rating). Limited by ${conn.results.limiting_line_n0}.`} />
              <Kpi label="Hosting capacity N-1" value={num(conn.results.hosting_capacity_n1_mw)} unit="MW · model" definition={`Same, also in the screened single-line outages. Limited by ${conn.results.limiting_line_n1}.`} />
              <Kpi label="Max line impact" value={num(conn.results.max_delta_pct_of_rating, 1)} unit="% of rating" tone={conn.results.max_delta_pct_of_rating > 30 ? "crit" : conn.results.max_delta_pct_of_rating > 15 ? "warn" : null} />
              <Kpi label="Lines > 10 %" value={num(conn.results.lines_over_10pct)} unit="lines" definition="Lines whose flow changes by more than 10 % of their thermal rating." />
            </div>
            <table className="w-full text-[12px]">
              <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="py-1.5 font-medium">Most affected line</th><th className="font-medium">kV</th><th className="text-right font-medium">Δ MW</th><th className="w-[110px] font-medium">% of rating</th><th className="text-right font-medium">Worst N-1</th></tr></thead>
              <tbody>{conn.lines.map((l) => (
                <tr key={l.id} className="border-b border-line last:border-0" title={l.n1_outage ? `Worst case when ${l.n1_outage} is out` : undefined}>
                  <td className="max-w-[260px] truncate py-1.5">{l.name}</td><td className="text-muted">{l.kv}</td><td className="text-right tabular-nums">{l.delta_mw > 0 ? "+" : ""}{num(l.delta_mw)}</td>
                  <td><div className="flex items-center gap-1.5"><Meter value={l.delta_pct_of_rating} tone={l.delta_pct_of_rating > 30 ? "crit" : l.delta_pct_of_rating > 10 ? "warn" : "cyan"} /><span className="w-9 text-right tabular-nums">{num(l.delta_pct_of_rating, 1)}</span></div></td>
                  <td className="text-right tabular-nums">{num(l.n1_pct_of_rating, 1)}%</td></tr>))}</tbody>
            </table>
            <ul className="mt-3 list-disc pl-4 text-[10.5px] text-faint">{conn.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          </Card>
          <Card title="Impact on the grid" subtitle="Lines coloured by flow change as % of rating" bodyClass="h-[420px] p-0">
            <ScenarioMiniMap grid={grid} conn={conn} />
          </Card>
        </div>
      )}
      {!conn && <Empty icon={<Zap className="h-5 w-5" />}>Pick a substation and a size, or click one of the ranked substations below. You can also ask GRIDEYE: “Can we connect a 300 MW data centre near Antwerp?”</Empty>}

      <Card title="Where is there room? Screening hosting capacity for new load" subtitle="Every 220–380 kV substation of the country, N-0, same-country balancing. Click a row to screen it in detail."
        actions={<Select value={country} onChange={setCountry} options={["BE", "NL", "LU", "DE", "FR"].map((c) => ({ value: c, label: c }))} />} bodyClass="p-0">
        <Q q={rank} rows={5}>
          {(r) => (
            <table className="w-full text-[12px]">
              <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Substation</th><th className="font-medium">kV</th><th className="w-[200px] font-medium">Hosting capacity N-0</th><th className="px-3.5 font-medium">Limiting line</th></tr></thead>
              <tbody>{r.substations.slice(0, 20).map((s) => (
                <tr key={s.bus_id} className="cursor-pointer border-b border-line last:border-0 hover:bg-raised" onClick={() => { setSub(s); run(s.bus_id); }}>
                  <td className="px-3.5 py-1.5">{s.name}</td><td className="text-muted">{s.kv}</td>
                  <td><div className="flex items-center gap-1.5"><Meter value={s.hosting_capacity_n0_mw} max={r.substations[0]?.hosting_capacity_n0_mw || 1} tone="ok" /><span className="w-16 text-right tabular-nums">{num(s.hosting_capacity_n0_mw)} MW</span></div></td>
                  <td className="max-w-[280px] truncate px-3.5 text-muted">{s.limiting_line}</td></tr>))}</tbody>
            </table>
          )}
        </Q>
        <p className="px-3.5 py-2 text-[10.5px] text-faint">Assumes {free}% of every line rating is free. {rank.data?.count ?? 0} substations screened. Model output for comparing locations, not a capacity offer.</p>
      </Card>
    </div>
  );
}

function ScenarioMiniMap({ grid, conn }: { grid?: Grid; conn: Conn }) {
  const impact: Impact = useMemo(() => {
    const ratingKv: Record<number, number> = { 220: 490, 300: 1000, 380: 1700 };
    const byId = new Map((grid?.lines.features ?? []).map((f) => [(f.properties as { id: number }).id, f.properties as { kv: number; circuits: number }]));
    const pct: Record<number, number> = {};
    for (const [k, v] of Object.entries(conn.line_flows)) { const l = byId.get(Number(k)); if (l) pct[Number(k)] = (100 * Math.abs(v)) / ((ratingKv[l.kv] ?? 1700) * (l.circuits || 1)); }
    return { values: Object.fromEntries(Object.entries(conn.line_flows).map(([k, v]) => [Number(k), v])), pct, unit: "MW", bus: { lon: conn.inputs.lon, lat: conn.inputs.lat } };
  }, [grid, conn]);
  const data: InfraData = useMemo(() => ({ lines: grid?.lines, links: grid?.links }), [grid]);
  const center = useMemo(() => ({ lon: conn.inputs.lon, lat: conn.inputs.lat, z: 7 }), [conn]);
  return <InfraMap data={data} show={{ lines: true, links: true, substations: false, elia: false, eliaProjects: false, tyndp: false, partners: false, events: false, prices: false, dataCentres: false, bigPlants: false, consumers: false }} fuels={[]} impact={impact} center={center} onSelect={() => {}} />;
}
