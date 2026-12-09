"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";
import { attachHover, evidenceBadge, mw, originBadge, PRIORITY_TONE, statusBadge, TONE, type HoverBadge, type HoverItem } from "./map-hover";

export type FC = GeoJSON.FeatureCollection;
export type InfraData = { lines?: FC; links?: FC; substations?: FC; tyndp?: FC; plants?: FC; projects?: FC; events?: FC; companies?: FC; relationships?: FC; dataCentres?: FC; consumers?: FC };
/** Layer switches. Elia Group assets and Elia Group projects are their own layers; plants are split by fuel (see `fuels`). */
export type InfraToggle = { lines: boolean; links: boolean; substations: boolean; elia: boolean; eliaProjects: boolean; tyndp: boolean; partners: boolean; events: boolean; prices: boolean; dataCentres: boolean; bigPlants: boolean; consumers: boolean };
/** Plants at or above this size form the "Largest generators" layer, whatever the fuel filter. */
export const BIG_PLANT_MW = 1000;
/** Scenario overlay: line id -> value shown on the line (MW change or % share) and its share of the rating. */
export type Impact = { values: Record<number, number>; pct?: Record<number, number>; unit: "MW" | "%"; bus?: { lon: number; lat: number } | null } | null;

export const KV_COLOR: Record<number, string> = { 380: "#22d3ee", 300: "#2dd4bf", 220: "#4f8cff" };
const KV_EXPR = ["match", ["get", "kv"], 380, KV_COLOR[380], 300, KV_COLOR[300], 220, KV_COLOR[220], "#64748b"] as unknown as maplibregl.ExpressionSpecification;
/** Plant layers, as on OpenGridWorks: one per technology group. WRI fuels map to these groups via `fuelGroup`. */
export const FUEL_COLOR: Record<string, string> = { Nuclear: "#a78bfa", Gas: "#f59e0b", Coal: "#a8a29e", Oil: "#78716c", Hydro: "#3b82f6", Storage: "#e879f9", Wind: "#22d3ee", Solar: "#facc15", Bioenergy: "#65a30d", Other: "#64748b" };
export function fuelGroup(fuel: string): string {
  if (fuel in FUEL_COLOR) return fuel;
  if (fuel === "Biomass" || fuel === "Waste") return "Bioenergy";
  return "Other";
}
const FUEL_EXPR = ["match", ["get", "group"], ...Object.entries(FUEL_COLOR).flat(), "#64748b"] as unknown as maplibregl.ExpressionSpecification;
export const OPERATOR_COLOR: Record<string, string> = { Elia: "#fb923c", "50Hertz": "#a3e635" };
const OP_EXPR = ["match", ["get", "operator"], "Elia", OPERATOR_COLOR.Elia, "50Hertz", OPERATOR_COLOR["50Hertz"], "#94a3b8"] as unknown as maplibregl.ExpressionSpecification;
export const REL_COLOR: Record<string, string> = { self: "#fb923c", partner: "#34d399", supplier: "#60a5fa", customer: "#22d3ee", competitor: "#f59e0b", watch: "#a78bfa", none: "#64748b" };
const REL_EXPR = ["match", ["get", "relationship"], ...Object.entries(REL_COLOR).flat(), "#64748b"] as unknown as maplibregl.ExpressionSpecification;
const PRIORITY_COLOR = ["match", ["get", "priority"], "P0", "#f05252", "P1", "#e3a33b", "P2", "#4f8cff", "#8f9bb0"] as unknown as maplibregl.ExpressionSpecification;
// world-atlas numeric ISO ids for the price zones we receive.
const ISO_NUM: Record<string, string> = { BE: "056", NL: "528", DE: "276", FR: "250", GB: "826", LU: "442" };
const EMPTY: FC = { type: "FeatureCollection", features: [] };

/** Price colour ramp, EUR/MWh: low = teal, high = magenta (OpenGridWorks-like neon on dark). */
export function priceColor(p: number | null | undefined) {
  if (p == null) return "#1a2436";
  const stops: [number, string][] = [[0, "#0f766e"], [50, "#0891b2"], [90, "#6366f1"], [130, "#a855f7"], [200, "#db2777"]];
  for (let i = stops.length - 1; i >= 0; i--) if (p >= stops[i][0]) return stops[i][1];
  return "#134e4a";
}

