// Query options of the log of the alert bot (the page /administration/logs). The server component and
// the client component use the same key; the server replaces `queryFn` with a direct database read.
// This module has no server-only and no client-only import.
import { type NotificationLogResponse, notificationLogResponseSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

async function fetchLog(page: number, signal: AbortSignal): Promise<NotificationLogResponse> {
  const response = await fetch(`/api/notifications?page=${page}`, { signal });
  if (!response.ok) throw new Error(`The log answered HTTP ${response.status}.`);
  return notificationLogResponseSchema.parse(await response.json());
}

export const notificationLogQueries = {
  /** One page of the log, newest first. The API adds rows at any time, so the page asks again each 30 s. */
  page: (page: number) =>
    queryOptions({
      queryKey: queryKeys.notificationLog.page(page),
      queryFn: ({ signal }) => fetchLog(page, signal),
      staleTime: 15_000,
      refetchInterval: 30_000,
    }),
};
