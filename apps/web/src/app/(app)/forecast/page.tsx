"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Badge, Card, Empty, Kpi, Page, Q, Select } from "@/components/ui";

type Day = { date: string; h: number; p50: number; p10: number; p90: number; normal: number | null; above_normal_threshold: number | null; p_above_normal: number | null; drivers: string[] };
type Stage = { stage: string; mae: number | null; skill_vs_best_baseline: number | null };
type Backtest = {
  status: string; period?: { from: string; to: string; refits: number; forecasts: number };
  mae?: number; mae_naive7?: number; mae_mean28?: number; skill_vs_naive7?: number | null; skill_vs_mean28?: number | null;
  mape?: number | null; mape_naive7?: number | null; interval_coverage_p10_p90?: number | null; interval_target?: number;
  brier?: number | null; brier_climatology?: number | null; brier_skill?: number | null; elevated_rate?: number | null;
  stages?: Stage[]; per_horizon?: { h: number; mae: number | null; mae_naive7: number | null; mae_mean28: number | null }[];
};
type Target = { label: string; unit: string; definition: string; status: string; origin?: string; forecast?: Day[]; recent?: { date: string; value: number }[]; backtest?: Backtest; days_known?: number };
type Area = { label: string; country: string; targets: Record<string, Target> };
type Result = {
  status: "ok" | "not_run"; version: string; generated_at?: string; note?: string; data_origin: string;
  history?: { from: string; to: string };
  sources?: { key: string; label: string; url?: string; days: number | Record<string, number>; note?: string }[];
  method?: { model: string; horizon: string; backtest: string; baselines: Record<string, string>; caveat: string; feature_groups: Record<string, string> };
  areas?: Record<string, Area>;
  effects?: { key: string; label: string; value: number | null; unit: string; n: number; method: string }[];
  weather_alerts?: { country: string; city: string; date: string; flags: string[] }[];
  run?: { last_status: string | null; last_error: string | null; stored_at?: string | null };
};

const AREA_ORDER = ["BRU", "BE", "BER", "DE"];
const STAGE_LABEL: Record<string, string> = { base: "Calendar and own history", weather: "+ weather", events: "+ other events and news volume", politics: "+ EU summits and announced strikes" };
const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const pct = (x: number | null | undefined) => (x == null ? "—" : `${x > 0 ? "+" : ""}${Math.round(x * 100)}%`);
const fmt = (x: number | null | undefined, unit: string) => (x == null ? "—" : unit === "GW" ? x.toFixed(1) : x < 10 ? x.toFixed(1) : Math.round(x).toString());

