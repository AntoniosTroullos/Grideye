// A stored chat of the Scenario Builder, built again in the browser: the page
// `/operations/scenarios/<id>` reads the stored turns (the API) and gives them to the
// same pure functions that read the live answer stream. So a stored chat shows the same log, the same
// scenarios with the same numbers, the same history for the chat and the same open questions.
import type {
  ScenarioChatEvent,
  ScenarioChatMessage,
  ScenarioQuestion,
  StoredChatTurn,
} from "@grideye/shared";
import type { ScenarioRunAnswer } from "@/lib/queries/scenarios";
import { applyChatEvent, type ChatTurn, newTurn } from "./chat-state";
import type { GeneratedScenario } from "./scenario-panel";

/** The scenarios of the chat, in the order of their creation, and the index of the current one. */
export interface ScenarioSet {
  items: GeneratedScenario[];
  current: number;
}

export const NO_SCENARIOS: ScenarioSet = { items: [], current: -1 };

/**
 * The scenarios after one `scenario` line. A created scenario goes at the end and is the current one.
 * An update replaces the current scenario: the server changed the scenario that was current when the
 * message was sent, and the list cannot change while the chat answers.
 */
export function withScenario(
  set: ScenarioSet,
  scenario: GeneratedScenario,
  action: "created" | "updated",
): ScenarioSet {
  if (action === "created" || set.current < 0) {
    return { items: [...set.items, scenario], current: set.items.length };
  }
  return {
    items: set.items.map((item, index) => (index === set.current ? scenario : item)),
    current: set.current,
  };
}

/** The generated scenario of a `scenario` line. */
export function scenarioOf(event: Extract<ScenarioChatEvent, { type: "scenario" }>) {
  return {
    answer: event.answer as ScenarioRunAnswer,
    version: event.version,
    inputs: event.inputs,
  } satisfies GeneratedScenario;
}

/** The state of a chat page that opens with a stored chat. */
export interface RestoredChat {
  log: ChatTurn[];
  history: ScenarioChatMessage[];
  scenarios: ScenarioSet;
  /** The questions of the last answer, if they still wait for the person (`ask_person`). */
  questions: { id: string; questions: ScenarioQuestion[] } | null;
}

export function replayChat(turns: readonly StoredChatTurn[]): RestoredChat {
  const log: ChatTurn[] = [];
  const history: ScenarioChatMessage[] = [];
  let scenarios = NO_SCENARIOS;
  let questions: RestoredChat["questions"] = null;

  turns.forEach((stored, index) => {
    let turn = newTurn(`turn-${index + 1}`, stored.message, stored.eventHeading, stored.answers);
    let asked: RestoredChat["questions"] = null;
    for (const event of stored.events) {
      // The same steps as the stream callback of `scenario-studio.tsx`.
      if (event.type === "questions") asked = { id: event.id, questions: event.questions };
      let number = scenarios.current + 1;
      if (event.type === "scenario") {
        scenarios = withScenario(scenarios, scenarioOf(event), event.action);
        number = scenarios.current + 1;
      }
      if (event.type === "done") {
        history.push(...event.messages);
        questions = event.status === "asked" && asked ? asked : null;
      }
      turn = applyChatEvent(turn, event, number);
    }
    // The stream stopped before its end (Stop, or the page closed): the turn shows that.
    if (turn.state === "streaming") turn = { ...turn, state: "stopped" };
    log.push(turn);
  });

  return { log, history, scenarios, questions };
}
