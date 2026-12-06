"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

export type ImpactLine = { id: number; name: string; coords: number[][]; delta_mw: number; risk_loading_pct: number; out_of_service: boolean };
export type ImpactPoint = { lon: number; lat: number; label: string; kind: "event" | "lost" };

/** Step 6: GIS impact. Grey = the grid, amber = more flow, cyan = less flow, dashed = out of service, red = over its typical rating. */
export function ImpactMap({ grid, lines, points, center }: { grid?: GeoJSON.FeatureCollection; lines: ImpactLine[]; points: ImpactPoint[]; center?: [number, number] }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ grid, lines, points, center });
  useEffect(() => { latest.current = { grid, lines, points, center }; });

  const paint = () => {
    const m = map.current;
    if (!m || !ready.current) return;
    const { grid: g, lines: ls, points: ps, center: c } = latest.current;
    if (g) (m.getSource("grid") as GeoJSONSource).setData(g);
    const max = Math.max(1, ...ls.map((l) => Math.abs(l.delta_mw)));
    (m.getSource("impact") as GeoJSONSource).setData({ type: "FeatureCollection", features: ls.map((l) => ({
      type: "Feature", geometry: { type: "LineString", coordinates: l.coords },
      properties: { name: l.name, up: l.delta_mw >= 0, w: 2 + 6 * Math.abs(l.delta_mw) / max, out: l.out_of_service, over: !l.out_of_service && l.risk_loading_pct > 100,
                    label: l.out_of_service ? "out" : `${l.delta_mw >= 0 ? "+" : ""}${Math.round(l.delta_mw)} MW` },
    })) });
    (m.getSource("points") as GeoJSONSource).setData({ type: "FeatureCollection", features: ps.map((p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] }, properties: { label: p.label, kind: p.kind } })) });
    if (c) m.easeTo({ center: c, zoom: 7, duration: 600 });
    else if (ls.length) {
      const b = new maplibregl.LngLatBounds();
      ls.forEach((l) => l.coords.forEach((xy) => b.extend(xy as [number, number])));
      ps.forEach((p) => b.extend([p.lon, p.lat]));
      m.fitBounds(b, { padding: 60, maxZoom: 9, duration: 600 });
    }
  };

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [4.4, 50.8], zoom: 6, minZoom: 3, maxZoom: 11, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ customAttribution: "Grid: GridKit / ENTSO-E map extract · Basemap: Natural Earth" }), "bottom-right");
    map.current = m;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      m.addSource("countries", { type: "geojson", data: feature(world, world.objects.countries) as GeoJSON.FeatureCollection });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0e1626" } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#22304a", "line-width": 0.7 } });
      const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
      m.addSource("grid", { type: "geojson", data: empty });
      m.addLayer({ id: "grid", type: "line", source: "grid", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#334155", "line-width": 0.8, "line-opacity": 0.8 } });
      m.addSource("impact", { type: "geojson", data: empty });
      m.addLayer({ id: "impact", type: "line", source: "impact", layout: { "line-cap": "round" },
        paint: { "line-color": ["case", ["get", "out"], "#64748b", ["get", "over"], "#f05252", ["get", "up"], "#e3a33b", "#22d3ee"], "line-width": ["get", "w"],
                 "line-dasharray": ["case", ["get", "out"], ["literal", [1, 1.5]], ["literal", [1, 0]]] } });
      m.addSource("points", { type: "geojson", data: empty });
      m.addLayer({ id: "points", type: "circle", source: "points", paint: { "circle-radius": 7, "circle-color": ["match", ["get", "kind"], "lost", "#f05252", "#a78bfa"], "circle-stroke-color": "#060a12", "circle-stroke-width": 2 } });
      m.on("click", "impact", (e) => {
        const p = e.features?.[0]?.properties;
        if (p) new maplibregl.Popup({ closeButton: false }).setLngLat(e.lngLat).setHTML(`<b>${p.name}</b><br/>${p.label}`).addTo(m);
      });
      ready.current = true;
      paint();
    });
    return () => { m.remove(); map.current = null; ready.current = false; };
  }, []);

  useEffect(paint, [grid, lines, points, center]);
  return <div ref={el} className="h-full w-full" />;
}
