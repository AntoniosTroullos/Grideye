// The browser call of the scenario chat. One message is one POST, and the answer is a
// stream of JSON lines. The caller runs it in a TanStack Query mutation and gets each event while
// The chat writes. No data fetch in `useEffect`. Zod checks each line.
import {
  type ScenarioChatBody,
  type ScenarioChatEvent,
  type ScenarioChatTurnMeta,
  scenarioChatEventSchema,
} from "@grideye/shared";
import { z } from "zod";
import { ScenarioApiError } from "./scenarios";

const errorBodySchema = z.object({ error: z.string() });

/**
 * The input of the browser: the body of POST /api/scenario-chat. `chat` names the stored chat of the
 * page (`/operations/scenarios/<id>`): the server adds the turn to it at the end of the answer.
 */
export type ScenarioChatRequest = ScenarioChatBody & { chat?: ScenarioChatTurnMeta };

/** Sends one message and calls `onEvent` for each line of the answer, in order. */
export async function sendScenarioChat(
  body: ScenarioChatRequest,
  onEvent: (event: ScenarioChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/scenario-chat", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    const parsed = errorBodySchema.safeParse(await response.json().catch(() => null));
    throw new ScenarioApiError(
      parsed.success ? parsed.data.error : `The chat answered HTTP ${response.status}.`,
      response.status,
    );
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  const handle = (line: string) => {
    if (!line.trim()) return;
    const parsed = scenarioChatEventSchema.safeParse(JSON.parse(line));
    // A line that this version does not know is skipped: a newer server can add event types.
    if (parsed.success) onEvent(parsed.data);
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    let end = buffer.indexOf("\n");
    while (end >= 0) {
      handle(buffer.slice(0, end));
      buffer = buffer.slice(end + 1);
      end = buffer.indexOf("\n");
    }
  }
  handle(buffer);
}
