"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

export type AlertPoint = { kind: "event" | "substation" | "office"; name: string; lat: number; lon: number; severity?: number };
export type AlertLine = { name: string; coords: [number, number][]; kind: "out" | "overload" | "more"; loading_pct?: number; delta_mw?: number };

const SEV = ["#64748b", "#22d3ee", "#e3a33b", "#f05252"];
const LINE = { out: "#f05252", overload: "#e3a33b", more: "#22d3ee" };

/** Incident map: the event (coloured by severity), the substation to send the team to, offices, the lines out and the lines that take the rerouted flow. */
export function EventAlertMap({ points, lines }: { points: AlertPoint[]; lines: AlertLine[] }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ points, lines });
  useEffect(() => { latest.current = { points, lines }; });

  const paint = () => {
    const m = map.current;
    if (!m || !ready.current) return;
    const { points: ps, lines: ls } = latest.current;
    (m.getSource("pts") as GeoJSONSource).setData({ type: "FeatureCollection", features: ps.map((p) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
      properties: { name: p.name, kind: p.kind, color: p.kind === "event" ? SEV[p.severity ?? 0] : p.kind === "substation" ? "#a78bfa" : "#f8fafc" } })) });
    (m.getSource("lines") as GeoJSONSource).setData({ type: "FeatureCollection", features: ls.map((l) => ({
      type: "Feature", geometry: { type: "LineString", coordinates: l.coords },
      properties: { name: l.name, kind: l.kind, color: LINE[l.kind], info: l.kind === "out" ? "out of service" : `${l.loading_pct?.toFixed(0)}% loading, ${(l.delta_mw ?? 0) >= 0 ? "+" : ""}${l.delta_mw?.toFixed(0)} MW` } })) });
    const b = new maplibregl.LngLatBounds();
    ps.filter((p) => p.kind !== "office").forEach((p) => b.extend([p.lon, p.lat]));
    ls.forEach((l) => l.coords.forEach((c) => b.extend(c)));
    if (!b.isEmpty()) m.fitBounds(b, { padding: 50, maxZoom: 10, duration: 500 });
  };

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [5, 51.5], zoom: 6, minZoom: 3, maxZoom: 12, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ customAttribution: "Basemap: Natural Earth · Grid: GridKit (public) · Flows: model output" }), "bottom-right");
    map.current = m;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      m.addSource("countries", { type: "geojson", data: feature(world, world.objects.countries) as GeoJSON.FeatureCollection });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0e1626" } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#22304a", "line-width": 0.7 } });
      const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
      m.addSource("lines", { type: "geojson", data: empty });
      m.addLayer({ id: "lines", type: "line", source: "lines", paint: { "line-color": ["get", "color"], "line-width": 3, "line-opacity": 0.9,
        "line-dasharray": ["case", ["==", ["get", "kind"], "out"], ["literal", [2, 1.5]], ["literal", [1, 0]]] } });
      m.addSource("pts", { type: "geojson", data: empty });
      m.addLayer({ id: "pts", type: "circle", source: "pts", paint: {
        "circle-radius": ["match", ["get", "kind"], "event", 9, "substation", 7, 5], "circle-color": ["get", "color"],
        "circle-stroke-color": "#060a12", "circle-stroke-width": 2 } });
      const pop = (layer: string, html: (p: Record<string, unknown>) => string) => m.on("click", layer, (e) => {
        const p = e.features?.[0]?.properties;
        if (p) new maplibregl.Popup({ closeButton: false }).setLngLat(e.lngLat).setHTML(html(p)).addTo(m);
      });
      const esc = (s: unknown) => String(s).replace(/</g, "&lt;");
      pop("pts", (p) => `<b>${esc(p.name)}</b><br/>${esc(p.kind)}`);
      pop("lines", (p) => `<b>${esc(p.name)}</b><br/>${esc(p.info)}`);
      ready.current = true;
      paint();
    });
    return () => { m.remove(); map.current = null; ready.current = false; };
  }, []);

  useEffect(paint, [points, lines]);
  return <div ref={el} className="h-full w-full" />;
}
