// The log of the alert bot (the page /administration/logs, user request of 2026-12-11): one item for
// each `notification` row, that is one message to one channel, newest first. The API writes the rows
// (apps/api/app/alerts); the web only reads them.
import { z } from "zod";
import { dataOriginSchema } from "./enums";

export const NOTIFICATION_LOG_PAGE_SIZE = 50;

/** What the message was. `other`: an alert whose row is gone, and whose text names no kind. */
export const NOTIFICATION_KINDS = [
  "event_alert",
  "weather_alert",
  "digest",
  "test",
  "other",
] as const;
export type NotificationKind = (typeof NOTIFICATION_KINDS)[number];

/** Query of GET /api/notifications. Counts from 1. */
export const notificationLogQuerySchema = z.object({
  page: z.coerce.number().int().min(1).max(100_000).default(1),
});
export type NotificationLogQuery = z.infer<typeof notificationLogQuerySchema>;

export const notificationLogItemSchema = z.object({
  id: z.uuid(),
  /** When the API wrote the row: the time of the try. */
  createdAt: z.iso.datetime({ offset: true }),
  /** `slack`, `teams`, `email`; `chat` or `email` when an alert asked for a kind of channel that is not set; `none` in sandbox mode with no channel set. */
  channel: z.string(),
  kind: z.enum(NOTIFICATION_KINDS),
  /** The alert level of `alert-v1` (Prepare, Act, Emergency). Null: not an alert. */
  level: z.string().nullable(),
  /** What the message was about: the event headline, the place and the hazard, the date of the digest. */
  subject: z.string().nullable(),
  /** The data origin of the event of an event alert. Null: not an event alert. */
  subjectOrigin: dataOriginSchema.nullable(),
  /** `recorded`: sandbox mode, nothing was sent. */
  status: z.enum(["pending", "recorded", "sent", "failed"]),
  /** Why the try failed. */
  error: z.string().nullable(),
});
export type NotificationLogItem = z.infer<typeof notificationLogItemSchema>;

/** Answer of GET /api/notifications: one page of the log. */
export const notificationLogResponseSchema = z.object({
  items: z.array(notificationLogItemSchema),
  page: z.number().int().min(1),
  pageSize: z.number().int().min(1),
  total: z.number().int().min(0),
});
export type NotificationLogResponse = z.infer<typeof notificationLogResponseSchema>;
