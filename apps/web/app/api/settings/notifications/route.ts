// GET and PATCH /api/settings/notifications: the on/off switch of each alert-bot channel (the block
// "Notifications" of the Settings page, user request of 2026-12-11). The API reads the switches for
// each message, so a change counts from the next message. No login in v1, as the other routes of the
// web. `connection()` makes the GET run for each request (guide "Route Handlers").
import { notifyChannelUpdateSchema } from "@grideye/shared";
import { connection } from "next/server";
import { getNotifyChannelSettings, setNotifyChannel } from "@/lib/server/notify-settings";

function failure(route: string, msg: string, error: unknown, text: string) {
  // One JSON log line. The client gets only a general text.
  console.error(
    JSON.stringify({
      level: "error",
      service: "web",
      route,
      msg,
      error: error instanceof Error ? error.message : String(error),
    }),
  );
  return Response.json({ error: text }, { status: 503 });
}

export async function GET() {
  await connection();
  try {
    return Response.json(await getNotifyChannelSettings());
  } catch (error) {
    return failure(
      "GET /api/settings/notifications",
      "the channel switches read failed",
      error,
      "The notification settings are not available now.",
    );
  }
}

export async function PATCH(request: Request) {
  const body = notifyChannelUpdateSchema.safeParse(await request.json().catch(() => null));
  if (!body.success) {
    return Response.json({ error: "The change is not valid." }, { status: 400 });
  }
  try {
    const settings = await setNotifyChannel(body.data);
    console.log(
      JSON.stringify({
        level: "info",
        service: "web",
        route: "PATCH /api/settings/notifications",
        msg: body.data.enabled ? "channel on" : "channel off",
        channel: body.data.channel,
      }),
    );
    return Response.json(settings);
  } catch (error) {
    return failure(
      "PATCH /api/settings/notifications",
      "the channel switch write failed",
      error,
      "The change was not saved.",
    );
  }
}
