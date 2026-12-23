// The settings of the Settings page in the browser: the on/off switches of the alert-bot channels
// (GET /api/settings/notifications) and the call that changes one (PATCH, a mutation). TanStack Query
// with the central key factory; Zod checks the answer.
// This module has no server-only and no client-only import.
import {
  type NotifyChannelSettings,
  notifyChannelSettingsSchema,
  type NotifyChannelUpdate,
} from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";

const errorBodySchema = z.object({ error: z.string() });

async function readSettings(response: Response, what: string): Promise<NotifyChannelSettings> {
  if (!response.ok) {
    const body = errorBodySchema.safeParse(await response.json().catch(() => null));
    throw new Error(body.success ? body.data.error : `${what} answered HTTP ${response.status}.`);
  }
  return notifyChannelSettingsSchema.parse(await response.json());
}

export const settingsApi = {
  /** Turns one channel on or off. The answer has all switches after the change. */
  setNotifyChannel: async (update: NotifyChannelUpdate): Promise<NotifyChannelSettings> =>
    readSettings(
      await fetch("/api/settings/notifications", {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(update),
      }),
      "The change",
    ),
};

export const settingsQueries = {
  notifications: () =>
    queryOptions({
      queryKey: queryKeys.settings.notifications(),
      queryFn: async ({ signal }) =>
        readSettings(
          await fetch("/api/settings/notifications", { signal }),
          "The notification settings",
        ),
    }),
};
