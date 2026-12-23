// The channels of the alerts that a person can switch on and off (the block "Notifications" of the
// Settings page). The switches belong to the signed-in person. A message in the app is always on, so it
// has no switch. The API sends to a real channel only when an administrator set it up and turned live
// sending on; until then it only records the message.
import { z } from "zod";

export const NOTIFY_CHANNEL_IDS = ["web_push", "email", "sms"] as const;
export const notifyChannelIdSchema = z.enum(NOTIFY_CHANNEL_IDS);
export type NotifyChannelId = z.infer<typeof notifyChannelIdSchema>;

/** Each channel with its name on the page. */
export const NOTIFY_CHANNELS: ReadonlyArray<{
  id: NotifyChannelId;
  label: string;
}> = [
  { id: "web_push", label: "Web push" },
  { id: "email", label: "Email" },
  { id: "sms", label: "SMS" },
];

/** Answer of GET and PATCH /api/settings/notifications: every channel, in the order of the page. */
export const notifyChannelSettingsSchema = z.object({
  channels: z.array(
    z.object({ id: notifyChannelIdSchema, label: z.string(), enabled: z.boolean() }),
  ),
});
export type NotifyChannelSettings = z.infer<typeof notifyChannelSettingsSchema>;

/** Body of PATCH /api/settings/notifications: one switch. */
export const notifyChannelUpdateSchema = z
  .object({ channel: notifyChannelIdSchema, enabled: z.boolean() })
  .strict();
export type NotifyChannelUpdate = z.infer<typeof notifyChannelUpdateSchema>;
