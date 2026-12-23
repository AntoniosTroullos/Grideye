// The state of the scenario chat in the browser: what the log shows. Pure functions, so
// that each line of the answer stream changes the state in one known way.
import type { ScenarioChatEvent, ScenarioChatStatus, ScenarioQuestion } from "@grideye/shared";

/** One tool call of the chat, with what it gave the page. */
export interface ChatStep {
  id: string;
  /** The tool (`create_scenario`, `update_scenario`, ...). */
  name: string;
  label: string;
  state: "running" | "ok" | "failed";
  /**
   * The scenario that a create or update call made: its number in the chat (1 for the first scenario),
   * its version and its title.
   */
  scenario?: { action: "created" | "updated"; number: number; version: number; title: string };
}

/** One request to the chat: the text that it wrote, its short notes, then its tool calls. */
export interface ChatRound {
  text: string;
  note: string;
  steps: ChatStep[];
}

/** One message of the person and the answer to it. */
export interface ChatTurn {
  kind: "turn";
  key: string;
  message: string;
  /** The headline of the event that the person selected to start from. */
  eventHeading: string | null;
  /** True: the message is the answers of the question form (`scenario-chat-v4`). */
  answers: boolean;
  rounds: ChatRound[];
  /** The questions of the chat (`ask_person`): the page shows them as a form in place of the box. */
  questions: { id: string; intro: string; questions: ScenarioQuestion[] } | null;
  state: "streaming" | "ended" | "error" | "stopped";
  /** How the turn ended, from the server. */
  status: ScenarioChatStatus | null;
  error: string | null;
}

export function newTurn(
  key: string,
  message: string,
  eventHeading: string | null,
  answers = false,
): ChatTurn {
  return {
    kind: "turn",
    key,
    message,
    eventHeading,
    answers,
    rounds: [],
    questions: null,
    state: "streaming",
    status: null,
    error: null,
  };
}

const EMPTY_ROUND: ChatRound = { text: "", note: "", steps: [] };

/** The turn with its last round changed. A text before the first `round` event opens a round. */
function withLastRound(turn: ChatTurn, change: (round: ChatRound) => ChatRound): ChatTurn {
  const rounds = turn.rounds.length > 0 ? turn.rounds : [EMPTY_ROUND];
  const last = rounds.at(-1) ?? EMPTY_ROUND;
  return { ...turn, rounds: [...rounds.slice(0, -1), change(last)] };
}

/** The turn with one step changed, in whichever round it is. */
function withStep(turn: ChatTurn, id: string, change: (step: ChatStep) => ChatStep): ChatTurn {
  return {
    ...turn,
    rounds: turn.rounds.map((round) =>
      round.steps.some((step) => step.id === id)
        ? { ...round, steps: round.steps.map((step) => (step.id === id ? change(step) : step)) }
        : round,
    ),
  };
}

/**
 * The turn after one line of the answer stream. `done` and `error` end the turn. `scenarioNumber` is the
 * number in the chat of the scenario that a `scenario` line made or changed.
 */
export function applyChatEvent(
  turn: ChatTurn,
  event: ScenarioChatEvent,
  scenarioNumber = 1,
): ChatTurn {
  switch (event.type) {
    case "round":
      return { ...turn, rounds: [...turn.rounds, EMPTY_ROUND] };
    case "text":
      return withLastRound(turn, (round) => ({ ...round, text: round.text + event.text }));
    case "note":
      return withLastRound(turn, (round) => ({ ...round, note: round.note + event.text }));
    case "withdraw":
      return withLastRound(turn, (round) => ({ ...round, text: "", note: "" }));
    case "tool":
      if (event.phase === "start") {
        return withLastRound(turn, (round) => ({
          ...round,
          steps: [
            ...round.steps,
            { id: event.id, name: event.name, label: event.label, state: "running" },
          ],
        }));
      }
      return withStep(turn, event.id, (step) => ({
        ...step,
        state: event.ok === false ? "failed" : "ok",
      }));
    case "scenario":
      return withStep(turn, event.id, (step) => ({
        ...step,
        scenario: {
          action: event.action,
          number: scenarioNumber,
          version: event.version,
          title: String((event.answer.result as { title?: unknown }).title ?? ""),
        },
      }));
    case "questions":
      return {
        ...turn,
        questions: { id: event.id, intro: event.intro ?? "", questions: event.questions },
      };
    case "done":
      return { ...turn, state: "ended", status: event.status };
    case "error":
      return { ...turn, state: "error", error: event.message };
  }
}

/** What the person reads when a turn ended without a full answer. Null: a normal answer. */
export function endNote(turn: ChatTurn): string | null {
  if (turn.state === "stopped") return "You stopped this answer.";
  if (turn.state === "error") return turn.error;
  switch (turn.status) {
    case "refused":
      return "The chat declined this request. Write it in other words, or start a new conversation.";
    case "truncated":
      return "The answer was too long and stopped. Ask for a shorter answer.";
    case "rounds":
      return "The answer needed more steps than one turn allows. Ask again to continue.";
    case "budget":
      return "The chat used its token budget for today. It works again after midnight UTC.";
    default:
      return null;
  }
}
