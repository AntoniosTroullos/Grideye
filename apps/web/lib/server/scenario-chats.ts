// The stored chats of the Scenario Builder (/v1/ui/scenario-chats), private to the person: one chat for
// each page `/operations/scenarios/<id>`. The chat route copies the lines of each answer as they stream
// and adds the turn at its end (`recordScenarioChatTurn`); the page reads the chat when it opens
// (`getScenarioChat`). "Delete scenario" on the page deletes the chat with its engine runs
// (`deleteScenarioChat`).
import "server-only";
import {
  compactChatEvents,
  type ScenarioChatEvent,
  type ScenarioChatListItem,
  type ScenarioChatTurnMeta,
  scenarioChatEventSchema,
  scenarioChatListSchema,
  type StoredChatTurn,
  type StoredScenarioChat,
  storedChatTurnSchema,
} from "@grideye/shared";
import { z } from "zod";
import { callApi, findUi, queryOf, readUi } from "./api";

const storedChatSchema = z.object({
  id: z.uuid(),
  title: z.string(),
  eventId: z.uuid().nullable(),
  turns: z.array(z.unknown()),
});

/** One stored chat. Null: no chat with this id. */
export async function getScenarioChat(id: string): Promise<StoredScenarioChat | null> {
  const chat = await findUi(`scenario-chats/${id}`, storedChatSchema);
  if (!chat) return null;
  const turns: StoredChatTurn[] = [];
  for (const item of chat.turns) {
    const turn = storedChatTurnSchema.safeParse(item);
    // A turn that cannot be read ends the chat there: the later turns answer it.
    if (!turn.success) break;
    turns.push(turn.data);
  }
  return { ...chat, turns };
}

/** The chats with the newest change first. */
export async function listScenarioChats(limit: number): Promise<ScenarioChatListItem[]> {
  return (await readUi(`scenario-chats${queryOf({ limit })}`, scenarioChatListSchema)).items;
}

/** Deletes one chat with the engine runs that only this chat has. Null: no chat with this id. */
export function deleteScenarioChat(id: string): Promise<{ runs: number } | null> {
  return findUi(`scenario-chats/${id}`, z.object({ runs: z.number().int().min(0) }), {
    method: "DELETE",
  });
}

/** The headline of an event, for the first message of a chat from it. Null: no such event. */
export async function getEventHeading(id: string): Promise<string | null> {
  return (await findUi(`events/${id}/heading`, z.object({ heading: z.string() })))?.heading ?? null;
}

function log(level: "info" | "error", msg: string, extra: Record<string, unknown> = {}) {
  // One JSON log line. Never the conversation text.
  console[level === "info" ? "log" : level](
    JSON.stringify({ level, service: "web", route: "POST /api/scenario-chat", msg, ...extra }),
  );
}

/**
 * The answer stream, unchanged, and a copy of its lines for the chat `meta.chatId`. When the stream
 * ends, or the browser closes it (Stop, or the page closed), the turn goes into the chat. A turn with
 * no `done` and no `error` line is stored as stopped. A failed store does not stop the answer.
 */
export function recordScenarioChatTurn(
  source: ReadableStream<Uint8Array>,
  meta: ScenarioChatTurnMeta,
  eventId: string | null,
  token: string | null,
): ReadableStream<Uint8Array> {
  const reader = source.getReader();
  const decoder = new TextDecoder();
  const events: ScenarioChatEvent[] = [];
  let buffer = "";
  let stored = false;

  const read = (line: string) => {
    if (!line.trim()) return;
    try {
      const parsed = scenarioChatEventSchema.safeParse(JSON.parse(line));
      if (parsed.success) events.push(parsed.data);
    } catch {
      // Not a line of the stream: nothing to store.
    }
  };
  const readLines = (final: boolean) => {
    const lines = buffer.split("\n");
    buffer = final ? "" : (lines.pop() ?? "");
    for (const line of lines) read(line);
  };
  const store = async () => {
    if (stored) return;
    stored = true;
    const ended = events.some((item) => item.type === "done" || item.type === "error");
    const turn: StoredChatTurn = {
      message: meta.message,
      eventHeading: meta.eventHeading,
      answers: meta.answers,
      events: compactChatEvents(events),
      stopped: !ended,
      at: new Date().toISOString(),
    };
    // The cookie of the request is not readable at the end of the stream: the caller gave the token.
    return callApi(`/v1/ui/scenario-chats/${meta.chatId}/turns`, {
      method: "POST",
      body: { turn, eventId },
      token,
    }).then(
      () => log("info", "chat turn stored", { chatId: meta.chatId, lines: turn.events.length }),
      (error: unknown) =>
        log("error", "chat turn not stored", {
          chatId: meta.chatId,
          error: error instanceof Error ? error.message : String(error),
        }),
    );
  };

  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      const { done, value } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        readLines(true);
        // Before the close: a serverless function can stop as soon as its answer ends.
        await store();
        controller.close();
        return;
      }
      buffer += decoder.decode(value, { stream: true });
      readLines(false);
      controller.enqueue(value);
    },
    async cancel(reason) {
      readLines(true);
      await store();
      await reader.cancel(reason);
    },
  });
}
