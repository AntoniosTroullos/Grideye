// Query options of the event list. The server component and the client component use the same key; the
// server replaces `queryFn` with a direct database read (Next.js guide "TanStack Query").
// This module has no server-only and no client-only import.
import {
  type EventKind,
  type EventListResponse,
  eventListResponseSchema,
  type MapEventsResponse,
  mapEventsResponseSchema,
  type RiskCategory,
} from "@grideye/shared";
import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

export interface EventFilters {
  category?: RiskCategory;
  /** The kind of news. */
  kind?: EventKind;
  /** ISO 3166-1 alpha-2 code of the place. */
  country?: string;
  /** Percent: only the events with this confidence or more. */
  minConfidence?: number;
  /**
   * important (the default): only the events that a grid operator must act on or prepare for.
   * all: also the candidates and the events that the gate dismissed.
   */
  view?: "important" | "all";
}

export const EVENT_PAGE_SIZE = 30;

async function fetchEvents(
  filters: EventFilters,
  cursor: string | null,
  signal: AbortSignal,
): Promise<EventListResponse> {
  const params = new URLSearchParams({ limit: String(EVENT_PAGE_SIZE) });
  if (cursor) params.set("cursor", cursor);
  if (filters.category) params.set("category", filters.category);
  if (filters.kind) params.set("kind", filters.kind);
  if (filters.country) params.set("country", filters.country);
  if (filters.minConfidence) params.set("minConfidence", String(filters.minConfidence));
  if (filters.view === "all") params.set("view", "all");
  const response = await fetch(`/api/events?${params.toString()}`, { signal });
  if (!response.ok) throw new Error(`The event list answered HTTP ${response.status}.`);
  return eventListResponseSchema.parse(await response.json());
}

async function fetchMapEvents(signal: AbortSignal): Promise<MapEventsResponse> {
  const response = await fetch("/api/events/map", { signal });
  if (!response.ok) throw new Error(`The map events answered HTTP ${response.status}.`);
  return mapEventsResponseSchema.parse(await response.json());
}

export const eventQueries = {
  /** The pins of the map. The map stays open for a long time, so it asks again every 5 minutes.
   * New data also comes in when `DataRefresh` reports a refresh. Each answer uses the data transfer of the database. */
  map: () =>
    queryOptions({
      queryKey: queryKeys.events.map(),
      queryFn: ({ signal }) => fetchMapEvents(signal),
      staleTime: 30_000,
      refetchInterval: 5 * 60_000,
    }),
  list: (filters: EventFilters = {}) =>
    infiniteQueryOptions({
      queryKey: queryKeys.events.list(filters),
      queryFn: ({ pageParam, signal }) => fetchEvents(filters, pageParam, signal),
      initialPageParam: null as string | null,
      getNextPageParam: (lastPage) => lastPage.nextCursor,
      // The data from the server render stays fresh for this time, so the browser does not ask again
      // immediately.
      staleTime: 30_000,
    }),
};
