// The scenario chat (`scenario-chat-rules-v1`): the conversation of the page /operations/scenarios. It is
// made of fixed rules, not of a language model. A request gives up to three drafts of the engine rules;
// the person chooses one; the engine checks it, calculates it and stores the run; a later message
// changes the inputs of the current scenario, and the engine calculates it again. Every number is model
// output of the engine: this module writes only the sentences around them.
//
// The answer is a stream of JSON lines (`scenarioChatEventSchema`). The browser keeps the conversation
// (`history`) and sends it back with each message: the drafts of an open question are in it.
import "server-only";
import { randomUUID } from "node:crypto";
import type { Proposal } from "@grideye/engine-client";
import type {
  ScenarioChatBody,
  ScenarioChatEvent,
  ScenarioChatMessage,
  ScenarioChatStatus,
  ScenarioInputRow,
} from "@grideye/shared";
import { z } from "zod";
import { NotSignedInError } from "./api";
import {
  checkScenarioSpec,
  draftScenarios,
  EngineUnavailableError,
  EventNotFoundError,
  followUpScenario,
  getScenarioRun,
  runScenario,
  ScenarioRejectedError,
} from "./scenarios";

/** The name of the call that asks the person, as the page knows it (`chat-replay.ts`). */
const ASK = "ask_person";
/** The question of the drafts, the only one that these rules ask. */
const QUESTION_ID = "draft";
/** The first message of a chat from an event: it holds no request of its own. */
const EVENT_START_TEXT = "Make scenarios from this event.";

const HELP =
  "I found no scenario in that. Name something on the grid and what happens to it, for example " +
  "“Nemo Link is out for three days”, “a storm near Antwerp”, “a cold week with low wind”, " +
  "“a new 300 MW data centre at Van Eyck” or “Ventilus is two years late”.";
const CHANGE_HELP =
  "I can change the inputs of this scenario, for example “make it two weeks”, “at peak demand” or " +
  "“double it”. For a new one, start with “another scenario:” and say what happens. The panel shows " +
  "every result of the engine.";

/** The person asks for a new scenario, not for a change of the current one. */
const NEW_SCENARIO = /\b(another|new|different|separate|second)\b|^\s*what[ -]if\b/i;

const LABEL_MAX = 80;
const DETAIL_MAX = 140;

type Spec = Record<string, unknown>;
type Emit = (event: ScenarioChatEvent) => void;

interface Turn {
  emit: Emit;
  body: ScenarioChatBody;
  /** What the person wrote or chose, for the conversation. */
  said: string;
  token: string | null;
  signal: AbortSignal;
}

const cut = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;

/** The chat needs no key and no setting of the server. */
export function scenarioChatEnabled(): boolean {
  return true;
}

// ─── The parts of an answer ─────────────────────────────────────────────────────────────────────

/** Ends the turn: the message of the person and the answer go to the conversation. */
function finish(turn: Turn, status: ScenarioChatStatus, content: ScenarioChatMessage["content"]) {
  turn.emit({
    type: "done",
    status,
    messages: [
      { role: "user", content: turn.said },
      { role: "assistant", content },
    ],
  });
}

function say(turn: Turn, text: string) {
  turn.emit({ type: "text", text });
  finish(turn, "done", text);
}

/** Runs one step with its line in the log: "Calculating the scenario…", then what it did. */
async function step<T>(
  turn: Turn,
  name: string,
  label: string,
  work: (id: string) => Promise<T>,
): Promise<T> {
  const id = `${name}-${randomUUID()}`;
  turn.emit({ type: "tool", id, name, phase: "start", label });
  let ok = false;
  try {
    const result = await work(id);
    ok = true;
    return result;
  } finally {
    turn.emit({ type: "tool", id, name, phase: "end", label, ok });
  }
}

/** One line on the inputs of a draft: "Duration 168 h, Plants out DOEL 4". */
function inputsText(proposal: Proposal): string {
  return (proposal.params as ScenarioInputRow[])
    .filter((row) => row.value !== null && row.value !== "")
    .map((row) => [row.label, row.value, row.unit].filter((part) => part !== null).join(" "))
    .join(", ");
}

