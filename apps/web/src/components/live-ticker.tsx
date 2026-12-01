"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Radio } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { useShell } from "./shell-context";

const DOT: Record<string, string> = { P0: "bg-crit", P1: "bg-warn", P2: "bg-blue", P3: "bg-muted" };

/** Newest events across every source, scrolling in the top bar. Pauses on hover; static when the user prefers reduced motion. */
export function LiveTicker() {
  const { filters } = useShell();
  useHourlyRefresh();
  const q = useApi<{ items: EventSummary[] }>(`events?sort=recent&limit=12&days=${Math.max(filters.days, 7)}`, { refetchInterval: 60_000 });
  const items = q.data?.items ?? [];
  if (!items.length) return null;
  const row = items.map((e) => (
    <Link key={e.id} href={`/events/${e.id}`} className="inline-flex items-center gap-1.5 px-3 text-[12px] text-muted hover:text-fg">
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT[e.priority ?? "P3"] ?? "bg-muted"}`} />
      {e.status === "unverified" && <span className="text-[10px] font-semibold text-warn">UNVERIFIED</span>}
      <span className="max-w-[340px] truncate">{e.title}</span>
      <span className="text-[10.5px] text-faint">{ago(e.last_updated_at ?? e.first_published_at)}</span>
    </Link>
  ));
  return (
    <div className="group sticky top-12 z-20 flex h-7 items-center overflow-hidden border-b border-line bg-bg/95 px-4 backdrop-blur" aria-label="Latest events">
      <span className="z-10 mr-1 flex shrink-0 items-center gap-1 bg-bg pr-2 text-[10.5px] font-semibold uppercase tracking-wide text-faint"><Radio className="h-3 w-3 text-ok" />Latest</span>
      <div className="ticker-mask min-w-0 flex-1 overflow-hidden">
        <div className="ticker-track flex w-max whitespace-nowrap group-hover:[animation-play-state:paused]">{row}<span aria-hidden className="inline-flex">{row}</span></div>
      </div>
    </div>
  );
}

/**
 * Asks the API to refresh public data (market series, live news). The API itself runs it at most once
 * per hour; the browser only asks once per tab every 20 minutes, then reloads data if anything new came in.
 */
function useHourlyRefresh() {
  const qc = useQueryClient();
  useEffect(() => {
    const KEY = "gx-refresh-asked";
    try {
      const last = Number(sessionStorage.getItem(KEY) || 0);
      if (Date.now() - last < 20 * 60_000) return;
      sessionStorage.setItem(KEY, String(Date.now()));
    } catch { /* storage unavailable: ask anyway */ }
    api<{ refreshed: boolean }>("internal/refresh").then((r) => { if (r?.refreshed) qc.invalidateQueries(); }).catch(() => {});
  }, [qc]);
}