/** Recent actuals (line) and the 7-day forecast (P10-P90 band + median line), one entity so no legend. */
function Chart({ t }: { t: Target }) {
  const [hover, setHover] = useState<number | null>(null);
  const rec = t.recent ?? [];
  const fc = t.forecast ?? [];
  const pts = [...rec.map((r) => ({ date: r.date, v: r.value, lo: null as number | null, hi: null as number | null, f: false })),
    ...fc.map((d) => ({ date: d.date, v: d.p50, lo: d.p10, hi: d.p90, f: true }))];
  if (pts.length < 2) return null;
  const W = 640, H = 160, L = 36, R = 8, T = 10, B = 22;
  const vals = pts.flatMap((p) => [p.v, p.lo ?? p.v, p.hi ?? p.v]);
  const lo = Math.min(0, ...vals), hi = Math.max(...vals) * 1.08 || 1;
  const x = (i: number) => L + (i / (pts.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const nRec = rec.length;
  const line = (arr: { v: number }[], off: number) => arr.map((p, i) => `${i ? "L" : "M"}${x(i + off).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  const fcPts = pts.slice(Math.max(0, nRec - 1));
  const band = fc.length ? `M${fc.map((d, i) => `${x(nRec + i).toFixed(1)},${y(d.p90).toFixed(1)}`).join("L")}L${[...fc].reverse().map((d, i) => `${x(nRec + fc.length - 1 - i).toFixed(1)},${y(d.p10).toFixed(1)}`).join("L")}Z` : "";
  const ticks = [lo, (lo + hi) / 2, hi];
  const hp = hover != null ? pts[hover] : null;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${t.label}: last ${nRec} days and 7-day forecast`}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = ((e.clientX - r.left) / r.width) * W;
          setHover(Math.max(0, Math.min(pts.length - 1, Math.round(((px - L) / (W - L - R)) * (pts.length - 1)))));
        }}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--color-line)" strokeWidth={1} />
            <text x={L - 4} y={y(v) + 3} textAnchor="end" fontSize={9} fill="var(--color-faint)">{fmt(v, t.unit)}</text>
          </g>
        ))}
        {nRec > 0 && <line x1={x(nRec - 0.5)} x2={x(nRec - 0.5)} y1={T} y2={H - B} stroke="var(--color-line-strong)" strokeDasharray="3 3" />}
        {band && <path d={band} fill="var(--color-accent)" opacity={0.18} />}
        <path d={line(rec.map((r) => ({ v: r.value })), 0)} fill="none" stroke="var(--color-cyan)" strokeWidth={2} />
        <path d={line(fcPts, Math.max(0, nRec - 1))} fill="none" stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="5 3" />
        <text x={x(Math.max(0, nRec - 2))} y={T + 8} textAnchor="end" fontSize={9} fill="var(--color-muted)">observed</text>
        <text x={x(nRec)} y={T + 8} fontSize={9} fill="var(--color-muted)">forecast (P10-P90)</text>
        {[0, nRec - 1, pts.length - 1].filter((i) => i >= 0).map((i) => (
          <text key={i} x={x(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle"} fontSize={9} fill="var(--color-faint)">{day(pts[i].date)}</text>
        ))}
        {hp && hover != null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--color-muted)" strokeWidth={1} />
            <circle cx={x(hover)} cy={y(hp.v)} r={4} fill={hp.f ? "var(--color-accent)" : "var(--color-cyan)"} stroke="var(--color-panel)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {hp && (
        <div className="pointer-events-none absolute right-2 top-1 rounded border border-line bg-panel-2 px-2 py-1 text-[11px]">
          <b>{day(hp.date)}</b> · {hp.f ? "forecast" : "observed"} {fmt(hp.v, t.unit)} {t.unit}
          {hp.f && hp.lo != null && hp.hi != null && <span className="text-muted"> (P10 {fmt(hp.lo, t.unit)}, P90 {fmt(hp.hi, t.unit)})</span>}
        </div>
      )}
    </div>
  );
}

