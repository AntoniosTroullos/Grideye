"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

/** ISO 3166 numeric ids used by world-atlas for the modelled zones. */
const ZONE_ISO: Record<string, string> = { BE: "056", DE: "276", NL: "528", FR: "250", GB: "826" };

export type ZoneInfo = { label: string; lat: number; lon: number; modelled: boolean };
export type LinkInfo = { key: string; from: string; to: string; capacity_mw: number; kind: string; label: string };
export type MapHour = {
  values: Record<string, number | null>; // zone -> price (EUR/MWh) or carbon intensity (gCO2/kWh)
  flows: Record<string, number>; // link key -> MW, positive = from -> to
  capacity: Record<string, number>; // link key -> MW in this scenario
};
export type Metric = "price" | "carbon";

/** Colour ramps (no red: red is reserved for critical alerts). */
export const RAMP: Record<Metric, { stops: [number, string][]; unit: string; label: string }> = {
  price: { stops: [[0, "#2b4c9b"], [50, "#3a8fb7"], [90, "#7cc4a4"], [130, "#e8d27a"], [200, "#f0a03c"], [400, "#b5651d"]], unit: "EUR/MWh", label: "Model price" },
  carbon: { stops: [[0, "#1f8a5a"], [100, "#59b36b"], [250, "#c9c25a"], [400, "#d98c3a"], [600, "#8a5a3a"]], unit: "gCO2/kWh", label: "Carbon intensity" },
};

export function colorFor(metric: Metric, v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "#1a2436";
  const s = RAMP[metric].stops;
  if (v <= s[0][0]) return s[0][1];
  for (let i = 1; i < s.length; i++) {
    if (v <= s[i][0]) {
      const [a, ca] = s[i - 1];
      const [b, cb] = s[i];
      return mix(ca, cb, (v - a) / (b - a));
    }
  }
  return s[s.length - 1][1];
}

