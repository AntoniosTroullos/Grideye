"use client";

import { useEffect, useRef } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";

export type Layers = Record<string, GeoJSON.FeatureCollection>;
export type Toggle = { events: boolean; companies: boolean; relationships: boolean; assets: boolean; lines: boolean; projects: boolean };

const PRIORITY_COLOR = ["match", ["get", "priority"], "P0", "#f05252", "P1", "#e3a33b", "P2", "#4f8cff", "#8f9bb0"] as unknown as maplibregl.ExpressionSpecification;
const PRECISION_RADIUS = ["match", ["get", "geo_precision"], "exact", 6, "city", 7, "region", 14, "country", 22, 26] as unknown as maplibregl.ExpressionSpecification;
const PRECISION_OPACITY = ["match", ["get", "geo_precision"], "exact", 0.9, "city", 0.85, "region", 0.35, 0.22] as unknown as maplibregl.ExpressionSpecification;

/** MapLibre map with a bundled Natural Earth basemap (no external tile server). */
export function IntelMap({ data, show, onSelect }: { data?: Layers; show: Toggle; onSelect: (kind: string, props: Record<string, unknown>) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const ready = useRef(false);
  const latest = useRef({ data, show, onSelect });
  useEffect(() => { latest.current = { data, show, onSelect }; });

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [7.5, 51.2], zoom: 4.2, minZoom: 1.5, maxZoom: 10, attributionControl: false,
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
      for (const k of ["lines", "relationships", "assets", "projects", "companies", "events"]) m.addSource(k, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "lines", type: "line", source: "lines", paint: { "line-color": "#22c3d6", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1, 8, 2.5], "line-opacity": 0.55 } });
      m.addLayer({ id: "relationships", type: "line", source: "relationships", paint: { "line-color": "#8b7cf6", "line-width": 1.2, "line-dasharray": [3, 2], "line-opacity": 0.7 } });
      m.addLayer({ id: "assets", type: "circle", source: "assets", paint: { "circle-radius": 3.5, "circle-color": "#22c3d6", "circle-stroke-color": "#060a12", "circle-stroke-width": 1 } });
      m.addLayer({ id: "projects", type: "circle", source: "projects", paint: { "circle-radius": 6, "circle-color": "transparent", "circle-stroke-color": ["match", ["get", "risk_level"], "high", "#f05252", "medium", "#e3a33b", "#3fb950"], "circle-stroke-width": 2 } });
      m.addLayer({ id: "companies", type: "circle", source: "companies", paint: { "circle-radius": 4.5, "circle-color": ["match", ["get", "relationship"], "self", "#8b7cf6", "supplier", "#4f8cff", "partner", "#22c3d6", "competitor", "#e3a33b", "#8f9bb0"], "circle-stroke-color": "#060a12", "circle-stroke-width": 1.2 } });
      m.addLayer({ id: "events", type: "circle", source: "events", paint: { "circle-radius": PRECISION_RADIUS, "circle-color": PRIORITY_COLOR, "circle-opacity": PRECISION_OPACITY, "circle-stroke-color": PRIORITY_COLOR, "circle-stroke-width": 1.2, "circle-stroke-opacity": 0.9 } });
      for (const id of ["events", "companies", "projects", "assets", "lines", "relationships"]) {
        m.on("click", id, (e) => { const f = e.features?.[0]; if (f) latest.current.onSelect(id, f.properties as Record<string, unknown>); });
        m.on("mouseenter", id, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", id, () => (m.getCanvas().style.cursor = ""));
      }
      ready.current = true;
      apply();
    });
    function apply() {
      const { data: d, show: s } = latest.current;
      if (!ready.current || !map.current) return;
      for (const k of Object.keys(s) as (keyof Toggle)[]) {
        (map.current.getSource(k) as GeoJSONSource | undefined)?.setData(d?.[k] ?? { type: "FeatureCollection", features: [] });
        map.current.setLayoutProperty(k, "visibility", s[k] ? "visible" : "none");
      }
    }
    (m as unknown as { __apply: () => void }).__apply = apply;
    return () => { m.remove(); map.current = null; ready.current = false; };
  }, []);

  useEffect(() => { (map.current as unknown as { __apply?: () => void } | null)?.__apply?.(); }, [data, show]);

  return <div ref={el} className="h-full w-full" />;
}