function TargetCard({ t }: { t: Target }) {
  if (t.status !== "ok" || !t.backtest) {
    return <Card title={t.label} subtitle={t.definition}><Empty>Not enough history for this area yet ({t.days_known ?? 0} days).</Empty></Card>;
  }
  const b = t.backtest;
  const beats = (b.skill_vs_naive7 ?? -1) > 0 && (b.skill_vs_mean28 ?? -1) > 0;
  // The 'above normal' probability is only shown when it beat the base rate in the backtest.
  const flagSkill = (b.brier_skill ?? 0) > 0;
  const maxStage = Math.max(...(b.stages ?? []).map((s) => Math.abs(s.skill_vs_best_baseline ?? 0)), 0.01);
  return (
    <Card title={t.label} subtitle={`${t.definition}. Unit: ${t.unit}. Last observed day: ${t.origin ? day(t.origin) : "—"}.`}
      actions={<Badge tone={beats ? "ok" : "warn"} title="Rolling-origin backtest against both baselines">{beats ? "Beats both baselines" : "Does not beat both baselines"}</Badge>}>
      <div className="space-y-4">
        <Chart t={t} />
        <div className="grid grid-cols-4 gap-1.5 md:grid-cols-7">
          {(t.forecast ?? []).map((d) => {
            const hot = flagSkill && (d.p_above_normal ?? 0) >= 0.5;
            return (
              <div key={d.date} className={cn("rounded-lg border p-2", hot ? "border-warn/60" : "border-line")} title={d.drivers.join("; ") || undefined}>
                <div className="text-[11px] text-muted">{day(d.date)}</div>
                <div className="mt-0.5 text-base font-semibold tabular-nums">{fmt(d.p50, t.unit)}</div>
                <div className="text-[10.5px] text-faint">{fmt(d.p10, t.unit)}-{fmt(d.p90, t.unit)} · normal {fmt(d.normal, t.unit)}</div>
                {flagSkill && d.p_above_normal != null && <div className={cn("mt-1 text-[10.5px]", hot ? "text-warn" : "text-faint")}>{Math.round(d.p_above_normal * 100)}% above normal</div>}
                {d.drivers.length > 0 && <div className="mt-1 text-[10px] leading-tight text-cyan">{d.drivers.join(" · ")}</div>}
              </div>
            );
          })}
        </div>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          <Kpi label="Backtest error (MAE)" value={fmt(b.mae, t.unit)} unit={`${t.unit}/day · naive ${fmt(b.mae_naive7, t.unit)} · 28-day mean ${fmt(b.mae_mean28, t.unit)}`}
            definition={`Mean absolute error of ${b.period?.forecasts ?? 0} out-of-sample forecasts (1-7 days ahead), ${b.period?.from} to ${b.period?.to}, ${b.period?.refits} monthly refits.`} />
          <Kpi label="Skill vs same weekday last week" value={pct(b.skill_vs_naive7)} unit={b.mape != null ? `MAPE ${b.mape}% vs ${b.mape_naive7}%` : "1 - MAE / naive MAE"}
            definition="Share of the naive forecast's error removed by the model. Above 0 means the model is better." tone={(b.skill_vs_naive7 ?? 0) > 0 ? "ok" : "warn"} />
          <Kpi label="P10-P90 band hit rate" value={b.interval_coverage_p10_p90 == null ? "—" : `${Math.round(b.interval_coverage_p10_p90 * 100)}%`} unit="target 80%"
            definition="How often the actual value fell inside the forecast band in the backtest. Near 80% means the band is honest." />
          <Kpi label="'Above normal' flag skill" value={pct(b.brier_skill)} unit={`Brier ${b.brier ?? "—"} vs ${b.brier_climatology ?? "—"} (base rate)`}
            definition="Brier skill score of the probability that the day is above the 80th percentile of the last 90 days, against always forecasting the base rate. The daily probability is hidden when this is not above 0." tone={(b.brier_skill ?? 0) > 0 ? "ok" : "warn"} />
        </div>
        <div>
          <div className="mb-1.5 text-xs font-medium text-muted">What each input group adds (backtest skill vs the better baseline)</div>
          <ul className="space-y-1">
            {(b.stages ?? []).map((s) => {
              const v = s.skill_vs_best_baseline ?? 0;
              return (
                <li key={s.stage} className="flex items-center gap-2 text-xs">
                  <span className="w-56 shrink-0 text-muted">{STAGE_LABEL[s.stage] ?? s.stage}</span>
                  <div className="h-2 flex-1 rounded bg-panel-2">
                    <div className={cn("h-2 rounded", v >= 0 ? "bg-cyan" : "bg-warn")} style={{ width: `${Math.min(100, (Math.abs(v) / maxStage) * 100)}%` }} />
                  </div>
                  <span className="w-28 shrink-0 text-right tabular-nums">{pct(s.skill_vs_best_baseline)} · MAE {fmt(s.mae, t.unit)}</span>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
    </Card>
  );
}

export default function ForecastPage() {
  const [area, setArea] = useState("BRU");
  const q = useApi<Result>("risk/forecast", { refetchInterval: 30 * 60_000 });
  return (
    <Page title="Risk Forecast"
      subtitle="Model output (forecast-v1): protests, violent incidents and electricity load for the next 7 days, with how well the model did on the last 24 months."
      actions={<Select value={area} onChange={setArea} options={AREA_ORDER.map((a) => ({ value: a, label: { BRU: "Elia HQ area (20 km)", BE: "Belgium", BER: "50Hertz HQ area (20 km)", DE: "Germany" }[a]! }))} />}>
      <Q q={q}>{(r) => {
        if (r.status !== "ok" || !r.areas) {
          return <Card><Empty>{r.note}{r.run?.last_error ? ` Last attempt failed: ${r.run.last_error}` : ""}</Empty></Card>;
        }
        const a = r.areas[area];
        const alerts = (r.weather_alerts ?? []).filter((w) => w.country === a?.country);
        return (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <Badge tone="accent">MODEL OUTPUT</Badge>
              <span>{r.version} · built {r.generated_at ? ago(r.generated_at) : "—"} · trained on {r.history?.from} to {r.history?.to}.</span>
              <span>Event counts are news-reported events (GDELT), not verified incidents.</span>
            </div>
            {a ? Object.entries(a.targets).map(([k, t]) => <TargetCard key={k} t={t} />) : <Empty>No data for this area.</Empty>}
            <div className="grid gap-4 md:grid-cols-2">
              <Card title="Links between weather, events, politics and load" subtitle="Measured on the whole history, descriptive (no model).">
                {(r.effects ?? []).length === 0 ? <Empty>Not enough history.</Empty> : (
                  <ul className="divide-y divide-line text-sm">
                    {(r.effects ?? []).map((e) => (
                      <li key={e.key} className="flex items-start justify-between gap-3 py-2" title={e.method}>
                        <span>{e.label}</span>
                        <span className="shrink-0 text-right tabular-nums"><b>{e.value ?? "—"}</b> {e.unit}<div className="text-[10.5px] text-faint">n = {e.n} days</div></span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <Card title="Weather to watch (next 7 days)" subtitle="Open-Meteo forecast with GridEye screening thresholds (gusts 75 km/h, heat 30 °C, frost -7 °C, rain 20 mm). Not official KMI/DWD warnings.">
                {alerts.length === 0 ? <Empty>No day crosses a threshold.</Empty> : (
                  <ul className="space-y-1 text-sm">
                    {alerts.map((w) => <li key={`${w.city}${w.date}`}><span className="text-muted">{day(w.date)} · {w.city}:</span> {w.flags.join(", ")}</li>)}
                  </ul>
                )}
              </Card>
            </div>
            {r.method && (
              <Card title="Method and sources">
                <div className="space-y-2 text-xs text-muted">
                  <p><b className="text-fg">Model:</b> {r.method.model}. {r.method.horizon}.</p>
                  <p><b className="text-fg">Test:</b> {r.method.backtest}. Baselines: {Object.entries(r.method.baselines).map(([k, v]) => `${k} = ${v}`).join("; ")}.</p>
                  <p><b className="text-fg">Inputs:</b> {Object.entries(r.method.feature_groups).map(([k, v]) => `${k}: ${v}`).join(" · ")}.</p>
                  <p><b className="text-warn">Caveat:</b> {r.method.caveat}</p>
                  <ul className="list-disc pl-4">
                    {(r.sources ?? []).map((s) => (
                      <li key={s.key}>{s.url ? <a href={s.url} target="_blank" rel="noreferrer" className="underline decoration-dotted">{s.label}</a> : s.label}
                        {" "}({typeof s.days === "number" ? `${s.days} days` : Object.entries(s.days).map(([c, n]) => `${c} ${n} days`).join(", ")}){s.note ? `. ${s.note}` : ""}</li>
                    ))}
                  </ul>
                </div>
              </Card>
            )}
          </div>
        );
      }}</Q>
    </Page>
  );
}
