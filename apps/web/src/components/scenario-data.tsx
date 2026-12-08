"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type GeoJSONSource, type Map as MLMap } from "maplibre-gl";
import { feature } from "topojson-client";
import type { Topology, GeometryCollection } from "topojson-specification";
import { Layers } from "lucide-react";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { C, SeriesChart } from "./charts";
import { Card, OriginBadge, Q, Select } from "./ui";

/**
 * "Data and forecasts": the inputs behind the scenario models, made visible. Map layers (Natura 2000, CORINE land
 * cover, NUTS regions, GEBCO bathymetry) and weather and system forecasts per zone. The API lists each input with its
 * source and licence (`/v1/reference/*`); the browser loads the public map services directly and only when a layer is
 * switched on.
 */

export type RefLayer = {
  key: string; label: string; kind: "geojson" | "raster"; url: string; licence: string; source_url?: string | null;
  data_origin: string; updated_at?: string | null; bbox?: number[] | null; description?: string | null; attribution?: string | null;
};
type Point = { t: string; value: number | null };
type Weather = { series: Point[]; unit: string; definition: string; source: string; data_origin: string; reason?: string | null };
type ForecastSeries = { key: string; label: string; unit: string; definition?: string; source?: string; data_origin?: string; points: Point[] };
type Forecasts = { zone?: string; series: ForecastSeries[]; reason?: string | null };

const ZONES = ["BE", "NL", "DE", "FR"].map((z) => ({ value: z, label: z }));
const WEATHER_ZONES = [...ZONES.slice(0, 1), { value: "BE_OFFSHORE", label: "BE offshore" }, ...ZONES.slice(1)];

/** API-relative URLs (/v1/...) go through the same-origin proxy so the session cookie applies. */
function layerUrl(u: string) { return u.startsWith("/v1/") ? `/api/gx/${u.slice(4)}` : u; }
const VARS = [
  { value: "wind_100m", label: "Wind speed at 100 m" },
  { value: "solar_ghi", label: "Solar irradiance (GHI)" },
  { value: "temp_2m", label: "Temperature at 2 m" },
];
const LAYER_COLOURS: Record<string, string> = { natura2000: "#3fb950", corine: "#c9a227", nuts2: "#8b7cf6", gebco: "#4f8cff" };

export function DataAndForecasts() {
  const layers = useApi<RefLayer[] | { layers: RefLayer[] }>("reference/layers", { staleTime: 3600_000, retry: false });
  const list = useMemo(() => { const d = layers.data; return d ? (Array.isArray(d) ? d : d.layers) : []; }, [layers.data]);
  const [on, setOn] = useState<Record<string, boolean>>({});
  const [failed, setFailed] = useState<string[]>([]);
  const grid = useApi<{ lines?: GeoJSON.FeatureCollection }>("infra/grid", { staleTime: Infinity });
  return (
    <div className="space-y-3">
      <Card title={<span className="flex items-center gap-1.5"><Layers className="h-4 w-4 text-muted" />Model inputs on the map</span>}
        subtitle="Land and sea layers the scenario models use for siting and constraints. Switch a layer on to load it from its public map service." bodyClass="p-0">
        <div className="grid md:grid-cols-[220px_minmax(0,1fr)]">
          <div className="space-y-1.5 border-b border-line p-3 md:border-b-0 md:border-r">
            {layers.isLoading ? <p className="text-[12px] text-faint">Loading layers…</p> : layers.error ? (
              <p className="text-[12px] text-faint">{notYet(layers.error, "The reference layers (Natura 2000, CORINE, NUTS, GEBCO) are not served by this API yet.")}</p>
            ) : list.length ? list.map((l) => (
              <label key={l.key} className="flex cursor-pointer items-start gap-2 rounded px-1 py-1 text-[12px] hover:bg-panel-2">
                <input type="checkbox" className="mt-0.5 accent-[var(--color-accent)]" checked={!!on[l.key]} onChange={(e) => setOn((x) => ({ ...x, [l.key]: e.target.checked }))} />
                <span className="min-w-0">
                  <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: LAYER_COLOURS[l.key] ?? C.cyan }} />{l.label}</span>
                  <span className="block text-[10.5px] text-faint">{l.licence}{l.source_url ? <> · <a href={l.source_url} target="_blank" rel="noreferrer" className="hover:text-blue">source</a></> : null}</span>
                </span>
              </label>
            )) : <p className="text-[12px] text-faint">No reference layers listed.</p>}
          </div>
          <div className="relative h-[380px]">
            <LayersMap layers={list} on={on} grid={grid.data?.lines} onFail={(k) => setFailed((x) => (x.includes(k) ? x : [...x, k]))} />
            {failed.filter((k) => on[k]).length > 0 && (
              <div className="pointer-events-none absolute left-2 top-2 max-w-[70%] rounded-md bg-panel/90 px-2.5 py-1.5 text-[11px] text-warn">
                Could not load {failed.filter((k) => on[k]).map((k) => list.find((l) => l.key === k)?.label ?? k).join(", ")}: the public map service did not answer. Try again later.
              </div>
            )}
          </div>
        </div>
      </Card>
      <WeatherCard />
      <ForecastCard />
    </div>
  );
}

