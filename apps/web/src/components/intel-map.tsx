"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";
import { attachHover, evidenceBadge, mw, originBadge, PRIORITY_TONE, statusBadge, TONE, type HoverBadge, type HoverItem } from "./map-hover";

export type Layers = Record<string, GeoJSON.FeatureCollection>;
/** Where to move the map: a view preset or one event. ``key`` changes on every request so the same place can be asked for twice. */
export type Focus = { center: [number, number]; zoom: number; key: number };
export type Bounds = { west: number; south: number; east: number; north: number };
export type Toggle = { events: boolean; companies: boolean; relationships: boolean; assets: boolean; lines: boolean; projects: boolean; plants: boolean };

export const FUEL_COLOR: Record<string, string> = { Nuclear: "#a78bfa", Gas: "#f59e0b", Coal: "#78716c", Oil: "#57534e", Hydro: "#3b82f6", Wind: "#22d3ee", Solar: "#facc15", Biomass: "#65a30d", Waste: "#64748b", Storage: "#94a3b8" };

const PRIORITY_COLOR = ["match", ["get", "priority"], "P0", "#f05252", "P1", "#e3a33b", "P2", "#4f8cff", "#8f9bb0"] as unknown as maplibregl.ExpressionSpecification;
const PRECISION_RADIUS = ["match", ["get", "geo_precision"], "exact", 6, "city", 7, "region", 14, "country", 22, 26] as unknown as maplibregl.ExpressionSpecification;
// Severity (1-5) sets the size of precisely located events; vague locations keep their wide, faint halo.
const EVENT_RADIUS = ["max", PRECISION_RADIUS, ["+", 3, ["*", 1.8, ["coalesce", ["get", "severity"], 1]]]] as unknown as maplibregl.ExpressionSpecification;
const FUEL_EXPR = ["match", ["get", "fuel"], ...Object.entries({ Nuclear: "#a78bfa", Gas: "#f59e0b", Coal: "#78716c", Oil: "#57534e", Hydro: "#3b82f6", Wind: "#22d3ee", Solar: "#facc15", Biomass: "#65a30d" }).flat(), "#64748b"] as unknown as maplibregl.ExpressionSpecification;
const PRECISION_OPACITY = ["match", ["get", "geo_precision"], "exact", 0.9, "city", 0.85, "region", 0.35, 0.22] as unknown as maplibregl.ExpressionSpecification;

