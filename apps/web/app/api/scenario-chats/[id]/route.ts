// DELETE /api/scenario-chats/<id>: deletes one chat of the
// Scenario Builder with the engine runs that only this chat has ("Delete scenario" on its page). A chat
// that is not stored gives the same answer with `deleted: false`, so the call can run two times. No
// login in v1.
import { z } from "zod";
import { deleteScenarioChat } from "@/lib/server/scenario-chats";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";

export async function DELETE(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = z.uuid().safeParse((await context.params).id);
  if (!id.success) return Response.json({ error: "The chat id is not valid." }, { status: 400 });
  try {
    const deleted = await deleteScenarioChat(id.data);
    console.log(
      JSON.stringify({
        level: "info",
        service: "web",
        route: "DELETE /api/scenario-chats/<id>",
        msg: deleted ? "chat deleted" : "no chat to delete",
        chatId: id.data,
        runs: deleted?.runs ?? 0,
      }),
    );
    return Response.json({ deleted: deleted !== null, runs: deleted?.runs ?? 0 });
  } catch (error) {
    return scenarioErrorResponse("DELETE /api/scenario-chats/<id>", error);
  }
}
