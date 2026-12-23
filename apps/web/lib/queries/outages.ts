// Query options of the outages of the live map.
// This module has no server-only and no client-only import.
import { type OutageMapResponse, outageMapResponseSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

async function fetchMapOutages(signal: AbortSignal): Promise<OutageMapResponse> {
  const response = await fetch("/api/outages/map", { signal });
  if (!response.ok) throw new Error(`The map outages answered HTTP ${response.status}.`);
  return outageMapResponseSchema.parse(await response.json());
}

export const outageQueries = {
  /** The outages that cover the time now. An outage starts or ends at any time: ask each 10 minutes. */
  map: () =>
    queryOptions({
      queryKey: queryKeys.outages.map(),
      queryFn: ({ signal }) => fetchMapOutages(signal),
      staleTime: 5 * 60_000,
      refetchInterval: 10 * 60_000,
    }),
};