function mix(a: string, b: string, t: number) {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((x, i) => Math.round(x + (pb[i] - x) * t).toString(16).padStart(2, "0")).join("")}`;
}

/** Arrow geometry: a line between zone centres oriented with the flow, and an arrowhead near its middle. */
function flowFeatures(zones: Record<string, ZoneInfo>, links: LinkInfo[], hour: MapHour) {
  const lines: GeoJSON.Feature[] = [];
  const heads: GeoJSON.Feature[] = [];
  for (const l of links) {
    const a = zones[l.from], b = zones[l.to];
    if (!a || !b) continue;
    const f = hour.flows[l.key] ?? 0;
    const cap = hour.capacity[l.key] ?? l.capacity_mw;
    const [s, e] = f >= 0 ? [a, b] : [b, a];
    const util = cap > 0 ? Math.min(1, Math.abs(f) / cap) : 0;
    const props = { key: l.key, util, gw: Math.abs(f) / 1000, out: cap <= 0, kind: l.kind };
    lines.push({ type: "Feature", properties: props, geometry: { type: "LineString", coordinates: [[s.lon, s.lat], [e.lon, e.lat]] } });
    if (cap > 0 && Math.abs(f) > 1) {
      const mx = s.lon + (e.lon - s.lon) * 0.58, my = s.lat + (e.lat - s.lat) * 0.58;
      const dx = e.lon - s.lon, dy = e.lat - s.lat, len = Math.hypot(dx, dy) || 1;
      const ux = dx / len, uy = dy / len, size = 0.28 + 0.22 * util;
      heads.push({ type: "Feature", properties: props, geometry: { type: "Polygon", coordinates: [[
        [mx + ux * size, my + uy * size], [mx - uy * size * 0.6, my + ux * size * 0.6], [mx + uy * size * 0.6, my - ux * size * 0.6], [mx + ux * size, my + uy * size],
      ]] } });
    }
  }
  return { lines: { type: "FeatureCollection", features: lines } as GeoJSON.FeatureCollection, heads: { type: "FeatureCollection", features: heads } as GeoJSON.FeatureCollection };
}

/**
 * Zonal map in the spirit of live grid maps: each modelled country is coloured by the model's price or carbon
 * intensity for the selected hour, and arrows show interconnector flows (width and opacity = utilisation).
 */
export function SimMap({ zones, links, hour, metric, selected, onSelect }: {
  zones: Record<string, ZoneInfo>; links: LinkInfo[]; hour: MapHour | null; metric: Metric; selected: string; onSelect: (zone: string) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const markers = useRef<Record<string, { m: maplibregl.Marker; el: HTMLDivElement }>>({});
  const linkMarkers = useRef<Record<string, { m: maplibregl.Marker; el: HTMLDivElement }>>({});
  const latest = useRef({ zones, links, hour, metric, selected, onSelect });
  useEffect(() => { latest.current = { zones, links, hour, metric, selected, onSelect }; });

  const paint = () => {
    const m = map.current;
    const { zones: zs, links: ls, hour: h, metric: mt, selected: sel } = latest.current;
    if (!m || !ready.current || !h) return;
    for (const [z, iso] of Object.entries(ZONE_ISO)) {
      m.setFeatureState({ source: "countries", id: iso }, { fill: zs[z] ? colorFor(mt, h.values[z]) : null, sel: z === sel, zone: !!zs[z] });
    }
    const { lines, heads } = flowFeatures(zs, ls, h);
    (m.getSource("flow-lines") as GeoJSONSource).setData(lines);
    (m.getSource("flow-heads") as GeoJSONSource).setData(heads);
    for (const [z, info] of Object.entries(zs)) {
      let mk = markers.current[z];
      if (!mk) {
        const div = document.createElement("div");
        div.className = "sim-zone-label";
        div.addEventListener("click", () => latest.current.onSelect(z));
        mk = { el: div, m: new maplibregl.Marker({ element: div }).setLngLat([info.lon, info.lat]).addTo(m) };
        markers.current[z] = mk;
      }
      const v = h.values[z];
      mk.el.dataset.selected = String(z === sel);
      mk.el.innerHTML = `<b>${z}</b><span>${v == null ? "n/a" : Math.round(v)}</span><small>${info.modelled ? RAMP[mt].unit : "external"}</small>`;
      mk.el.title = `${info.label}${info.modelled ? "" : " (assumed price, not modelled)"}`;
    }
    for (const l of ls) {
      const a = zs[l.from], b = zs[l.to];
      if (!a || !b) continue;
      let mk = linkMarkers.current[l.key];
      if (!mk) {
        const div = document.createElement("div");
        div.className = "sim-flow-label";
        mk = { el: div, m: new maplibregl.Marker({ element: div }).setLngLat([a.lon + (b.lon - a.lon) * 0.4, a.lat + (b.lat - a.lat) * 0.4]).addTo(m) };
        linkMarkers.current[l.key] = mk;
      }
      const f = h.flows[l.key] ?? 0;
      const cap = h.capacity[l.key] ?? l.capacity_mw;
      mk.el.dataset.out = String(cap <= 0);
      mk.el.textContent = cap <= 0 ? "out" : `${(Math.abs(f) / 1000).toFixed(1)} GW`;
      mk.el.title = `${l.label}: ${cap <= 0 ? "unavailable in this scenario" : `${Math.round(Math.abs(f))} MW ${f >= 0 ? `${l.from} → ${l.to}` : `${l.to} → ${l.from}`} of ${Math.round(cap)} MW`}`;
    }
  };

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [4.2, 50.8], zoom: 4.6, minZoom: 3, maxZoom: 8, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ customAttribution: "Basemap: Natural Earth via world-atlas" }), "bottom-right");
    map.current = m;
    let raf = 0;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      const countries = feature(world, world.objects.countries) as GeoJSON.FeatureCollection;
      // world-atlas ids live on the feature, not in properties: copy them so promoteId can key feature state.
      countries.features.forEach((f) => { f.properties = { ...(f.properties ?? {}), iso: String(f.id) }; });
      m.addSource("countries", { type: "geojson", data: countries, promoteId: "iso" });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": ["coalesce", ["feature-state", "fill"], "#0e1626"], "fill-opacity": ["case", ["boolean", ["feature-state", "zone"], false], 0.88, 1] } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": ["case", ["boolean", ["feature-state", "sel"], false], "#e5eaf2", "#22304a"], "line-width": ["case", ["boolean", ["feature-state", "sel"], false], 2, 0.7] } });
      m.addSource("flow-lines", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addSource("flow-heads", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "flow-base", type: "line", source: "flow-lines", layout: { "line-cap": "round" },
        paint: { "line-color": ["case", ["get", "out"], "#5f6b80", "#e5eaf2"], "line-opacity": ["case", ["get", "out"], 0.5, 0.18], "line-width": ["+", 2, ["*", 6, ["get", "util"]]] } });
      m.addLayer({ id: "flow-dash", type: "line", source: "flow-lines", filter: ["!", ["get", "out"]],
        paint: { "line-color": "#e5eaf2", "line-opacity": ["+", 0.35, ["*", 0.6, ["get", "util"]]], "line-width": ["+", 1, ["*", 2.5, ["get", "util"]]], "line-dasharray": [0, 4, 3] } });
      m.addLayer({ id: "flow-heads", type: "fill", source: "flow-heads", paint: { "fill-color": "#e5eaf2", "fill-opacity": ["+", 0.5, ["*", 0.5, ["get", "util"]]] } });
      m.on("click", "land", (e) => {
        const id = String(e.features?.[0]?.id ?? "");
        const z = Object.entries(ZONE_ISO).find(([, iso]) => iso === id)?.[0];
        if (z && latest.current.zones[z]) latest.current.onSelect(z);
      });
      ready.current = true;
      paint();
      // Marching dashes show the direction of flow; skipped for people who prefer reduced motion.
      if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const steps: number[][] = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0], [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]];
        let i = 0, last = 0;
        const tick = (t: number) => {
          if (t - last > 70 && m.getLayer("flow-dash")) { m.setPaintProperty("flow-dash", "line-dasharray", steps[i = (i + 1) % steps.length]); last = t; }
          raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      }
    });
    return () => { cancelAnimationFrame(raf); m.remove(); map.current = null; ready.current = false; markers.current = {}; linkMarkers.current = {}; };
  }, []);

  useEffect(paint, [hour, metric, selected, zones, links]);

  return <div ref={el} className="h-full w-full" />;
}