function notYet(e: unknown, msg: string) {
  const s = (e as { status?: number })?.status;
  return s === 404 ? msg : (e as Error).message;
}

const dayFmt = (ms: number) => new Date(ms).toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit" });

/** Merge named point series into chart rows keyed by epoch ms. Display only: values are passed through unchanged. */
function rows(series: Record<string, Point[]>) {
  const byT = new Map<number, Record<string, number>>();
  for (const [k, pts] of Object.entries(series)) {
    for (const p of pts) {
      if (p.value == null) continue;
      const t = Date.parse(p.t);
      if (Number.isNaN(t)) continue;
      const r = byT.get(t) ?? { t };
      r[k] = p.value;
      byT.set(t, r);
    }
  }
  return [...byT.values()].sort((a, b) => a.t - b.t);
}

function WeatherCard() {
  const [zone, setZone] = useState("BE");
  const [v, setV] = useState("wind_100m");
  const era5 = useApi<Weather>(`reference/weather?zone=${zone}&kind=era5&var=${v}`, { retry: false });
  const fc = useApi<Weather>(`reference/weather?zone=${zone}&kind=forecast&var=${v}`, { retry: false });
  const data = rows({ era5: era5.data?.series ?? [], forecast: fc.data?.series ?? [] });
  const meta = fc.data ?? era5.data;
  const err = era5.error && fc.error ? era5.error : null;
  return (
    <Card title="Weather: reanalysis and forecast" subtitle={meta ? `${meta.definition} Unit: ${meta.unit}.` : "ERA5 reanalysis (past) and the latest weather forecast (ahead) for the zone, the weather the models run on."}
      actions={<div className="flex gap-1.5"><Select value={zone} onChange={setZone} options={WEATHER_ZONES} /><Select value={v} onChange={setV} options={VARS} /></div>}>
      {era5.isLoading || fc.isLoading ? <p className="text-[12px] text-faint">Loading weather…</p> : err ? (
        <p className="text-[12px] text-faint">{notYet(err, "Weather series (ERA5 and forecast) are not served by this API yet.")}</p>
      ) : data.length ? (
        <>
          <SeriesChart data={data} xFmt={dayFmt} height={200}
            series={[{ key: "era5", label: `ERA5 reanalysis (${meta?.unit ?? ""})`, color: C.cyan }, { key: "forecast", label: `Forecast (${meta?.unit ?? ""})`, color: C.accent, dashed: true }]} />
          <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[10.5px] text-faint"><OriginBadge o={meta?.data_origin} />{meta?.source}</p>
        </>
      ) : <p className="text-[12px] text-faint">{meta?.reason ?? "No weather values returned for this zone and variable."}</p>}
    </Card>
  );
}

const FC_COLOURS = [C.blue, C.cyan, C.warn, C.accent, C.ok];

