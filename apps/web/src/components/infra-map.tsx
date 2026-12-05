"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

export type FC = GeoJSON.FeatureCollection;
export type InfraData = { lines?: FC; links?: FC; substations?: FC; tyndp?: FC; plants?: FC; projects?: FC; events?: FC; datacentres?: FC };
export type InfraToggle = { lines: boolean; links: boolean; substations: boolean; tyndp: boolean; plants: boolean; projects: boolean; events: boolean; prices: boolean };
/** Scenario overlay: line id -> value shown on the line (MW change or % share) and its share of the rating. */
export type Impact = { values: Record<number, number>; pct?: Record<number, number>; unit: "MW" | "%"; bus?: { lon: number; lat: number } | null } | null;

export const KV_COLOR: Record<number, string> = { 380: "#22d3ee", 300: "#2dd4bf", 220: "#4f8cff" };
const KV_EXPR = ["match", ["get", "kv"], 380, KV_COLOR[380], 300, KV_COLOR[300], 220, KV_COLOR[220], "#64748b"] as unknown as maplibregl.ExpressionSpecification;
export const FUEL_COLOR: Record<string, string> = { Nuclear: "#a78bfa", Gas: "#f59e0b", Coal: "#78716c", Oil: "#57534e", Hydro: "#3b82f6", Wind: "#22d3ee", Solar: "#facc15", Biomass: "#65a30d", Waste: "#64748b", Storage: "#e879f9" };
const FUEL_EXPR = ["match", ["get", "fuel"], ...Object.entries(FUEL_COLOR).flat(), "#64748b"] as unknown as maplibregl.ExpressionSpecification;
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

export function InfraMap({ data, show, impact, prices, center, onSelect, onMapClick }: {
  data: InfraData; show: InfraToggle; impact?: Impact; prices?: Record<string, number | null>;
  center?: { lon: number; lat: number; z?: number } | null;
  onSelect: (kind: string, props: Record<string, unknown>, lngLat: { lng: number; lat: number }) => void;
  onMapClick?: (lngLat: { lng: number; lat: number }) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ data, show, impact, prices, onSelect, onMapClick });
  useEffect(() => { latest.current = { data, show, impact, prices, onSelect, onMapClick }; });

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#04070d" } }] },
      center: [center?.lon ?? 5.2, center?.lat ?? 50.6], zoom: center?.z ?? 5.6, minZoom: 3, maxZoom: 13, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");
    m.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Grid: ENTSO-E map extract via GridKit/PyPSA-Eur (CC BY 4.0) · Plants: WRI GPPD (CC BY 4.0) · Basemap: Natural Earth" }), "bottom-right");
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
      for (const k of ["lines", "links", "substations", "tyndp", "plants", "projects", "events", "impact", "impact-bus"]) m.addSource(k, { type: "geojson", data: EMPTY });

      m.addLayer({ id: "tyndp", type: "line", source: "tyndp", paint: { "line-color": "#f59e0b", "line-width": 2, "line-dasharray": [2, 2], "line-opacity": 0.8 } });
      m.addLayer({ id: "lines-glow", type: "line", source: "lines", filter: ["==", ["get", "status"], "in_service"], paint: { "line-color": KV_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 2, 9, 6], "line-opacity": 0.12, "line-blur": 3 } });
      m.addLayer({ id: "lines", type: "line", source: "lines", layout: { "line-cap": "round" }, paint: {
        "line-color": KV_EXPR, "line-width": ["interpolate", ["linear"], ["zoom"], 4, ["match", ["get", "kv"], 380, 1.1, 0.7], 9, ["match", ["get", "kv"], 380, 3, 2]],
        "line-opacity": ["case", ["==", ["get", "status"], "in_service"], 0.85, 0.45], "line-dasharray": ["case", ["==", ["get", "status"], "in_service"], ["literal", [1, 0]], ["literal", [2, 2]]] } });
      m.addLayer({ id: "links", type: "line", source: "links", paint: { "line-color": "#e879f9", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.4, 9, 3.5], "line-dasharray": [3, 1.5], "line-opacity": 0.9 } });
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
      m.addLayer({ id: "projects", type: "circle", source: "projects", paint: { "circle-radius": 8, "circle-color": "rgba(245,158,11,0.15)", "circle-stroke-color": "#f59e0b", "circle-stroke-width": 2 } });
      m.addLayer({ id: "events", type: "circle", source: "events", paint: { "circle-radius": 6, "circle-color": PRIORITY_COLOR, "circle-opacity": 0.35, "circle-stroke-color": PRIORITY_COLOR, "circle-stroke-width": 1.5 } });
      m.addLayer({ id: "impact-bus", type: "circle", source: "impact-bus", paint: { "circle-radius": 11, "circle-color": "rgba(139,124,246,0.25)", "circle-stroke-color": "#8b7cf6", "circle-stroke-width": 3 } });

      const clickable = ["substations", "plants", "projects", "events", "links", "lines", "tyndp", "impact"];
      for (const id of clickable) {
        m.on("mouseenter", id, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", id, () => (m.getCanvas().style.cursor = ""));
      }
      m.on("click", (e) => {
        const hits = m.queryRenderedFeatures(e.point, { layers: clickable.filter((l) => m.getLayer(l)) });
        const f = hits[0];
        if (f) latest.current.onSelect(f.layer.id === "impact" ? "lines" : f.layer.id, f.properties as Record<string, unknown>, e.lngLat);
        else latest.current.onMapClick?.(e.lngLat);
      });
      ready.current = true;
      apply();
    });
    function apply() {
      const mm = map.current;
      if (!ready.current || !mm) return;
      const { data: d, show: s, impact: im, prices: pr } = latest.current;
      const set = (k: string, fc: FC | undefined, on: boolean) => (mm.getSource(k) as GeoJSONSource | undefined)?.setData(on && fc ? fc : EMPTY);
      set("lines", d.lines, s.lines);
      set("links", d.links, s.links);
      set("substations", d.substations, s.substations);
      set("tyndp", d.tyndp, s.tyndp);
      set("plants", d.plants, s.plants);
      set("projects", d.projects, s.projects);
      set("events", d.events, s.events);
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

  useEffect(() => { (map.current as unknown as { __apply?: () => void } | null)?.__apply?.(); }, [data, show, impact, prices]);
  useEffect(() => {
    if (center && map.current) map.current.flyTo({ center: [center.lon, center.lat], zoom: center.z ?? Math.max(map.current.getZoom(), 8), speed: 1.4 });
  }, [center]);

  return <div ref={el} className="h-full w-full" />;
}
