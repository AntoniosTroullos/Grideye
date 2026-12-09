"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useApi } from "@/lib/api";
import { ago, eurM, num } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import type { Bounds, Focus, Layers, Toggle } from "@/components/intel-map";
import { Badge, ErrorState, OriginBadge, PriorityBadge, Select, StatusBadge } from "@/components/ui";

const IntelMap = dynamic(() => import("@/components/intel-map").then((m) => m.IntelMap), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-[12px] text-faint">Loading map…</div> });

const LAYERS: { key: keyof Toggle; label: string; swatch: string; note: string }[] = [
  { key: "events", label: "Events (real sources)", swatch: "bg-crit", note: "Colour = priority, size = severity. Large faint circles = country/region-level location only; several events in one country are fanned out around its centre so each can be clicked, and their spot inside the country means nothing. Nearby events cluster when zoomed out." },
  { key: "companies", label: "Companies", swatch: "bg-blue", note: "Headquarters. Colour = relationship to us." },
  { key: "relationships", label: "Company relationships", swatch: "bg-accent", note: "Dashed lines between related companies' HQs." },
  { key: "projects", label: "Our projects", swatch: "bg-warn", note: "Ring colour = risk level (synthetic)." },
  { key: "assets", label: "Grid assets", swatch: "bg-cyan", note: "Synthetic substations, storage and generation." },
  { key: "lines", label: "Transmission lines", swatch: "bg-cyan", note: "Synthetic 380 kV model lines, not real routes." },
  { key: "plants", label: "Power plants (real)", swatch: "bg-warn", note: "Plants ≥ 50 MW in BE, DE and neighbours. WRI Global Power Plant Database, CC BY 4.0, data to 2021. Colour = fuel, size = capacity." },
];

type EventProps = { id: number; title: string; priority: string; status: string; event_type: string; geo_precision: string; data_origin: string; country?: string | null;
  place?: string | null; published_at?: string | null; publisher?: string | null; url?: string | null; sources?: number };
type MapData = { [k: string]: GeoJSON.FeatureCollection | EventProps[] | undefined; events: GeoJSON.FeatureCollection; unlocated_events?: EventProps[] };

const VIEWS: { label: string; center: [number, number]; zoom: number }[] = [
  { label: "World", center: [15, 25], zoom: 0.9 },
  { label: "Europe", center: [10, 51], zoom: 3.4 },
  { label: "Belgium", center: [4.6, 50.6], zoom: 6.8 },
];

/** Events that share one coordinate (country centroids) are fanned out on a small sunflower spiral so each stays
 * clickable. Only vague (country/region) points move; city-level points move by at most a few hundred metres. */
function spread(fc?: GeoJSON.FeatureCollection): GeoJSON.FeatureCollection | undefined {
  if (!fc) return fc;
  const seen = new Map<string, number>();
  return { ...fc, features: fc.features.map((f) => {
    const [lon, lat] = (f.geometry as GeoJSON.Point).coordinates;
    const k = `${lon.toFixed(3)},${lat.toFixed(3)}`;
    const i = seen.get(k) ?? 0;
    seen.set(k, i + 1);
    if (i === 0) return f;
    const vague = ["country", "region"].includes(String(f.properties?.geo_precision));
    const r = (vague ? 0.45 : 0.02) * Math.sqrt(i);
    const a = i * 2.39996; // golden angle
    return { ...f, geometry: { type: "Point", coordinates: [lon + (r * Math.cos(a)) / Math.cos((lat * Math.PI) / 180), lat + r * Math.sin(a)] } };
  }) };
}

export default function MapPage() {
  const { filters } = useShell();
  // Synthetic layers (model grid assets, lines, demo projects) start switched off: the map opens on real data only.
  const [show, setShow] = useState<Toggle>({ events: true, companies: true, relationships: false, assets: false, lines: false, projects: false, plants: false });
  const [priority, setPriority] = useState("");
  const [status, setStatus] = useState("");
  const [sel, setSel] = useState<{ kind: string; p: Record<string, unknown> } | null>(null);
  const [focus, setFocus] = useState<Focus | undefined>();
  const [bounds, setBounds] = useState<Bounds | null>(null);
  const [inView, setInView] = useState(false);
  const [category, setCategory] = useState("");
  const params = new URLSearchParams({ layers: "events,companies,relationships,assets,lines,projects", days: String(filters.days) });
  if (priority) params.set("priority", priority);
  if (status) params.set("status", status);
  const layers = useApi<MapData>(`map/layers?${params}`);
  const plants = useApi<GeoJSON.FeatureCollection & { attribution: string }>(show.plants ? "reference/power-plants" : null, { staleTime: Infinity });
  const data: Layers | undefined = useMemo(() => {
    if (!layers.data) return undefined;
    const events = category ? { ...layers.data.events, features: layers.data.events.features.filter((f) => f.properties?.event_type === category) } : layers.data.events;
    const geo = Object.fromEntries(Object.entries(layers.data).filter(([k]) => k !== "unlocated_events")) as Layers;
    return { ...geo, events: spread(events)!, plants: plants.data ?? { type: "FeatureCollection", features: [] } };
  }, [layers.data, plants.data, category]);
  const q = { ...layers, data };
  const nEvents = q.data?.events?.features.length ?? 0;
  const categories = useMemo(() => [...new Set((layers.data?.events?.features ?? []).map((f) => String(f.properties?.event_type)))].sort(), [layers.data]);
  const countries = new Set((q.data?.events?.features ?? []).map((f) => f.properties?.country).filter(Boolean)).size;
  const rows = useMemo(() => (q.data?.events?.features ?? []).filter((f) => {
    if (!inView || !bounds) return true;
    const [lon, lat] = (f.geometry as GeoJSON.Point).coordinates;
    return lat >= bounds.south && lat <= bounds.north && (bounds.west <= bounds.east ? lon >= bounds.west && lon <= bounds.east : lon >= bounds.west || lon <= bounds.east);
  }), [q.data, inView, bounds]);
  const unlocated = (layers.data?.unlocated_events ?? []).filter((e) => !category || e.event_type === category);
  const pick = (f: GeoJSON.Feature) => {
    const [lon, lat] = (f.geometry as GeoJSON.Point).coordinates;
    const vague = ["country", "region"].includes(String(f.properties?.geo_precision));
    setFocus({ center: [lon, lat], zoom: vague ? 4.5 : 6.5, key: Date.now() });
    setSel({ kind: "events", p: f.properties as Record<string, unknown> });
  };
  const selectedEvent = sel?.kind === "events" ? Number(sel.p.id) : null;

  return (
    <div className="flex flex-col md:h-[calc(100vh-76px)] md:flex-row">
      <div className="order-2 w-full shrink-0 border-b border-line bg-panel p-3.5 md:order-none md:w-[300px] md:overflow-y-auto md:border-b-0 md:border-r">
        <h1 className="text-[15px] font-semibold">Global Intelligence Map</h1>
        <p className="mt-0.5 text-[11.5px] text-muted">{nEvents} events in {countries} countries in the last {filters.days} days, from live sources only (news via GDELT, regulators, TSOs, ENTSO-E). Synthetic demo items and hidden noise are left out. Locations are only as precise as the source; nothing is placed more exactly than reported.</p>
        <div className="mt-3 flex flex-wrap gap-1">
          {VIEWS.map((v) => <button key={v.label} onClick={() => setFocus({ center: v.center, zoom: v.zoom, key: Date.now() })} className="rounded border border-line-strong px-2 py-0.5 text-[11.5px] max-md:py-1.5 text-muted hover:text-fg">{v.label}</button>)}
        </div>
        <div className="mt-3"><Select label="Event type" value={category} onChange={setCategory} options={[{ value: "", label: "All types" }, ...categories.map((c) => ({ value: c, label: c.replaceAll("_", " ") }))]} /></div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <Select label="Priority" value={priority} onChange={setPriority} options={[{ value: "", label: "Any priority" }, ...["P0", "P1", "P2", "P3"].map((p) => ({ value: p, label: p }))]} />
          <Select label="Evidence" value={status} onChange={setStatus} options={[{ value: "", label: "Any evidence" }, ...["confirmed", "corroborated", "unverified", "disputed"].map((p) => ({ value: p, label: p }))]} />
        </div>
        <h2 className="mb-1.5 mt-4 text-[11px] font-semibold uppercase tracking-wide text-faint">Layers</h2>
        <ul className="space-y-2">
          {LAYERS.map((l) => (
            <li key={l.key}>
              <label className="flex items-center gap-2 text-[12.5px]">
                <input type="checkbox" checked={show[l.key]} onChange={(e) => setShow({ ...show, [l.key]: e.target.checked })} />
                <span className={`h-2 w-2 rounded-full ${l.swatch}`} />{l.label}
                <span className="ml-auto tabular-nums text-faint">{q.data?.[l.key]?.features.length ?? 0}</span>
              </label>
              <p className="ml-6 text-[11px] text-faint">{l.note}</p>
            </li>
          ))}
        </ul>
        {q.error && <div className="mt-3"><ErrorState error={q.error} retry={q.refetch} /></div>}
        {sel && <Selected sel={sel} onClose={() => setSel(null)} />}
      </div>
      <div className="relative order-1 h-[58vh] min-w-0 flex-none md:order-none md:h-auto md:flex-1">
        <IntelMap data={q.data} show={show} onSelect={(kind, p) => setSel({ kind, p })} focus={focus} highlight={selectedEvent} onBounds={setBounds} />
        <div className="pointer-events-none absolute bottom-3 left-3 rounded-md border max-md:bottom-auto max-md:left-2 max-md:top-2 border-line bg-panel/90 px-2.5 py-1.5 text-[11px] text-muted">
          <span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-crit" />P0</span><span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-warn" />P1</span><span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-blue" />P2</span><span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-muted" />P3</span>
        </div>
      </div>
      <EventList rows={rows} unlocated={unlocated} loading={layers.isLoading} inView={inView} setInView={setInView} selected={selectedEvent} onPick={pick} />
    </div>
  );
}

/** The event feed beside the map: one row per event, newest first; a click flies the map to it and opens it. */
function EventList({ rows, unlocated, loading, inView, setInView, selected, onPick }: {
  rows: GeoJSON.Feature[]; unlocated: EventProps[]; loading: boolean; inView: boolean; setInView: (v: boolean) => void; selected: number | null; onPick: (f: GeoJSON.Feature) => void;
}) {
  return (
    <div className="order-3 flex w-full shrink-0 flex-col border-line bg-panel max-md:max-h-[80vh] md:order-none md:w-[340px] md:border-l">
      <div className="border-b border-line p-3">
        <div className="flex items-baseline justify-between"><h2 className="text-[13px] font-semibold">Events</h2><span className="text-[11px] tabular-nums text-faint">{rows.length} on map · {unlocated.length} without a place</span></div>
        <label className="mt-1.5 flex items-center gap-2 text-[11.5px] text-muted"><input type="checkbox" checked={inView} onChange={(e) => setInView(e.target.checked)} />Only events in the current map view</label>
      </div>
      <ul className="min-h-0 flex-1 overflow-y-auto">
        {loading && <li className="p-3 text-[12px] text-faint">Loading events…</li>}
        {!loading && rows.length === 0 && <li className="p-3 text-[12px] text-faint">No events match. Widen the time window in the top bar, clear the filters, or zoom out.</li>}
        {rows.map((f) => <EventRow key={String(f.properties?.id)} e={f.properties as EventProps} active={selected === f.properties?.id} onClick={() => onPick(f)} />)}
        {unlocated.length > 0 && (
          <li className="border-t border-line bg-panel-2 px-3 py-2">
            <details>
              <summary className="cursor-pointer text-[11.5px] text-muted">{unlocated.length} events name no place in their headline, so they are not on the map</summary>
              <ul className="mt-1">{unlocated.map((e) => <EventRow key={e.id} e={e} active={false} />)}</ul>
            </details>
          </li>
        )}
      </ul>
    </div>
  );
}

function EventRow({ e, active, onClick }: { e: EventProps; active: boolean; onClick?: () => void }) {
  const where = e.place ? `${e.place}${e.geo_precision === "country" ? " (country)" : e.geo_precision === "region" ? " (region)" : ""}` : "no place";
  return (
    <li onClick={onClick} className={`border-b border-line px-3 py-2 ${onClick ? "cursor-pointer hover:bg-panel-2" : ""} ${active ? "bg-panel-2" : ""}`}>
      <div className="flex flex-wrap items-center gap-1"><PriorityBadge p={e.priority} /><StatusBadge s={e.status} /><Badge>{e.event_type.replaceAll("_", " ")}</Badge>{e.data_origin !== "live" && <OriginBadge o={e.data_origin} />}</div>
      <Link href={`/events/${e.id}`} onClick={(ev) => ev.stopPropagation()} className="mt-1 block text-[12.5px] font-medium leading-snug hover:text-blue">{e.title}</Link>
      <p className="mt-0.5 text-[11px] text-faint">
        {where} · {ago(e.published_at)}{e.publisher ? <> · {e.url ? <a href={e.url} target="_blank" rel="noopener noreferrer" onClick={(ev) => ev.stopPropagation()} className="hover:text-blue">{e.publisher}</a> : e.publisher}</> : null}
        {(e.sources ?? 0) > 1 ? ` · ${e.sources} independent sources` : ""}
      </p>
    </li>
  );
}

function Selected({ sel, onClose }: { sel: { kind: string; p: Record<string, unknown> }; onClose: () => void }) {
  const p = sel.p as Record<string, string | number | boolean | null>;
  return (
    <div className="mt-4 rounded-md border border-line-strong bg-panel-2 p-3 text-[12.5px] max-md:fixed max-md:inset-x-2 max-md:bottom-20 max-md:z-[45] max-md:mt-0 max-md:max-h-[45vh] max-md:overflow-y-auto max-md:shadow-2xl">
      <div className="mb-1 flex items-center justify-between"><span className="text-[11px] uppercase tracking-wide text-faint">{sel.kind}</span><button onClick={onClose} className="text-[11px] text-faint hover:text-fg max-md:px-2 max-md:py-1 max-md:text-[13px]">close</button></div>
      {sel.kind === "events" && (<>
        <div className="flex flex-wrap gap-1"><PriorityBadge p={String(p.priority)} /><StatusBadge s={String(p.status)} /><Badge>{String(p.event_type)}</Badge><OriginBadge o={String(p.data_origin)} /></div>
        <Link href={`/events/${p.id}`} className="mt-1 block font-medium hover:text-blue">{String(p.title)}</Link>
        <p className="mt-1 text-[11.5px] text-faint">Location precision: {String(p.geo_precision)} · relevance {String(p.relevance)}</p>
        <Link href={`/scenario-builder?event=${p.id}`} className="mt-1.5 inline-block text-[12px] text-accent hover:underline">Build scenario from this event →</Link>
      </>)}
      {sel.kind === "companies" && (<><Link href={`/companies/${p.id}`} className="font-medium hover:text-blue">{String(p.name)}</Link><p className="text-[11.5px] text-muted">{String(p.company_type)} · relationship: {String(p.relationship)}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "projects" && (<><Link href={`/projects?focus=${p.id}`} className="font-medium hover:text-blue">{String(p.name)}</Link><p className="text-[11.5px] text-muted">{String(p.status)} · {String(p.risk_level)} risk · CAPEX {eurM(Number(p.capex_m_eur))}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "plants" && (<>
        <div className="font-medium">{String(p.name)}</div>
        <p className="text-[11.5px] text-muted">{String(p.fuel)} · {num(Number(p.capacity_mw))} MW · {String(p.country)}{p.commissioning_year ? ` · since ${p.commissioning_year}` : ""}</p>
        <p className="text-[11.5px] text-muted">Owner: {p.company_id ? <Link href={`/companies/${p.company_id}`} className="text-blue hover:underline">{String(p.company)}</Link> : String(p.owner ?? "not reported")}</p>
        <OriginBadge o="public_reference" /><p className="mt-1 text-[10.5px] text-faint">WRI Global Power Plant Database (2021), CC BY 4.0</p>
      </>)}
      {(sel.kind === "assets" || sel.kind === "lines") && (<><div className="font-medium">{String(p.name)}</div><p className="text-[11.5px] text-muted">{String(p.asset_type)}{p.voltage_kv ? ` · ${num(Number(p.voltage_kv))} kV` : ""}{p.capacity_mw ? ` · ${num(Number(p.capacity_mw))} MW` : ""} · {String(p.status)}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "relationships" && <p>{String(p.from)} → {String(p.to)} <span className="text-faint">({String(p.relation)})</span></p>}
    </div>
  );
}
