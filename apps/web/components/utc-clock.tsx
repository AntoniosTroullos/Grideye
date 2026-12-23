"use client";

// The UTC clock of the top bar: `10 Dec · 10:11 UTC`, with the day and the
// time of the event times. useSyncExternalStore reads the clock: the server render has no time, so the
// server render and the browser render agree, and the clock renders again only when the minute changes.
import { cn } from "cn";
import { useSyncExternalStore } from "react";
import { formatUtcDay, formatUtcTime } from "@/lib/format";

function subscribe(onTick: () => void) {
  const id = window.setInterval(onTick, 1000);
  return () => window.clearInterval(id);
}

function currentMinute(): number {
  return Math.floor(Date.now() / 60_000);
}

/** `dayClassName` goes on the day part, so that a narrow bar can hide it and keep the time. */
export function UtcClock({
  className,
  dayClassName,
}: {
  className?: string;
  dayClassName?: string;
}) {
  const minute = useSyncExternalStore(subscribe, currentMinute, () => null);
  const iso = minute === null ? null : new Date(minute * 60_000).toISOString();

  // Two layers in one grid cell. The hidden text keeps the width of the clock before the browser
  // gives the time, so the items to its left do not move when the time comes in.
  return (
    <span
      className={cn(
        "inline-grid justify-items-end font-mono text-xs tracking-wide whitespace-nowrap text-muted-foreground tabular-nums",
        className,
      )}
    >
      <span aria-hidden="true" className="invisible col-start-1 row-start-1">
        <span className={dayClassName}>00 Xxx · </span>00:00 UTC
      </span>
      {iso === null ? null : (
        <time dateTime={iso} className="col-start-1 row-start-1">
          <span className="sr-only">Current time: </span>
          <span className={dayClassName}>{formatUtcDay(iso)} · </span>
          {formatUtcTime(iso)}
        </time>
      )}
    </span>
  );
}
