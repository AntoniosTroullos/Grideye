"use client";

// The legend of the live map (map-style-v3, palette.ts). It is also the layer control: a row with a
// switch is a layer that a person can hide. The Elia Group lines have no switch, because they are the
// subject of the map. The legend says each rule of the map one time: blue is Elia Group, grey is the
// other operators, a thicker line is a higher voltage, red is Act now and orange is Prepare.
// A row has no text under it (user request, 2026-12-10). What its marks mean and where its data comes
// from is the tooltip of the row, and the panel of a mark gives its source.
import type { OutageMapResponse } from "@grideye/shared";
import type { ReactNode } from "react";
import { formatCount } from "@/lib/format";
import type { LayerToggles } from "./belgium-grid-layers";
import { outageSourceText } from "./outage-layers";

type ToggleKey = keyof LayerToggles;

/** A line sample: `width` in px, a dash for HVDC and planned lines. */
function LineSwatch({
  className,
  width,
  dash,
}: {
  className: string;
  width: number;
  dash?: string;
}) {
  return (
    <svg viewBox="0 0 24 12" aria-hidden="true" className={`h-3 w-6 shrink-0 ${className}`}>
      <line
        x1="1"
        y1="6"
        x2="23"
        y2="6"
        stroke="currentColor"
        strokeWidth={width}
        strokeDasharray={dash}
        strokeLinecap={dash ? "butt" : "round"}
      />
    </svg>
  );
}

/** A point sample in the same 24 × 12 box as a line sample. */
function MarkSwatch({ children }: { children: ReactNode }) {
  return (
    <svg viewBox="0 0 24 12" aria-hidden="true" className="h-3 w-6 shrink-0">
      {children}
    </svg>
  );
}

function Row({
  swatch,
  label,
  note,
  hint,
  toggle,
}: {
  swatch: ReactNode;
  label: string;
  /** A count or a short state at the right of the label. */
  note?: string;
  /** What the marks of the row mean, and where its data comes from: the tooltip of the row. */
  hint?: string;
  toggle?: { on: boolean; onChange: () => void };
}) {
  const body = (
    <>
      {swatch}
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {note ? <span className="shrink-0 text-muted-foreground tabular-nums">{note}</span> : null}
    </>
  );
  if (!toggle) {
    return (
      <div title={hint} className="flex h-6 items-center gap-2 px-1.5 text-foreground">
        {body}
      </div>
    );
  }
  return (
    <button
      type="button"
      role="switch"
      aria-checked={toggle.on}
      onClick={toggle.onChange}
      title={hint}
      className={`flex h-6 w-full cursor-pointer items-center gap-2 rounded px-1.5 text-left hover:bg-muted ${
        toggle.on ? "text-foreground" : "text-muted-foreground"
      }`}
    >
      {body}
      <span
        aria-hidden="true"
        className={`relative h-3.5 w-6 shrink-0 rounded-full transition-colors duration-150 ${
          toggle.on ? "bg-primary" : "bg-border-strong"
        }`}
      >
        <span
          className={`absolute top-0.5 left-0.5 size-2.5 rounded-full bg-card transition-transform duration-150 ease-out motion-reduce:transition-none ${
            toggle.on ? "translate-x-2.5" : ""
          }`}
        />
      </span>
    </button>
  );
}

