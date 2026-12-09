"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

export type BriefOffice = { key: string; name: string; lat: number; lon: number };
export type BriefPoint = { event_id: number; lat: number; lon: number; section: string; severity: number; label: string; title: string; km_from_elia_hq: number };

const SEV = ["#64748b", "#22d3ee", "#e3a33b", "#f05252"];

/** Threat brief map: offices (white squares) and located items coloured by severity 0-3, with km from Elia HQ. */
export function BriefMap({ offices, points, onPick }: { offices: BriefOffice[]; points: BriefPoint[]; onPick?: (id: number) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ offices, points, onPick });
  useEffect(() => { latest.current = { offices, points, onPick }; });

  const paint = () => {
    const m = map.current;
    if (!m || !ready.current) return;
    const { offices: os, points: ps } = latest.current;
    (m.getSource("offices") as GeoJSONSource).setData({ type: "FeatureCollection", features: os.map((o) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [o.lon, o.lat] }, properties: { name: o.name } })) });
    (m.getSource("items") as GeoJSONSource).setData({ type: "FeatureCollection", features: ps.map((p) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
      properties: { id: p.event_id, title: p.title, sev: p.severity, color: SEV[p.severity] ?? SEV[0], label: p.label, km: p.km_from_elia_hq } })) });
    const b = new maplibregl.LngLatBounds();
    [...os, ...ps].forEach((p) => b.extend([p.lon, p.lat]));
    if (!b.isEmpty()) m.fitBounds(b, { padding: 50, maxZoom: 7, duration: 500 });
  };

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [8.5, 51.5], zoom: 4.5, minZoom: 2, maxZoom: 11, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ customAttribution: "Basemap: Natural Earth · Places from the news text (city level)" }), "bottom-right");
    map.current = m;
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      m.addSource("countries", { type: "geojson", data: feature(world, world.objects.countries) as GeoJSON.FeatureCollection });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0e1626" } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#22304a", "line-width": 0.7 } });
      const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
      m.addSource("offices", { type: "geojson", data: empty });
      m.addLayer({ id: "offices", type: "circle", source: "offices", paint: { "circle-radius": 6, "circle-color": "#f8fafc", "circle-stroke-color": "#060a12", "circle-stroke-width": 2 } });
      m.addSource("items", { type: "geojson", data: empty });
      m.addLayer({ id: "items", type: "circle", source: "items",
        paint: { "circle-radius": ["+", 5, ["*", 2, ["get", "sev"]]], "circle-color": ["get", "color"], "circle-opacity": 0.9, "circle-stroke-color": "#060a12", "circle-stroke-width": 1.5 } });
      m.on("click", "items", (e) => {
        const p = e.features?.[0]?.properties;
        if (!p) return;
        new maplibregl.Popup({ closeButton: false }).setLngLat(e.lngLat)
          .setHTML(`<b>${String(p.title).replace(/</g, "&lt;")}</b><br/>Severity ${p.sev} · ${String(p.label).toUpperCase()} · ${p.km} km from Elia HQ`).addTo(m);
        latest.current.onPick?.(Number(p.id));
      });
      m.on("click", "offices", (e) => {
        const p = e.features?.[0]?.properties;
        if (p) new maplibregl.Popup({ closeButton: false }).setLngLat(e.lngLat).setHTML(`<b>${p.name}</b>`).addTo(m);
      });
      ready.current = true;
      paint();
    });
    return () => { m.remove(); map.current = null; ready.current = false; };
  }, []);

  useEffect(paint, [offices, points]);
  return <div ref={el} className="h-full w-full" />;
}
