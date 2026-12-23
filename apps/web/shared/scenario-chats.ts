// Stored chats of the Scenario Builder: the page `/operations/scenarios/<id>`.
// The chat route stores each turn at its end: the message of the person and the event lines of the
// answer stream. The page builds its state again from these lines with the same pure functions that
// read the live stream, so a stored chat looks the same as the live one.
import { z } from "zod";
import { type ScenarioChatEvent, scenarioChatEventSchema } from "./dto";

/** The most turns that one chat stores (the history for the chat has at most 300 messages). */
export const MAX_STORED_TURNS = 150;

/** One turn of a stored chat: what the log showed for the person, then the lines of the answer. */
export const storedChatTurnSchema = z.object({
  /** The message as the log shows it: the text, or the summary of the answers of the form. */
  message: z.string().max(4000),
  /** The headline of the event that the chat started from (first turn only). */
  eventHeading: z.string().max(400).nullable(),
  /** True: the message is the answers of the question form. */
  answers: z.boolean(),
  /** The lines of the answer stream, with the pieces of text joined (`compactChatEvents`). */
  events: z.array(scenarioChatEventSchema),
  /** True: the answer stream stopped before its `done` or `error` line (Stop, or the page closed). */
  stopped: z.boolean(),
  at: z.iso.datetime(),
});
export type StoredChatTurn = z.infer<typeof storedChatTurnSchema>;

/**
 * The chat of a message: the field `chat` of the body of POST /api/scenario-chat, next to the fields of
 * `scenarioChatBodySchema`. With it, the route stores the turn in that chat at its end.
 */
export const scenarioChatTurnMetaSchema = z.object({
  chatId: z.uuid(),
  /** The message as the log shows it (the text, or the summary of the answers of the form). */
  message: z.string().max(4000),
  eventHeading: z.string().max(400).nullable(),
  answers: z.boolean(),
});
export type ScenarioChatTurnMeta = z.infer<typeof scenarioChatTurnMetaSchema>;

/** One chat in the history of the Scenario Builder (the start page and GET /api/scenario-chats). */
export const scenarioChatListItemSchema = z.object({
  id: z.uuid(),
  /** The headline of the event that the chat started from, else its first message. */
  title: z.string(),
  fromEvent: z.boolean(),
  /** The scenarios that the chat created. */
  scenarios: z.number().int().min(0),
  updatedAt: z.iso.datetime(),
});
export type ScenarioChatListItem = z.infer<typeof scenarioChatListItemSchema>;

/** Body of GET /api/scenario-chats: the chats with the newest change first. */
export const scenarioChatListSchema = z.object({ items: z.array(scenarioChatListItemSchema) });

/** A stored chat, as the page reads it. */
export interface StoredScenarioChat {
  id: string;
  title: string;
  eventId: string | null;
  turns: StoredChatTurn[];
}

/**
 * The lines of one answer with the pieces of text and of notes joined: a run of `text` lines (or of
 * `note` lines) becomes one line. The log reads the joined lines the same way, because it adds each
 * piece to the text of the round.
 */
export function compactChatEvents(events: readonly ScenarioChatEvent[]): ScenarioChatEvent[] {
  const out: ScenarioChatEvent[] = [];
  for (const event of events) {
    const last = out.at(-1);
    if ((event.type === "text" || event.type === "note") && last?.type === event.type) {
      out[out.length - 1] = { type: event.type, text: last.text + event.text };
    } else {
      out.push(event);
    }
  }
  return out;
}
