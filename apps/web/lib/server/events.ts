// The event list and the pins of the map (GET /v1/ui/events, /v1/ui/events/map).
import "server-only";
import {
  type EventListQuery,
  type EventListResponse,
  eventListResponseSchema,
  type MapEventsResponse,
  mapEventsResponseSchema,
} from "@grideye/shared";
import { ApiError, queryOf, readUi } from "./api";

export class InvalidCursorError extends Error {
  override readonly name = "InvalidCursorError";
}

export async function listEvents(query: Partial<EventListQuery>): Promise<EventListResponse> {
  try {
    return await readUi(`events${queryOf(query)}`, eventListResponseSchema);
  } catch (error) {
    if (error instanceof ApiError && error.status === 400) {
      throw new InvalidCursorError(error.message);
    }
    throw error;
  }
}

export function listMapEvents(): Promise<MapEventsResponse> {
  return readUi("events/map", mapEventsResponseSchema);
}