const cap = (s: unknown) => String(s ?? "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const compact = (xs: (HoverBadge | null | undefined | false)[]) => xs.filter(Boolean) as HoverBadge[];

/** Hover card content for the Global Intelligence Map. Unverified events say so in the card. */
function describeIntel(layer: string, p: Record<string, unknown>): HoverItem | null {
  const origin = originBadge(p.data_origin) ?? undefined;
  switch (layer) {
    case "events-cluster": {
      const n = Number(p.point_count), p0 = Number(p.p0 ?? 0), p1 = Number(p.p1 ?? 0);
      return { key: `cluster:${p.cluster_id}`, title: `${n} events here`, accent: p0 ? TONE.crit : p1 ? TONE.warn : TONE.blue,
        badges: compact([p0 ? { label: `${p0} × P0`, color: TONE.crit } : null, p1 ? { label: `${p1} × P1`, color: TONE.warn } : null, { label: "Click to zoom in", color: TONE.muted }]) };
    }
    case "events":
      return { key: `event:${p.id}`, title: String(p.title), accent: PRIORITY_TONE[String(p.priority)] ?? TONE.muted,
        badges: compact([p.priority ? { label: String(p.priority), color: PRIORITY_TONE[String(p.priority)] } : null, evidenceBadge(p.status), p.event_type ? { label: cap(p.event_type) } : null,
          p.geo_precision && p.geo_precision !== "exact" ? { label: `Located: ${p.geo_precision}`, title: "How precisely the event could be placed" } : null]), source: origin };
    case "companies":
      return { key: `company:${p.id}`, title: String(p.name), accent: TONE.accent, badges: compact([p.relationship ? { label: cap(p.relationship) } : null, p.company_type ? { label: cap(p.company_type) } : null]), source: origin };
    case "projects":
      return { key: `project:${p.id}`, title: String(p.name), accent: p.risk_level === "high" ? TONE.crit : p.risk_level === "medium" ? TONE.warn : TONE.ok,
        badges: compact([statusBadge(p.status), p.risk_level ? { label: `${cap(p.risk_level)} risk` } : null, p.capex_m_eur ? { label: `€${p.capex_m_eur} m capex` } : null]), source: origin };
    case "assets": case "lines":
      return { key: `asset:${p.id}`, title: String(p.name), value: mw(p.capacity_mw) ?? (p.voltage_kv ? `${p.voltage_kv} kV` : undefined), accent: TONE.cyan,
        badges: compact([statusBadge(p.status), p.asset_type ? { label: cap(p.asset_type) } : null]), source: origin };
    case "plants":
      return { key: `plant:${p.id ?? p.name}`, title: String(p.name), value: mw(p.capacity_mw), accent: FUEL_COLOR[String(p.fuel)] ?? TONE.muted,
        badges: compact([p.fuel ? { label: String(p.fuel), color: FUEL_COLOR[String(p.fuel)] } : null]), source: { label: "WRI GPPD", color: TONE.muted, title: "Global Power Plant Database (WRI, 2021), CC BY 4.0" } };
  }
  return null;
}

/** MapLibre map with a bundled Natural Earth basemap (no external tile server). */
export function IntelMap({ data, show, onSelect, focus, highlight, onBounds }: {
  data?: Layers; show: Toggle; onSelect: (kind: string, props: Record<string, unknown>) => void;
  focus?: Focus; highlight?: number | null; onBounds?: (b: Bounds) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ data, show, onSelect, onBounds });
  useEffect(() => { latest.current = { data, show, onSelect, onBounds }; });

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      // Opens on the whole world: the map is global; Europe and Belgium are one click away.
      center: [15, 25], zoom: 0.9, minZoom: 0.6, maxZoom: 10, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ customAttribution: "Basemap: Natural Earth via world-atlas" }), "bottom-right");
    map.current = m;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      const countries = feature(world, world.objects.countries) as GeoJSON.FeatureCollection;
      m.addSource("countries", { type: "geojson", data: countries });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0e1626" } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#22304a", "line-width": 0.7 } });
      for (const k of ["plants", "lines", "relationships", "assets", "projects", "companies"]) m.addSource(k, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      // Events cluster at low zoom (count -> size; red when any P0 inside), split apart as you zoom in.
      m.addSource("events", { type: "geojson", data: { type: "FeatureCollection", features: [] }, cluster: true, clusterRadius: 36, clusterMaxZoom: 6,
        clusterProperties: { p0: ["+", ["case", ["==", ["get", "priority"], "P0"], 1, 0]], p1: ["+", ["case", ["==", ["get", "priority"], "P1"], 1, 0]] } });
      m.addLayer({ id: "plants", type: "circle", source: "plants", paint: { "circle-radius": ["interpolate", ["linear"], ["get", "capacity_mw"], 50, 2, 1000, 4.5, 4000, 8], "circle-color": FUEL_EXPR, "circle-opacity": 0.75, "circle-stroke-color": "#060a12", "circle-stroke-width": 0.6 } });
      m.addLayer({ id: "lines", type: "line", source: "lines", paint: { "line-color": "#22c3d6", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1, 8, 2.5], "line-opacity": 0.55 } });
      m.addLayer({ id: "relationships", type: "line", source: "relationships", paint: { "line-color": "#8b7cf6", "line-width": 1.2, "line-dasharray": [3, 2], "line-opacity": 0.7 } });
      m.addLayer({ id: "assets", type: "circle", source: "assets", paint: { "circle-radius": 3.5, "circle-color": "#22c3d6", "circle-stroke-color": "#060a12", "circle-stroke-width": 1 } });
      m.addLayer({ id: "projects", type: "circle", source: "projects", paint: { "circle-radius": 6, "circle-color": "transparent", "circle-stroke-color": ["match", ["get", "risk_level"], "high", "#f05252", "medium", "#e3a33b", "#3fb950"], "circle-stroke-width": 2 } });
      m.addLayer({ id: "companies", type: "circle", source: "companies", paint: { "circle-radius": 4.5, "circle-color": ["match", ["get", "relationship"], "self", "#8b7cf6", "supplier", "#4f8cff", "partner", "#22c3d6", "competitor", "#e3a33b", "#8f9bb0"], "circle-stroke-color": "#060a12", "circle-stroke-width": 1.2 } });
      m.addLayer({ id: "events-cluster", type: "circle", source: "events", filter: ["has", "point_count"], paint: {
        "circle-radius": ["interpolate", ["linear"], ["get", "point_count"], 2, 11, 10, 17, 40, 26],
        "circle-color": ["case", [">", ["get", "p0"], 0], "#f05252", [">", ["get", "p1"], 0], "#e3a33b", "#4f8cff"], "circle-opacity": 0.35,
        "circle-stroke-color": ["case", [">", ["get", "p0"], 0], "#f05252", [">", ["get", "p1"], 0], "#e3a33b", "#4f8cff"], "circle-stroke-width": 1.5 } });
      m.addLayer({ id: "events", type: "circle", source: "events", filter: ["!", ["has", "point_count"]], paint: { "circle-radius": EVENT_RADIUS, "circle-color": PRIORITY_COLOR, "circle-opacity": PRECISION_OPACITY, "circle-stroke-color": PRIORITY_COLOR, "circle-stroke-width": 1.2, "circle-stroke-opacity": 0.9 } });
      // The event picked in the list: a white ring on top (an unclustered copy, so it shows at any zoom).
      m.addSource("events-highlight", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "events-highlight", type: "circle", source: "events-highlight", paint: { "circle-radius": 11, "circle-color": "transparent", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.2 } });
      const report = () => { const b = m.getBounds(); latest.current.onBounds?.({ west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() }); };
      m.on("moveend", report);
      report();
      m.on("click", "events-cluster", async (e) => {
        const f = e.features?.[0];
        if (!f) return;
        const zoom = await (m.getSource("events") as GeoJSONSource).getClusterExpansionZoom(f.properties?.cluster_id as number);
        m.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom });
      });
      for (const id of ["events-cluster", "plants"]) {
        m.on("mouseenter", id, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", id, () => (m.getCanvas().style.cursor = ""));
      }
      m.on("click", "plants", (e) => { const f = e.features?.[0]; if (f) latest.current.onSelect("plants", f.properties as Record<string, unknown>); });
      for (const id of ["events", "companies", "projects", "assets", "lines", "relationships"]) {
        m.on("click", id, (e) => { const f = e.features?.[0]; if (f) latest.current.onSelect(id, f.properties as Record<string, unknown>); });
        m.on("mouseenter", id, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", id, () => (m.getCanvas().style.cursor = ""));
      }
      attachHover(m, ["events-cluster", "events", "companies", "projects", "assets", "plants", "lines"], describeIntel);
      ready.current = true;
      apply();
    });
    function apply() {
      const { data: d, show: s } = latest.current;
      if (!ready.current || !map.current) return;
      for (const k of Object.keys(s) as (keyof Toggle)[]) {
        (map.current.getSource(k) as GeoJSONSource | undefined)?.setData(d?.[k] ?? { type: "FeatureCollection", features: [] });
        map.current.setLayoutProperty(k, "visibility", s[k] ? "visible" : "none");
        if (k === "events") map.current.setLayoutProperty("events-cluster", "visibility", s[k] ? "visible" : "none");
      }
    }
    (m as unknown as { __apply: () => void }).__apply = apply;
    return () => { m.remove(); map.current = null; ready.current = false; };
  }, []);

  useEffect(() => { (map.current as unknown as { __apply?: () => void } | null)?.__apply?.(); }, [data, show]);

  useEffect(() => {
    if (focus && map.current) map.current.flyTo({ center: focus.center, zoom: focus.zoom, duration: 900 });
  }, [focus]);

  useEffect(() => {
    const m = map.current;
    const set = () => {
      const f = highlight == null ? undefined : latest.current.data?.events?.features.find((x) => x.properties?.id === highlight);
      (m?.getSource("events-highlight") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: f ? [f] : [] });
    };
    if (m && ready.current) set();
    else m?.once("load", set);
  }, [highlight, data]);

  return <div ref={el} className="h-full w-full" />;
}
