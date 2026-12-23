// POST /api/scenario-chat: one turn of the scenario chat with the chat. The answer is a
// stream of JSON lines (`scenarioChatEventSchema`, one event on each line). When the browser closes the
// connection, the calls to the API stop too. With the field `chat`, the turn goes into that stored chat
// at its end (`scenario-chats.ts`). 
import { scenarioChatBodySchema, scenarioChatTurnMetaSchema } from "@grideye/shared";
import { sessionToken } from "@/lib/server/api";
import { scenarioChatStream } from "@/lib/server/scenario-chat";
import { recordScenarioChatTurn } from "@/lib/server/scenario-chats";

/** The engine calculates in this request. */
export const maxDuration = 60;

/** The conversation comes back with each message. A longer one is not a chat of this page. */
const MAX_BODY_CHARACTERS = 1_500_000;

export async function POST(request: Request) {
  const text = await request.text();
  if (text.length > MAX_BODY_CHARACTERS) {
    return Response.json(
      { error: "The conversation is too long. Start a new conversation." },
      { status: 413 },
    );
  }
  let json: unknown = null;
  try {
    json = JSON.parse(text);
  } catch {
    // The schema check below answers.
  }
  const body = scenarioChatBodySchema.safeParse(json);
  if (!body.success) {
    return Response.json(
      { error: body.error.issues[0]?.message ?? "The request is not valid." },
      { status: 400 },
    );
  }
  // The chat of the page (`/operations/scenarios/<id>`): the turn goes into it at its end.
  const chat = scenarioChatTurnMetaSchema.safeParse((json as { chat?: unknown } | null)?.chat);
  const token = await sessionToken();
  const stream = scenarioChatStream(body.data, request.signal, token);
  return new Response(
    chat.success ? recordScenarioChatTurn(stream, chat.data, body.data.eventId ?? null, token) : stream,
    {
      headers: {
        "content-type": "application/x-ndjson; charset=utf-8",
        "cache-control": "no-store",
      },
    },
  );
}