/** Shows the drafts as a question. The drafts go to the conversation, so that the reply finds them. */
function ask(turn: Turn, proposals: Proposal[], intro: string) {
  const id = randomUUID();
  turn.emit({
    type: "questions",
    id,
    intro,
    questions: [
      {
        id: QUESTION_ID,
        header: "Scenario",
        question: "Which scenario must the engine calculate?",
        options: proposals.map((proposal) => {
          const detail = cut(inputsText(proposal), DETAIL_MAX);
          return { label: cut(proposal.title, LABEL_MAX), ...(detail ? { detail } : {}) };
        }),
        default: 0,
      },
    ],
  });
  finish(turn, "asked", [
    { type: "text", text: intro },
    { type: "tool_use", id, name: ASK, input: { specs: proposals.map((item) => item.spec) } },
  ]);
}

const askSchema = z.looseObject({
  type: z.literal("tool_use"),
  id: z.string(),
  name: z.literal(ASK),
  input: z.object({ specs: z.array(z.record(z.string(), z.unknown())).min(1) }),
});

/** The specs of the question with this id, from the conversation. */
function askedSpecs(history: readonly ScenarioChatMessage[], id: string): Spec[] | null {
  for (const message of [...history].reverse()) {
    if (message.role !== "assistant" || typeof message.content === "string") continue;
    for (const block of message.content) {
      const asked = askSchema.safeParse(block);
      if (asked.success && asked.data.id === id) return asked.data.input.specs;
    }
  }
  return null;
}

/** Checks a spec in the engine, calculates it and stores the run: one version of a scenario. */
async function calculate(turn: Turn, spec: Spec, action: "created" | "updated", version: number) {
  const { token, signal } = turn;
  const created = action === "created";
  const answer = await step(
    turn,
    created ? "create_scenario" : "update_scenario",
    created ? "Calculating the scenario" : "Calculating the scenario again",
    async (id) => {
      const proposal = await checkScenarioSpec(spec, { token, signal });
      const run = await runScenario({ spec: proposal.spec as Spec }, { token, signal });
      turn.emit({
        type: "scenario",
        id,
        action,
        version,
        answer: run as unknown as Extract<ScenarioChatEvent, { type: "scenario" }>["answer"],
        inputs: proposal.params as ScenarioInputRow[],
      });
      return run;
    },
  );
  turn.emit({ type: "round", index: 1 });
  say(
    turn,
    `${answer.result.headline}\n\nThe panel has the details, and “Run in map” plays it on the grid. ` +
      "To change it, write for example “make it two weeks” or “at peak demand”.",
  );
}

// ─── The rules of a turn ────────────────────────────────────────────────────────────────────────

/** Drafts for a request or an event, as a question. False: the rules found no scenario. */
async function draft(turn: Turn, text: string, eventId?: string): Promise<boolean> {
  const { token, signal } = turn;
  const { draft: answer } = await step(turn, "draft_scenarios", "Drafting with the engine rules", () =>
    draftScenarios({ text: text || undefined, eventId }, { token, signal }),
  );
  if (answer.proposals.length === 0) return false;
  const near = answer.exposure?.substations[0];
  const intro = [
    answer.proposals.length === 1
      ? "The engine rules made one draft."
      : `The engine rules made ${answer.proposals.length} drafts.`,
    near
      ? `The nearest substation of the grid model is ${near.name} (${near.kv} kV), ${near.distance_km} km from the place. ` +
        "A place near an asset does not mean that the asset is affected: these are what-ifs."
      : "",
    "Choose one, and the engine calculates it.",
  ];
  ask(turn, answer.proposals, intro.filter(Boolean).join(" "));
  return true;
}

