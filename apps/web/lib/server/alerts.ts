// The Emergency alerts for the toasts of the live map (GET /v1/ui/alerts/emergency).
import "server-only";
import { type EmergencyAlertsResponse, emergencyAlertsResponseSchema } from "@grideye/shared";
import { readUi } from "./api";

export function listEmergencyAlerts(): Promise<EmergencyAlertsResponse> {
  return readUi("alerts/emergency", emergencyAlertsResponseSchema);
}
