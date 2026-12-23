// The state that each page shows at the right of the top bar (GET /v1/ui/status).
import "server-only";
import { type SystemStatus, systemStatusSchema } from "@grideye/shared";
import { readUi } from "./api";

export function getSystemStatus(): Promise<SystemStatus> {
  return readUi("status", systemStatusSchema);
}