/** The reply to the drafts: an option of the form, or words of the person. */
async function replyToDrafts(turn: Turn, specs: Spec[]): Promise<void> {
  const choice = turn.body.reply?.answers.find((item) => item.questionId === QUESTION_ID);
  const chosen = choice?.option == null ? undefined : specs[choice.option];
  if (chosen) return calculate(turn, chosen, "created", 1);

  // Words: a change of the first draft ("two weeks"), or another request.
  const words = choice?.text || turn.body.message;
  const first = specs[0];
  if (first && words.length >= 2 && !NEW_SCENARIO.test(words)) {
    const changed = await change(turn, first, words);
    if (changed) return calculate(turn, changed, "created", 1);
  }
  if (!words || !(await draft(turn, words))) say(turn, HELP);
}

/** A spec with the change that the words ask for. Null: the rules found nothing to change. */
async function change(turn: Turn, spec: Spec, words: string): Promise<Spec | null> {
  const { token, signal } = turn;
  try {
    const { proposal } = await followUpScenario({ spec, message: words }, { token, signal });
    return proposal.spec as Spec;
  } catch (error) {
    if (error instanceof ScenarioRejectedError) return null;
    throw error;
  }
}

async function answerTurn(turn: Turn): Promise<void> {
  const { body, token, signal } = turn;
  turn.emit({ type: "round", index: 0 });

  if (body.reply) {
    const specs = askedSpecs(body.history, body.reply.toolUseId);
    if (specs) return replyToDrafts(turn, specs);
  }

  const words = body.eventId && body.message === EVENT_START_TEXT ? "" : body.message;
  if (body.currentRunId && !body.eventId && !NEW_SCENARIO.test(words)) {
    const current = await getScenarioRun(body.currentRunId, { token, signal });
    const spec = current && words.length >= 2 ? await change(turn, current.result.spec as Spec, words) : null;
    if (spec) return calculate(turn, spec, "updated", (body.currentVersion ?? 1) + 1);
    if (!(await draft(turn, words))) say(turn, CHANGE_HELP);
    return;
  }

  if (await draft(turn, words, body.eventId)) return;
  say(
    turn,
    body.eventId
      ? "The rules found no scenario in this event: its text names no asset of the grid model, and it has no precise place. Write what must happen, for example “Nemo Link is out for three days”."
      : HELP,
  );
}

/** What the person reads when a turn stops with an error. */
function errorText(error: unknown): string {
  if (error instanceof NotSignedInError) return error.message;
  if (error instanceof EventNotFoundError) return "The event does not exist.";
  if (error instanceof EngineUnavailableError) {
    return "The engine is not available now. Try again in a minute.";
  }
  return "The scenario builder is not available now. Try again in a minute.";
}

/**
 * The answer to one message, as a stream of JSON lines. `token` is the session of the person: the stream
 * runs after the request, when its cookies are not readable.
 */
export function scenarioChatStream(
  body: ScenarioChatBody,
  signal: AbortSignal,
  token: string | null,
): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  const stop = new AbortController();
  return new ReadableStream<Uint8Array>({
    async start(controller) {
      const emit: Emit = (event) => {
        if (!stop.signal.aborted) controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`));
      };
      const chosen = body.reply?.answers.map((item) =>
        item.option === null ? item.text : `Option ${item.option + 1}`,
      );
      const turn: Turn = {
        emit,
        body,
        said: body.message || chosen?.join("\n") || "",
        token,
        signal: AbortSignal.any([signal, stop.signal]),
      };
      try {
        await answerTurn(turn);
      } catch (error) {
        if (turn.signal.aborted) {
          // The person stopped the answer: nobody reads the stream.
        } else if (error instanceof ScenarioRejectedError) {
          // The engine says why it does not accept the inputs, in words for the person.
          emit({ type: "round", index: 1 });
          say(turn, `The engine did not calculate this scenario. ${error.message}`);
        } else {
          // One JSON log line. Never the conversation text.
          console.error(
            JSON.stringify({
              level: "error",
              service: "web",
              route: "POST /api/scenario-chat",
              msg: "the turn failed",
              error: error instanceof Error ? error.message : String(error),
            }),
          );
          emit({ type: "error", message: errorText(error) });
        }
      }
      if (!stop.signal.aborted) controller.close();
    },
    cancel() {
      stop.abort();
    },
  });
}
