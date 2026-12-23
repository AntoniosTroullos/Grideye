// Query options of the top-bar status (GET /api/status). Each page shows the bar, and a page can stay
// open for a long time, so it asks again each minute.
// This module has no server-only and no client-only import.
import { type SystemStatus, systemStatusSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

async function fetchStatus(signal: AbortSignal): Promise<SystemStatus> {
  const response = await fetch("/api/status", { signal });
  // The session has ended: every page asks for the status, so this one place goes to the login.
  if (response.status === 401 && typeof window !== "undefined") {
    const { pathname, search } = window.location;
    window.location.assign(`/login?next=${encodeURIComponent(pathname + search)}`);
  }
  if (!response.ok) throw new Error(`The status answered HTTP ${response.status}.`);
  return systemStatusSchema.parse(await response.json());
}

export const statusQueries = {
  current: () =>
    queryOptions({
      queryKey: queryKeys.status.current(),
      queryFn: ({ signal }) => fetchStatus(signal),
      staleTime: 30_000,
      refetchInterval: 60_000,
    }),
};
