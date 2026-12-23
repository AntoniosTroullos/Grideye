// GET /api/notifications: one page of the log of the alert bot, for the page /administration/logs (user
// request of 2026-12-11). Read-only, only with a session. It reads the request, so it runs for each request
// (route handlers, "With Cache Components").
import { notificationLogQuerySchema } from "@grideye/shared";
import { signedOutResponse } from "@/lib/server/api";
import { listNotificationLog } from "@/lib/server/notification-log";

export async function GET(request: Request) {
  const params = Object.fromEntries(new URL(request.url).searchParams);
  const query = notificationLogQuerySchema.safeParse(params);
  if (!query.success) {
    return Response.json({ error: "The query is not valid." }, { status: 400 });
  }
  try {
    return Response.json(await listNotificationLog(query.data));
  } catch (error) {
    const signedOut = signedOutResponse(error);
    if (signedOut) return signedOut;
    // One JSON log line. The client gets only a general text.
    console.error(
      JSON.stringify({
        level: "error",
        service: "web",
        route: "GET /api/notifications",
        msg: "the notification log read failed",
        error: error instanceof Error ? error.message : String(error),
      }),
    );
    return Response.json({ error: "The log is not available now." }, { status: 503 });
  }
}
