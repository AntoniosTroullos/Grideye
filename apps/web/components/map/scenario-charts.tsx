"use client";

// The two small charts of the simulation panel (`map-scenario-v4`): the frequency after a loss of
// power, and the hourly price of a market zone. Each is one curve of the engine with a cursor at the
// time of the playhead. They are plain SVG: a chart library draws a chart again for each move of a
// cursor, and these charts need a cursor that moves on each frame of the playback.
// Violet is the model output; grey is the baseline that it is compared with. Each chart has its unit on
// the axis and a text for a screen reader.
import { inSteps, type PlaybackClock, usePlayback } from "./playback";
import { formatCount, formatEur, formatSeconds } from "./scenario-format";

const W = 312;
const H = 132;
const PAD = { top: 10, right: 8, bottom: 20, left: 38 };
const INNER_W = W - PAD.left - PAD.right;
const INNER_H = H - PAD.top - PAD.bottom;
/** The cursor moves in this many steps over the width of a chart. */
const CURSOR_STEPS = 240;

const AXIS = "fill-muted-foreground text-[10px] tabular-nums";

/**
 * The values of an axis from `low` to `high`: round numbers (1, 2 or 5 times a power of ten), about
 * `count` steps apart, so that a person can read a value between two lines.
 */
export function axisTicks(low: number, high: number, count = 3): number[] {
  const raw = (high - low) / Math.max(1, count);
  if (!(raw > 0)) return [low];
  const power = 10 ** Math.floor(Math.log10(raw));
  const n = raw / power;
  const step = (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * power;
  const ticks: number[] = [];
  for (let tick = Math.ceil(low / step) * step; tick <= high + 1e-9; tick += step) {
    ticks.push(Number(tick.toFixed(6)));
  }
  return ticks;
}

function path(points: [number, number][]): string {
  return points
    .map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`)
    .join("");
}

// ─── Frequency ──────────────────────────────────────────────────────────────────────────────────

/** The value of the curve at a time, between its points. */
export function frequencyAt(timeline: { t_s: number; hz: number }[], seconds: number): number {
  let value = timeline[0]?.hz ?? 50;
  for (let i = 1; i < timeline.length; i++) {
    const a = timeline[i - 1]!;
    const b = timeline[i]!;
    if (seconds <= b.t_s) {
      return a.hz + ((b.hz - a.hz) * (seconds - a.t_s)) / Math.max(1e-9, b.t_s - a.t_s);
    }
    value = b.hz;
  }
  return value;
}

/**
 * The frequency of Continental Europe after a loss of power (`freq-timeline-v1`). The time axis is a
 * square-root scale: the fall and the lowest point are in the first seconds, and the return to 50 Hz
 * takes minutes. `progress` gives the share of the chapter that has played (0 to 1), which is also the
 * place of the cursor on the axis.
 */
export function FrequencyChart({
  timeline,
  nadirHz,
  nadirAtS,
  clock,
  progress,
}: {
  timeline: { t_s: number; hz: number }[];
  nadirHz: number;
  nadirAtS: number;
  clock: PlaybackClock;
  progress: (t: number) => number;
}) {
  const share = usePlayback(clock, (c) => inSteps(progress(c.t), CURSOR_STEPS));
  const end = timeline[timeline.length - 1]?.t_s ?? 900;
  // 49.0 Hz starts the automatic load shedding: the axis shows it only when the curve comes near.
  const shedding = nadirHz < 49.25;
  const low = shedding ? Math.min(48.95, nadirHz - 0.02) : Math.floor((nadirHz - 0.012) * 50) / 50;
  const high = 50.02;
  const x = (seconds: number) => PAD.left + Math.sqrt(Math.max(0, seconds) / end) * INNER_W;
  const y = (hz: number) => PAD.top + ((high - hz) / (high - low)) * INNER_H;

  const seconds = share ** 2 * end;
  const hz = frequencyAt(timeline, seconds);
  const ticks = [10, 60, 300, 900].filter((tick) => tick <= end);
  const yTicks = shedding ? [50, 49.5, 49] : [50, (50 + low) / 2, low];

  return (
    <figure className="m-0">
      <div className="flex items-baseline justify-between text-xs">
        <span className="text-muted-foreground">Frequency · Hz</span>
        <span className="font-semibold text-foreground tabular-nums">
          {hz.toFixed(3)} Hz
          <span className="font-normal text-muted-foreground">
            {" "}
            · {formatSeconds(Math.round(seconds))} after the loss
          </span>
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Frequency after the loss: from 50 Hz down to ${nadirHz.toFixed(3)} Hz after ${Math.round(nadirAtS)} seconds, then back to 50 Hz.`}
        className="mt-1 block w-full"
      >
        {yTicks.map((tick) => (
          <g key={tick}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(tick)}
              y2={y(tick)}
              className={tick === 49 ? "stroke-critical" : "stroke-border"}
              strokeDasharray={tick === 50 ? undefined : "2 3"}
            />
            <text x={PAD.left - 5} y={y(tick) + 3} textAnchor="end" className={AXIS}>
              {tick.toFixed(tick % 0.5 === 0 ? 1 : 2)}
            </text>
          </g>
        ))}
        {ticks.map((tick, i) => (
          <text
            key={tick}
            x={x(tick)}
            y={H - 5}
            textAnchor={i === ticks.length - 1 ? "end" : "middle"}
            className={AXIS}
          >
            {formatSeconds(tick)}
          </text>
        ))}
        <path
          d={path(timeline.map((point) => [x(point.t_s), y(point.hz)]))}
          fill="none"
          className="stroke-model"
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {/* The lowest point */}
        <circle
          cx={x(nadirAtS)}
          cy={y(nadirHz)}
          r={2.5}
          className="fill-card stroke-model"
          strokeWidth={1.5}
        />
        {/* The playhead */}
        <line
          x1={x(seconds)}
          x2={x(seconds)}
          y1={PAD.top}
          y2={H - PAD.bottom}
          className="stroke-foreground"
          strokeWidth={1}
        />
        <circle
          cx={x(seconds)}
          cy={y(hz)}
          r={3.5}
          className="fill-model stroke-card"
          strokeWidth={1.5}
        />
      </svg>
    </figure>
  );
}