export function MapLegend({
  toggles,
  onToggle,
  events,
  weather,
  weatherHazards,
  outages,
}: {
  toggles: LayerToggles;
  onToggle: (key: ToggleKey) => void;
  /** The count of each signal layer on the map. Null: not loaded yet. "offline": the request failed. */
  events: number | "offline" | null;
  weather: number | "offline" | null;
  /** The hazards of the forecast on the map now, in words. */
  weatherHazards: string[];
  outages: { data: OutageMapResponse | undefined; offline: boolean };
}) {
  const toggle = (key: ToggleKey) => ({ on: toggles[key], onChange: () => onToggle(key) });
  const count = (value: number | "offline" | null) =>
    value === null ? undefined : value === "offline" ? "offline" : formatCount(value);
  const outageData = outages.data;
  const outageHint = [
    "Thick and dark: forced. Thin and grey: planned. Size: unavailable MW.",
    outageData ? `${outageSourceText(outageData)}.` : "",
    outageData && outageData.unplaced > 0
      ? `${formatCount(outageData.unplaced)} more have no place on the map.`
      : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <section
      aria-label="Map layers"
      className="pointer-events-auto max-h-[calc(100cqh-5.5rem)] w-[236px] shrink-0 overflow-y-auto rounded-lg border border-border-strong bg-card p-2 text-xs text-card-foreground shadow-sm max-sm:hidden"
    >
      <h2 className="px-1.5 pb-1 text-[11px] font-medium text-muted-foreground">Grid</h2>
      <Row
        swatch={<LineSwatch className="text-map-grid" width={3.6} />}
        label="Elia Group, 380 kV"
      />
      <Row
        swatch={<LineSwatch className="text-map-grid" width={1.8} />}
        label="Elia Group, 220 kV"
      />
      <Row
        swatch={<LineSwatch className="text-map-grid" width={3} dash="6 4" />}
        label="HVDC link"
      />
      <Row
        swatch={<LineSwatch className="text-map-grid-minor" width={1.6} />}
        label="Belgium, 150 and 70 kV"
        toggle={toggle("lowerVoltage")}
      />
      <Row
        swatch={<LineSwatch className="text-map-partner" width={1.6} />}
        label="Other operators"
        toggle={toggle("partnerGrid")}
      />
      <Row
        swatch={<LineSwatch className="text-map-partner" width={1.6} dash="3 3" />}
        label="Planned lines"
        toggle={toggle("planned")}
      />
      <Row
        swatch={
          <MarkSwatch>
            <circle cx="12" cy="6" r="3.4" className="fill-card stroke-map-grid" strokeWidth="2" />
          </MarkSwatch>
        }
        label="Substations"
        toggle={toggle("substations")}
      />
      <Row
        swatch={
          <MarkSwatch>
            <rect x="2" y="3" width="6" height="6" className="fill-map-plant" />
            <rect x="11.5" y="1" width="10" height="10" className="fill-map-plant" />
          </MarkSwatch>
        }
        label="Plants, size by MW"
        hint="Hollow: in construction or being closed."
        toggle={toggle("plants")}
      />

      <div className="mt-1.5 flex items-baseline justify-between border-t border-border px-1.5 pt-2 pb-1">
        <h2 className="text-[11px] font-medium text-muted-foreground">Signals</h2>
        <span className="flex items-center gap-2.5 text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <span
              aria-hidden="true"
              className="size-2 rounded-full border border-map-act-edge bg-critical"
            />
            Act now
          </span>
          <span className="inline-flex items-center gap-1">
            <span
              aria-hidden="true"
              className="size-2 rounded-full border border-map-prepare-edge bg-warning"
            />
            Prepare
          </span>
        </span>
      </div>
      <Row
        swatch={
          <MarkSwatch>
            <circle
              cx="6"
              cy="6"
              r="3.9"
              className="fill-critical stroke-map-act-edge"
              strokeWidth="1.2"
            />
            <circle
              cx="18"
              cy="6"
              r="3.9"
              className="fill-warning stroke-map-prepare-edge"
              strokeWidth="1.2"
            />
          </MarkSwatch>
        }
        label="Events"
        note={count(events)}
        hint="With a ring: the place is a region or a country."
        toggle={toggle("events")}
      />
      <Row
        swatch={
          <MarkSwatch>
            <path
              d="M6 1.2 10.8 6 6 10.8 1.2 6Z"
              className="fill-critical stroke-map-act-edge"
              strokeWidth="1.2"
              strokeLinejoin="miter"
            />
            <path
              d="M18 1.2 22.8 6 18 10.8 13.2 6Z"
              className="fill-warning stroke-map-prepare-edge"
              strokeWidth="1.2"
              strokeLinejoin="miter"
            />
          </MarkSwatch>
        }
        label="Weather forecast"
        note={count(weather)}
        hint={`${weatherHazards.length > 0 ? `${weatherHazards.join(", ")}. ` : ""}Rule-based chance from the forecast.`}
        toggle={toggle("weather")}
      />
      <Row
        swatch={
          <MarkSwatch>
            <circle cx="6" cy="6" r="4" className="fill-none stroke-foreground" strokeWidth="2.4" />
            <circle
              cx="18"
              cy="6"
              r="4"
              className="fill-none stroke-map-partner-mark"
              strokeWidth="1.6"
            />
          </MarkSwatch>
        }
        label="Outages"
        note={count(outages.offline ? "offline" : outageData ? outageData.items.length : null)}
        hint={outageHint}
        toggle={toggle("outages")}
      />
    </section>
  );
}