function ForecastCard() {
  const [zone, setZone] = useState("BE");
  const q = useApi<Forecasts>(`reference/forecasts?zone=${zone}`, { retry: false });
  return (
    <Card title="System forecasts" subtitle="Load, wind and solar forecasts for the zone, from stored public series. Nothing is filled in where a series is missing."
      actions={<Select value={zone} onChange={setZone} options={ZONES} />}>
      {q.error ? <p className="text-[12px] text-faint">{notYet(q.error, "System forecasts are not served by this API yet.")}</p> : (
        <Q q={q} rows={3} isEmpty={(d) => !d.series?.length} empty={<p className="text-[12px] text-faint">{q.data?.reason ?? "No forecast series stored for this zone yet."}</p>}>
          {(d) => {
            const units = [...new Set(d.series.map((s) => s.unit))];
            return (
              <div className="space-y-3">
                {units.map((u) => {
                  const ss = d.series.filter((s) => s.unit === u);
                  return (
                    <div key={u}>
                      <p className="mb-0.5 text-[11px] text-faint">{u}</p>
                      <SeriesChart data={rows(Object.fromEntries(ss.map((s) => [s.key, s.points])))} xFmt={dayFmt} height={170}
                        series={ss.map((s, i) => ({ key: s.key, label: s.label, color: FC_COLOURS[i % FC_COLOURS.length] }))} />
                    </div>
                  );
                })}
                <ul className="space-y-0.5 text-[10.5px] text-faint">
                  {d.series.map((s) => <li key={s.key} className={cn("flex flex-wrap items-center gap-1")}><OriginBadge o={s.data_origin} /><b className="text-muted">{s.label}</b>{s.definition ? ` · ${s.definition}` : ""}{s.source ? ` · ${s.source}` : ""}</li>)}
                </ul>
              </div>
            );
          }}
        </Q>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ map */

function LayersMap({ layers, on, grid, onFail }: { layers: RefLayer[]; on: Record<string, boolean>; grid?: GeoJSON.FeatureCollection; onFail: (key: string) => void }) {
  const failRef = useRef(onFail);
  useEffect(() => { failRef.current = onFail; });
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = new maplibregl.Map({
      container: el.current,
      style: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#060a12" } }] },
      center: [4.4, 50.9], zoom: 6, minZoom: 3, maxZoom: 12, attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Grid: GridKit / ENTSO-E map extract · Basemap: Natural Earth" }), "bottom-right");
    map.current = m;
    // A public map service that is down or blocks the request: report the layer, keep the map usable.
    m.on("error", (e) => {
      const sid = (e as { sourceId?: string }).sourceId;
      if (sid?.startsWith("ref-")) failRef.current(sid.slice(4));
    });
    m.on("load", async () => {
      const world = (await import("world-atlas/countries-50m.json")).default as unknown as Topology<{ countries: GeometryCollection }>;
      m.addSource("countries", { type: "geojson", data: feature(world, world.objects.countries) as GeoJSON.FeatureCollection });
      m.addLayer({ id: "land", type: "fill", source: "countries", paint: { "fill-color": "#0e1626" } });
      m.addSource("grid", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "grid", type: "line", source: "grid", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#475569", "line-width": 0.8, "line-opacity": 0.9 } });
      m.addLayer({ id: "borders", type: "line", source: "countries", paint: { "line-color": "#2a3a58", "line-width": 0.8 } });
      setReady(true);
    });
    return () => { m.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const m = map.current;
    if (ready && m && grid) (m.getSource("grid") as GeoJSONSource | undefined)?.setData(grid);
  }, [ready, grid]);

  useEffect(() => {
    const m = map.current;
    if (!ready || !m) return;
    for (const l of layers) {
      const id = `ref-${l.key}`;
      const want = !!on[l.key];
      const has = !!m.getSource(id);
      if (want && !has) {
        const colour = LAYER_COLOURS[l.key] ?? C.cyan;
        if (l.kind === "raster") {
          m.addSource(id, { type: "raster", tiles: [layerUrl(l.url)], tileSize: 256, attribution: l.attribution ?? l.licence });
          m.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": l.key === "gebco" ? 0.75 : 0.6 } }, "grid");
        } else {
          m.addSource(id, { type: "geojson", data: layerUrl(l.url), attribution: l.attribution ?? l.licence });
          m.addLayer({ id: `${id}-fill`, type: "fill", source: id, paint: { "fill-color": colour, "fill-opacity": 0.12 } }, "grid");
          m.addLayer({ id: `${id}-line`, type: "line", source: id, paint: { "line-color": colour, "line-width": 0.9 } }, "grid");
        }
      } else if (!want && has) {
        for (const lid of [id, `${id}-fill`, `${id}-line`]) if (m.getLayer(lid)) m.removeLayer(lid);
        m.removeSource(id);
      }
    }
  }, [ready, layers, on]);

  return <div ref={el} className="h-full w-full" />;
}