const GRID_SOURCE: HoverBadge = { label: "ENTSO-E map · GridKit", color: TONE.cyan, title: "ENTSO-E grid map extract via GridKit / PyPSA-Eur, CC BY 4.0" };
const PROJECT_KIND: Record<string, string> = { offshore_hub: "Offshore hub", interconnector: "Interconnector", onshore_hvdc: "Onshore HVDC", onshore_line: "Onshore line", new_line: "New line", upgrade: "Upgrade" };
const cap = (s: unknown) => String(s ?? "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const opBadge = (op: unknown): HoverBadge[] => (op ? [{ label: String(op), color: OPERATOR_COLOR[String(op)] ?? TONE.accent, title: "Elia Group operator (assigned by location, approximate)" }] : []);
const compact = (xs: (HoverBadge | null | undefined | false)[]) => xs.filter(Boolean) as HoverBadge[];

/** What the hover card says about one feature of the infrastructure map, with its source. */
export function describe(layer: string, p: Record<string, unknown>): HoverItem | null {
  switch (layer) {
    case "substations": case "elia-subs":
      return { key: `sub:${p.id}`, title: String(p.name ?? "Substation"), value: p.kv ? `${p.kv} kV` : undefined, accent: KV_COLOR[Number(p.kv)] ?? TONE.cyan,
        badges: compact([statusBadge(p.status), ...opBadge(p.operator), p.country ? { label: String(p.country) } : null]), source: GRID_SOURCE };
    case "lines": case "elia-lines": case "impact": {
      const link = p.mw != null && p.kv == null && layer === "elia-lines";
      return { key: `${link ? "link" : "line"}:${p.id}`, title: String(p.name ?? (link ? "HVDC link" : "Line")), value: link ? mw(p.mw) : p.kv ? `${p.kv} kV` : undefined,
        accent: link ? "#e879f9" : KV_COLOR[Number(p.kv)] ?? TONE.cyan,
        badges: compact([statusBadge(p.status), ...opBadge(p.operator), p.km ? { label: `${Number(p.km).toFixed(0)} km` } : null, p.delta != null ? { label: String(p.label), color: TONE.accent, title: "Scenario result (model screening)" } : null]), source: GRID_SOURCE };
    }
    case "links":
      return { key: `link:${p.id}`, title: String(p.name ?? "HVDC link"), value: mw(p.mw), accent: "#e879f9",
        badges: compact([statusBadge(p.status), ...opBadge(p.operator), p.km ? { label: `${Number(p.km).toFixed(0)} km` } : null]), source: GRID_SOURCE };
    case "plants": case "big-plants": {
      const g = String(p.group ?? fuelGroup(String(p.fuel)));
      return { key: `plant:${p.id}`, title: String(p.name ?? "Power plant"), value: mw(p.capacity_mw), accent: FUEL_COLOR[g],
        badges: compact([{ label: String(p.fuel ?? g), color: FUEL_COLOR[g] }, { label: "Operating (2021)", color: TONE.ok, title: "Listed as operating in the WRI database, data to 2021" }, p.country ? { label: String(p.country) } : null]),
        source: { label: "WRI GPPD", color: TONE.muted, title: "Global Power Plant Database (WRI, 2021), CC BY 4.0" } };
    }
    case "projects":
      return { key: `project:${p.key}`, title: String(p.name), accent: "#f59e0b",
        badges: compact([statusBadge(p.stage), { label: PROJECT_KIND[String(p.kind)] ?? cap(p.kind) }, Number(p.events) > 0 ? { label: `${p.events} events (90 d)`, color: TONE.blue } : null]),
        source: { label: "Elia project pages", color: OPERATOR_COLOR.Elia, title: "Public reference (elia.be, TYNDP, EU PCI list); stage as publicly reported" } };
    case "tyndp": case "elia-tyndp":
      return { key: `tyndp:${p.id}`, title: `TYNDP project ${p.tyndp_id ?? ""}`.trim() + (p.kind ? ` · ${PROJECT_KIND[String(p.kind)] ?? cap(p.kind)}` : ""), value: p.kv ? `${p.kv} kV` : undefined, accent: "#94a3b8",
        badges: compact([statusBadge(p.status), ...opBadge(p.operator), p.build_year ? { label: `Built ${p.build_year}` } : null]),
        source: { label: "ENTSO-E TYNDP 2020", color: TONE.muted } };
    case "companies":
      return { key: `company:${p.id}`, title: String(p.name), accent: REL_COLOR[String(p.relationship)] ?? TONE.muted,
        badges: compact([{ label: cap(p.relationship), color: REL_COLOR[String(p.relationship)] }, p.country ? { label: String(p.country) } : null]), source: originBadge(p.data_origin) ?? undefined };
    case "events":
      return { key: `event:${p.id}`, title: String(p.title), accent: PRIORITY_TONE[String(p.priority)] ?? TONE.muted,
        badges: compact([p.priority ? { label: String(p.priority), color: PRIORITY_TONE[String(p.priority)] } : null, evidenceBadge(p.status)]), source: originBadge(p.data_origin) ?? undefined };
    case "data-centres":
      return { key: `dc:${p.id}`, title: String(p.name ?? "Data centre (unnamed)"), value: mw(p.mw), accent: "#67e8f9",
        badges: compact([statusBadge(p.status), p.operator && p.operator !== p.name ? { label: String(p.operator), color: TONE.accent } : null, p.country ? { label: String(p.country) } : null]),
        source: p.source === "OpenStreetMap" ? { label: "OpenStreetMap", color: TONE.ok, title: "© OpenStreetMap contributors, ODbL 1.0" }
          : { label: "Curated public ref.", color: TONE.warn, title: "Shown until the OpenStreetMap snapshot loads; approximate location" } };
    case "consumers":
      return { key: `consumer:${p.id}`, title: String(p.name), accent: "#f472b6",
        badges: compact([{ label: String(p.sector), color: "#f472b6" }, { label: "Demand not published", color: TONE.muted, title: "Site-level electricity use is not public; listed as a known energy-intensive site" },
          { label: "Location approx.", color: TONE.muted, title: String(p.location ?? "") }]),
        source: { label: "Curated public ref.", color: TONE.warn, title: String(p.basis ?? "") } };
  }
  return null;
}

export function InfraMap({ data, show, fuels, impact, prices, center, onSelect, onMapClick }: {
  data: InfraData; show: InfraToggle; fuels: string[]; impact?: Impact; prices?: Record<string, number | null>;
  center?: { lon: number; lat: number; z?: number } | null;
  onSelect: (kind: string, props: Record<string, unknown>, lngLat: { lng: number; lat: number }) => void;
  onMapClick?: (lngLat: { lng: number; lat: number }) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ data, show, fuels, impact, prices, onSelect, onMapClick });
  useEffect(() => { latest.current = { data, show, fuels, impact, prices, onSelect, onMapClick }; });

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#04070d" } }] },
      center: [center?.lon ?? 5.2, center?.lat ?? 50.6], zoom: center?.z ?? 5.6, minZoom: 3, maxZoom: 13, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");
    m.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Grid: ENTSO-E map extract via GridKit/PyPSA-Eur (CC BY 4.0) · Plants: WRI GPPD (CC BY 4.0) · Data centres: © OpenStreetMap contributors (ODbL) · Basemap: Natural Earth" }), "bottom-right");
    // Start with the attribution folded into its (i) button so it does not cover the map.
    m.once("load", () => m.getContainer().querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
    map.current = m;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      const countries = feature(world, world.objects.countries) as GeoJSON.FeatureCollection;
      m.addSource("countries", { type: "geojson", data: countries, promoteId: "id" } as maplibregl.GeoJSONSourceSpecification);
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0a111d" } });
      m.addLayer({ id: "price-fill", type: "fill", source: "countries", paint: { "fill-color": ["coalesce", ["feature-state", "color"], "#0a111d"], "fill-opacity": ["case", ["boolean", ["feature-state", "priced"], false], 0.32, 0] } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#2a3650", "line-width": 0.8 } });
      for (const k of ["lines", "links", "substations", "tyndp", "elia-tyndp", "elia-lines", "elia-subs", "plants", "projects", "relationships", "companies", "events", "impact", "impact-bus", "data-centres", "big-plants", "consumers"]) m.addSource(k, { type: "geojson", data: EMPTY });

      m.addLayer({ id: "tyndp", type: "line", source: "tyndp", paint: { "line-color": "#94a3b8", "line-width": 1.6, "line-dasharray": [2, 2], "line-opacity": 0.7 } });
      m.addLayer({ id: "elia-tyndp", type: "line", source: "elia-tyndp", paint: { "line-color": OP_EXPR, "line-width": 2.6, "line-dasharray": [2, 1.5], "line-opacity": 0.95 } });
      m.addLayer({ id: "lines-glow", type: "line", source: "lines", filter: ["==", ["get", "status"], "in_service"], paint: { "line-color": KV_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 2, 9, 6], "line-opacity": 0.12, "line-blur": 3 } });
      m.addLayer({ id: "lines", type: "line", source: "lines", layout: { "line-cap": "round" }, paint: {
        "line-color": KV_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, ["match", ["get", "kv"], 380, 1.1, 0.7], 9, ["match", ["get", "kv"], 380, 3, 2]],
        "line-opacity": ["case", ["==", ["get", "status"], "in_service"], 0.85, 0.45], "line-dasharray": ["case", ["==", ["get", "status"], "in_service"], ["literal", [1, 0]], ["literal", [2, 2]]] } });
      m.addLayer({ id: "links", type: "line", source: "links", paint: { "line-color": "#e879f9", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.4, 9, 3.5], "line-dasharray": [3, 1.5], "line-opacity": 0.9 } });
      m.addLayer({ id: "elia-glow", type: "line", source: "elia-lines", paint: { "line-color": OP_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 4, 9, 12], "line-opacity": 0.18, "line-blur": 4 } });
      m.addLayer({ id: "elia-lines", type: "line", source: "elia-lines", layout: { "line-cap": "round" }, paint: { "line-color": OP_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.6, 9, 4],
        "line-opacity": 0.95, "line-dasharray": ["case", ["==", ["get", "status"], "in_service"], ["literal", [1, 0]], ["literal", [2, 2]]] } });
      m.addLayer({ id: "relationships", type: "line", source: "relationships", paint: { "line-color": "#34d399", "line-width": 1, "line-opacity": 0.35, "line-dasharray": [1, 2] } });
      m.addLayer({ id: "impact", type: "line", source: "impact", layout: { "line-cap": "round" }, paint: {
        "line-color": ["interpolate", ["linear"], ["get", "pct"], 0, "#22d3ee", 5, "#facc15", 15, "#f97316", 30, "#f05252"],
        "line-width": ["interpolate", ["linear"], ["get", "pct"], 0, 2, 10, 5, 30, 9], "line-opacity": 0.95, "line-blur": 0.5 } });
      m.addLayer({ id: "impact-label", type: "symbol", source: "impact", minzoom: 6.5, layout: { "symbol-placement": "line-center", "text-field": ["get", "label"], "text-size": 11, "text-font": ["Open Sans Regular"] },
        paint: { "text-color": "#e5eaf2", "text-halo-color": "#04070d", "text-halo-width": 1.5 } });
      m.addLayer({ id: "plants", type: "circle", source: "plants", paint: {
        "circle-radius": ["interpolate", ["linear"], ["get", "capacity_mw"], 50, 2.5, 1000, 6, 4000, 13], "circle-color": FUEL_EXPR, "circle-opacity": 0.55,
        "circle-stroke-color": FUEL_EXPR, "circle-stroke-width": 1, "circle-stroke-opacity": 0.9 } });
      m.addLayer({ id: "substations", type: "circle", source: "substations", minzoom: 5, paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "kv"], 380, 2.2, 1.6], 10, ["match", ["get", "kv"], 380, 6, 4.5]],
        "circle-color": "#f8fafc", "circle-opacity": 0.9, "circle-stroke-color": KV_EXPR, "circle-stroke-width": 1.2 } });
      m.addLayer({ id: "elia-subs", type: "circle", source: "elia-subs", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 2.4, 10, 7], "circle-color": "#04070d", "circle-stroke-color": OP_EXPR, "circle-stroke-width": 2 } });
      m.addLayer({ id: "companies", type: "circle", source: "companies", paint: { "circle-radius": 6, "circle-color": REL_EXPR, "circle-opacity": 0.25, "circle-stroke-color": REL_EXPR, "circle-stroke-width": 2 } });
      m.addLayer({ id: "companies-label", type: "symbol", source: "companies", minzoom: 5.5, layout: { "text-field": ["get", "name"], "text-size": 10.5, "text-offset": [0, 1.2], "text-anchor": "top", "text-font": ["Open Sans Regular"] },
        paint: { "text-color": "#cbd5e1", "text-halo-color": "#04070d", "text-halo-width": 1.2 } });
      m.addLayer({ id: "projects", type: "circle", source: "projects", paint: { "circle-radius": 8, "circle-color": "rgba(245,158,11,0.15)", "circle-stroke-color": "#f59e0b", "circle-stroke-width": 2 } });
      // Largest generators (>= 1 GW, any fuel): a wide ring in the fuel colour around the plant dot.
      m.addLayer({ id: "big-plants", type: "circle", source: "big-plants", paint: {
        "circle-radius": ["interpolate", ["linear"], ["get", "capacity_mw"], 1000, 9, 3000, 15, 6000, 22], "circle-color": FUEL_EXPR, "circle-opacity": 0.12,
        "circle-stroke-color": FUEL_EXPR, "circle-stroke-width": 2, "circle-stroke-opacity": 0.95 } });
      // Large consumers (curated): pink rings with a dark centre.
      m.addLayer({ id: "consumers", type: "circle", source: "consumers", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 4, 10, 9], "circle-color": "#04070d", "circle-stroke-color": "#f472b6", "circle-stroke-width": 2.4 } });
      // Data centres: white points with a cyan glow, as large loads stand out on OpenGridWorks.
      m.addLayer({ id: "data-centres-glow", type: "circle", source: "data-centres", paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 5, 10, 12], "circle-color": "#22d3ee", "circle-opacity": 0.18, "circle-blur": 0.8 } });
      m.addLayer({ id: "data-centres", type: "circle", source: "data-centres", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 2.2, 10, 5.5], "circle-color": ["match", ["get", "status"], "existing", "#f8fafc", "#04070d"],
        "circle-stroke-color": "#67e8f9", "circle-stroke-width": 1.4 } });
      m.addLayer({ id: "events", type: "circle", source: "events", paint: { "circle-radius": 6, "circle-color": PRIORITY_COLOR, "circle-opacity": 0.35, "circle-stroke-color": PRIORITY_COLOR, "circle-stroke-width": 1.5 } });
      m.addLayer({ id: "impact-bus", type: "circle", source: "impact-bus", paint: { "circle-radius": 11, "circle-color": "rgba(139,124,246,0.25)", "circle-stroke-color": "#8b7cf6", "circle-stroke-width": 3 } });

      const clickable = ["consumers", "data-centres", "big-plants", "elia-subs", "substations", "plants", "projects", "companies", "events", "links", "elia-lines", "lines", "elia-tyndp", "tyndp", "impact"];
      const kindOf: Record<string, string> = { "big-plants": "plants", impact: "lines", "elia-subs": "substations", "elia-tyndp": "tyndp", "elia-lines": "elia-lines" };
      for (const id of clickable) {
        m.on("mouseenter", id, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", id, () => (m.getCanvas().style.cursor = ""));
      }
      attachHover(m, clickable, describe);
      m.on("click", (e) => {
        const hits = m.queryRenderedFeatures(e.point, { layers: clickable.filter((l) => m.getLayer(l)) });
        const f = hits[0];
        if (f) {
          const props = f.properties as Record<string, unknown>;
          // Elia lines carry both AC lines and HVDC links; links have an "mw" field.
          const kind = f.layer.id === "elia-lines" ? (props.mw != null && props.kv == null ? "links" : "lines") : kindOf[f.layer.id] ?? f.layer.id;
          latest.current.onSelect(kind, props, e.lngLat);
        }
        else latest.current.onMapClick?.(e.lngLat);
      });
      ready.current = true;
      apply();
    });
    function apply() {
      const mm = map.current;
      if (!ready.current || !mm) return;
      const { data: d, show: s, fuels: fu, impact: im, prices: pr } = latest.current;
      const set = (k: string, fc: FC | undefined, on: boolean) => (mm.getSource(k) as GeoJSONSource | undefined)?.setData(on && fc ? fc : EMPTY);
      set("lines", d.lines, s.lines);
      set("links", d.links, s.links);
      set("substations", d.substations, s.substations);
      const byOp = (fc: FC | undefined, elia: boolean) => fc && ({ type: "FeatureCollection", features: fc.features.filter((f) => !!(f.properties as { operator?: string | null }).operator === elia) } as FC);
      set("tyndp", byOp(d.tyndp, false), s.tyndp);
      set("elia-tyndp", byOp(d.tyndp, true), s.eliaProjects);
      set("elia-lines", d.lines && d.links && { type: "FeatureCollection", features: [...(byOp(d.lines, true)?.features ?? []), ...(byOp(d.links, true)?.features ?? [])] }, s.elia);
      set("elia-subs", byOp(d.substations, true), s.elia);
      set("plants", d.plants && { type: "FeatureCollection", features: d.plants.features.filter((f) => fu.includes(String((f.properties as { group?: string }).group))) }, fu.length > 0);
      set("projects", d.projects, s.eliaProjects);
      set("companies", d.companies, s.partners);
      set("relationships", d.relationships, s.partners);
      set("events", d.events, s.events);
      set("data-centres", d.dataCentres, s.dataCentres);
      set("consumers", d.consumers, s.consumers);
      set("big-plants", d.plants && { type: "FeatureCollection", features: d.plants.features.filter((f) => Number((f.properties as { capacity_mw?: number }).capacity_mw) >= BIG_PLANT_MW) }, s.bigPlants);
      mm.setLayoutProperty("lines-glow", "visibility", s.lines ? "visible" : "none");
      // Scenario overlay: copy the affected line geometries with their values.
      if (im && d.lines) {
        const feats = d.lines.features.filter((f) => im.values[(f.properties as { id: number }).id] !== undefined).map((f) => {
          const id = (f.properties as { id: number }).id;
          const v = im.values[id];
          const pct = Math.abs(im.pct?.[id] ?? (im.unit === "%" ? v : 0));
          return { ...f, properties: { ...f.properties, delta: v, pct, label: im.unit === "MW" ? `${v > 0 ? "+" : ""}${Math.round(v)} MW` : `${Math.round(v)}%` } };
        });
        set("impact", { type: "FeatureCollection", features: feats }, true);
      } else set("impact", EMPTY, false);
      set("impact-bus", im?.bus ? { type: "FeatureCollection", features: [{ type: "Feature", geometry: { type: "Point", coordinates: [im.bus.lon, im.bus.lat] }, properties: {} }] } : EMPTY, true);
      for (const [cc, iso] of Object.entries(ISO_NUM)) {
        const p = pr?.[cc];
        mm.setFeatureState({ source: "countries", id: iso }, { priced: s.prices && p != null, color: priceColor(p) });
      }
    }
    (m as unknown as { __apply: () => void }).__apply = apply;
    return () => { m.remove(); map.current = null; ready.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { (map.current as unknown as { __apply?: () => void } | null)?.__apply?.(); }, [data, show, fuels, impact, prices]);
  useEffect(() => {
    if (center && map.current) map.current.flyTo({ center: [center.lon, center.lat], zoom: center.z ?? Math.max(map.current.getZoom(), 8), speed: 1.4 });
  }, [center]);

  return <div ref={el} className="h-full w-full" />;
}
