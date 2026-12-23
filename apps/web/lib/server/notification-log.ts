// The messages to the signed-in person, one row for each channel (GET /v1/ui/notifications).
import "server-only";
import {
  type NotificationLogQuery,
  type NotificationLogResponse,
  notificationLogResponseSchema,
} from "@grideye/shared";
import { queryOf, readUi } from "./api";

export function listNotificationLog(query: NotificationLogQuery): Promise<NotificationLogResponse> {
  return readUi(`notifications${queryOf(query)}`, notificationLogResponseSchema);
}