// ─── Hourly price ───────────────────────────────────────────────────────────────────────────────

/** The hourly price of one market zone in the baseline and in the risk case (`zonal-pypsa-v1`). */
export function PriceChart({
  zoneName,
  base,
  risk,
  times,
  hour,
}: {
  zoneName: string;
  base: number[];
  risk: number[];
  /** UTC start of each hour (ISO), or empty. */
  times: string[];
  /** The hour of the playhead, or null outside the market chapter: the chart then has no cursor. */
  hour: number | null;
}) {
  const hours = risk.length;
  const all = [...base, ...risk].sort((a, b) => a - b);
  const min = all[0] ?? 0;
  const max = all[all.length - 1] ?? 0;
  // An hour with energy not served has the price of lost load, far above every other hour. The axis
  // then follows the usual hours (the 95th percentile), and the chart says the peak in words.
  const usual = all[Math.floor((all.length - 1) * 0.95)] ?? max;
  const clipped = max > usual * 3 && usual > 0;
  const top = clipped ? usual * 1.5 : max;
  const span = Math.max(1, top - min);
  const low = Math.max(0, min - span * 0.08);
  const high = top + span * 0.08;
  const x = (h: number) => PAD.left + (hours <= 1 ? 0 : (h / (hours - 1)) * INNER_W);
  const y = (price: number) => PAD.top + ((high - Math.min(price, high)) / (high - low)) * INNER_H;

  // One tick for each day, at most seven: the first hour of a UTC day, or each 24 h.
  const days: { hour: number; label: string }[] = [];
  for (let h = 0; h < hours; h++) {
    const iso = times[h];
    const start = iso ? new Date(iso).getUTCHours() === 0 : h % 24 === 0;
    if (!start || h === 0) continue;
    days.push({
      hour: h,
      label: iso
        ? new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" }).format(
            new Date(iso),
          )
        : `${h} h`,
    });
  }
  const at = hour ?? 0;
  const now = risk[at] ?? 0;
  const change = now - (base[at] ?? now);
  const mean = (values: number[]) =>
    values.reduce((sum, v) => sum + v, 0) / Math.max(1, values.length);

  return (
    <figure className="m-0">
      {/* One line: the time of the hour is on the timeline of the map, under the chart. */}
      <div className="flex items-baseline justify-between gap-3 text-xs leading-5">
        <span className="shrink-0 text-muted-foreground">{zoneName} · EUR/MWh</span>
        {hour !== null ? (
          <span className="shrink-0 font-semibold whitespace-nowrap text-foreground tabular-nums">
            {formatEur(now)}
            <span className="font-normal text-muted-foreground">
              {" "}
              {Math.abs(change) >= 0.05
                ? `(${change > 0 ? "+" : "−"}${formatEur(Math.abs(change)).replace("EUR ", "")})`
                : "(no change)"}
            </span>
          </span>
        ) : null}
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Hourly price in ${zoneName} over ${hours} hours: mean ${formatEur(mean(risk))} per MWh in the risk case, ${formatEur(mean(base))} per MWh in the baseline.`}
        className="mt-1 block w-full"
      >
        {axisTicks(low, high).map((tick) => (
          <g key={tick}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(tick)}
              y2={y(tick)}
              className="stroke-border"
              strokeDasharray="2 3"
            />
            <text x={PAD.left - 5} y={y(tick) + 3} textAnchor="end" className={AXIS}>
              {formatCount(tick)}
            </text>
          </g>
        ))}
        {days.slice(0, 8).map((day) => (
          <text key={day.hour} x={x(day.hour)} y={H - 5} textAnchor="middle" className={AXIS}>
            {day.label}
          </text>
        ))}
        <path
          d={path(base.map((price, h) => [x(h), y(price)]))}
          fill="none"
          className="stroke-map-partner"
          strokeWidth={1.25}
          strokeLinejoin="round"
        />
        <path
          d={path(risk.map((price, h) => [x(h), y(price)]))}
          fill="none"
          className="stroke-model"
          strokeWidth={1.75}
          strokeLinejoin="round"
        />
        {hour !== null ? (
          <>
            <line
              x1={x(at)}
              x2={x(at)}
              y1={PAD.top}
              y2={H - PAD.bottom}
              className="stroke-foreground"
              strokeWidth={1}
            />
            <circle
              cx={x(at)}
              cy={y(now)}
              r={3.5}
              className="fill-model stroke-card"
              strokeWidth={1.5}
            />
          </>
        ) : null}
      </svg>
      <figcaption className="mt-0.5 flex flex-wrap gap-x-3 text-[11px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span aria-hidden="true" className="h-0.5 w-3 bg-model" />
          Risk case
        </span>
        <span className="flex items-center gap-1.5">
          <span aria-hidden="true" className="h-px w-3 bg-map-partner" />
          Baseline
        </span>
        {clipped ? (
          <span className="tabular-nums">Peak {formatEur(max)}, above the axis</span>
        ) : null}
      </figcaption>
    </figure>
  );
}
