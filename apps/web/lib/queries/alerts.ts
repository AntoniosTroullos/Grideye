// Query options of the Emergency alerts (the toast of the live map, emergency-toasts.tsx).
// This module has no server-only and no client-only import.
import { type EmergencyAlertsResponse, emergencyAlertsResponseSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

/** An Emergency must show at once: the map asks every few seconds. The answer is small. */
const EMERGENCY_POLL_MS = 5_000;

async function fetchEmergencyAlerts(signal: AbortSignal): Promise<EmergencyAlertsResponse> {
  const response = await fetch("/api/alerts/emergency", { signal });
  if (!response.ok) throw new Error(`The emergency alerts answered HTTP ${response.status}.`);
  return emergencyAlertsResponseSchema.parse(await response.json());
}

export const alertQueries = {
  emergency: () =>
    queryOptions({
      queryKey: queryKeys.alerts.emergency(),
      queryFn: ({ signal }) => fetchEmergencyAlerts(signal),
      refetchInterval: EMERGENCY_POLL_MS,
      staleTime: 0,
    }),
};
