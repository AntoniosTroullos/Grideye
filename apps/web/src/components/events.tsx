"use client";

import Link from "next/link";
import { useState } from "react";
import { Bookmark, BookmarkCheck, Building2, FileStack, MapPin } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, COUNTRY, eurM, fmtDate, num } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { geoCountries, useShell } from "./shell-context";
import { Badge, Empty, ErrorState, Input, Loading, OriginBadge, PriorityBadge, Select, StatusBadge, useDebounced } from "./ui";

export function EventRow({ e, compact }: { e: EventSummary; compact?: boolean }) {
  const save = useAction(() => api(`events/${e.id}/save`, { body: {} }), ["events", "dashboards"]);
  return (
    <div className={cn("group flex gap-3 border-b border-line px-3.5 py-2.5 last:border-0 hover:bg-panel-2/60", e.priority === "P0" && "border-l-2 border-l-crit")}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <PriorityBadge p={e.priority} />
          <StatusBadge s={e.status} />
          <Badge>{e.event_type_label}</Badge>
          {e.legal_stage && <Badge tone="accent" title="Legal stage">{e.legal_stage.replace("_", " ")}</Badge>}
          <OriginBadge o={e.data_origin} />
        </div>
        <Link href={`/events/${e.id}`} className="mt-1 block text-[13px] font-medium leading-snug hover:text-blue">{e.title}</Link>
        {!compact && <p className="mt-0.5 line-clamp-2 text-[12px] text-muted">{e.summary}</p>}
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-faint">
          <span title={`Published ${fmtDate(e.first_published_at, true)} · detected ${fmtDate(e.first_detected_at, true)}`}>{ago(e.first_published_at)}</span>
          {e.country && <span className="flex items-center gap-0.5"><MapPin className="h-3 w-3" />{e.region ? `${e.region}, ` : ""}{e.country} <span className="text-faint/70">({e.geo_precision})</span></span>}
          {e.companies.slice(0, 3).map((c) => (
            <Link key={c.id} href={`/companies/${c.id}`} className="flex items-center gap-0.5 hover:text-blue"><Building2 className="h-3 w-3" />{c.name}{c.role && c.role !== "mentioned" ? ` (${c.role})` : ""}</Link>
          ))}
          <span className="flex items-center gap-0.5" title="Documents / independent sources"><FileStack className="h-3 w-3" />{e.document_count} docs · {e.independent_source_count} independent</span>
          {e.amount_m_eur ? <span>{eurM(e.amount_m_eur)}</span> : null}
          {e.capacity_mw ? <span>{num(e.capacity_mw)} MW</span> : null}
          {e.deadline && <span className="text-warn">deadline {fmtDate(e.deadline)}</span>}
        </div>
      </div>
      {!compact && (
        <div className="flex shrink-0 flex-col items-end gap-1 text-right">
          <span className="text-[11px] text-faint" title="Relevance to the organization, 0-100 (see scoring)">rel. <span className="font-semibold text-fg tabular-nums">{e.relevance}</span></span>
          <span className="text-[11px] text-faint" title="Evidence confidence 0-1">conf. <span className="tabular-nums text-fg">{e.confidence.toFixed(2)}</span></span>
          <button aria-label={e.saved ? "Unsave" : "Save"} onClick={() => save.mutate(undefined)} className="text-faint hover:text-fg">
            {e.saved ? <BookmarkCheck className="h-4 w-4 text-accent" /> : <Bookmark className="h-4 w-4" />}
          </button>
        </div>
      )}
    </div>
  );
}

type FeedProps = { fixed?: Partial<{ event_type: string; status: string; priority: string; company_id: number }>; title?: string; hideFilters?: boolean; limit?: number; compact?: boolean };

export function EventFeed({ fixed = {}, hideFilters, limit = 50, compact }: FeedProps) {
  const { filters } = useShell();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const dq = useDebounced(q);
  const params = new URLSearchParams({ days: String(filters.days), limit: String(limit) });
  if (dq) params.set("q", dq);
  const t = fixed.event_type ?? type;
  if (t) params.set("event_type", t);
  if (fixed.status ?? status) params.set("status", (fixed.status ?? status) as string);
  if (fixed.priority ?? priority) params.set("priority", (fixed.priority ?? priority) as string);
  if (fixed.company_id) params.set("company_id", String(fixed.company_id));
  const res = useApi<{ total: number; items: EventSummary[]; event_types: Record<string, string> }>(`events?${params}`);
  const countries = geoCountries(filters.geo);
  const items = (res.data?.items ?? []).filter((e) => !countries || (e.country && countries.includes(e.country)) || (filters.geo === "home" && e.country === "EU"));

  return (
    <div>
      {!hideFilters && (
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-3.5 py-2.5">
          <Input placeholder="Filter by keyword…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-[260px]" aria-label="Keyword filter" />
          {!fixed.event_type && <Select label="Event type" value={type} onChange={setType} options={[{ value: "", label: "All types" }, ...Object.entries(res.data?.event_types ?? {}).map(([k, v]) => ({ value: k, label: v }))]} />}
          <Select label="Evidence status" value={status} onChange={setStatus} options={[{ value: "", label: "Any evidence" }, ...["confirmed", "corroborated", "unverified", "disputed", "superseded"].map((s) => ({ value: s, label: s }))]} />
          <Select label="Priority" value={priority} onChange={setPriority} options={[{ value: "", label: "Any priority" }, ...["P0", "P1", "P2", "P3"].map((s) => ({ value: s, label: s }))]} />
          <span className="ml-auto text-[11.5px] text-faint">{items.length} of {res.data?.total ?? 0} events · last {filters.days} days{countries ? ` · ${countries.map((c) => COUNTRY[c] ?? c).join(", ")}` : ""}</span>
        </div>
      )}
      {res.isLoading && <div className="p-4"><Loading rows={5} /></div>}
      {res.error && <div className="p-3"><ErrorState error={res.error} retry={res.refetch} /></div>}
      {res.data && !items.length && <Empty>No events match these filters. Widen the time window or geography in the top bar.</Empty>}
      {items.map((e) => <EventRow key={e.id} e={e} compact={compact} />)}
    </div>
  );
}
