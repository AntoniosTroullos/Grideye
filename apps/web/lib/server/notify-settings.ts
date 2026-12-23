// The channel switches of the signed-in person (GET and PATCH /v1/ui/notification-channels).
import "server-only";
import {
  NOTIFY_CHANNELS,
  type NotifyChannelSettings,
  type NotifyChannelUpdate,
  notifyChannelIdSchema,
} from "@grideye/shared";
import { z } from "zod";
import { readUi } from "./api";

const switchesSchema = z.object({
  channels: z.array(z.object({ id: notifyChannelIdSchema, enabled: z.boolean() })),
});

/** Every channel in the order of the page, with its name. */
function named({ channels }: z.infer<typeof switchesSchema>): NotifyChannelSettings {
  const enabled = new Map(channels.map((channel) => [channel.id, channel.enabled]));
  return {
    channels: NOTIFY_CHANNELS.map(({ id, label }) => ({
      id,
      label,
      enabled: enabled.get(id) ?? false,
    })),
  };
}

export async function getNotifyChannelSettings(): Promise<NotifyChannelSettings> {
  return named(await readUi("notification-channels", switchesSchema));
}

export async function setNotifyChannel(
  update: NotifyChannelUpdate,
): Promise<NotifyChannelSettings> {
  return named(
    await readUi("notification-channels", switchesSchema, { method: "PATCH", body: update }),
  );
}
