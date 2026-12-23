"use client";

// The Scenario Builder page, designed again from zero on 2026-12-10 (user request; the
// chat of journey-jolt and the project page of the chat are the references). It starts with the title
// "Create your own scenarios" and one text box in the centre of the page. The first message moves the box
// to the bottom left, the page becomes a chat, and a column slides in at the right: the generated
// scenario, with "Run in map" and one row for each part of its details; each row opens its own dialog
// (`scenario-panel.tsx`).
//
// The chat (`scenario-chat-v4`) drafts with the engine rules, names the assets near the place and asks the
// person for the numbers: the questions come as a form with one step for each question, in the place of
// the box (`question-form.tsx`, user request of 2026-12-10). The answers give a scenario, and the engine
// calculates it at once. The close button of the form gives the box back for an answer in words. One chat
// keeps many scenarios: "another scenario" adds one, and a change in the chat updates
// the current one. From the second scenario on, a list above the panel chooses the current one. Every
// number is model output of the engine.
//
// Each chat has its own page, `/operations/scenarios/<chatId>` (user request of 2026-12-10). The
// start page has a new id for each visit; the first message puts the address of the chat in the
// address bar (`history.replaceState`: the chat stays on the screen). The server stores each turn in
// the API at its end, and the chat page opens a stored chat as it was (`chat-replay.ts`). "Make
// scenarios" on an event opens a new chat page that sends its first message at once (`autoStart`).
//
// TanStack Query owns the data: a message is a mutation, and its answer streams into the log. No data
// fetch in `useEffect`: the effects here only scroll the page, move the box and send the
// first message of a chat from an event (a mutation, one time).
import type {
  ScenarioAnswer,
  ScenarioChatListItem,
  ScenarioChatMessage,
  ScenarioQuestion,
  ScenarioReply,
} from "@grideye/shared";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronUp } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { eventQueries } from "@/lib/queries/events";
import { queryKeys } from "@/lib/queries/keys";
import { sendScenarioChat } from "@/lib/queries/scenario-chat";
import { ScenarioApiError, type ScenarioRunAnswer } from "@/lib/queries/scenarios";
import { cn } from "@/lib/utils";
import {
  NO_SCENARIOS,
  type RestoredChat,
  type ScenarioSet,
  scenarioOf,
  withScenario,
} from "./chat-replay";
import { applyChatEvent, type ChatTurn, newTurn } from "./chat-state";
import { ChatTurnView } from "./chat-turn";
import { Composer } from "./composer";
import { DeleteChatButton } from "./delete-chat-button";
import { STUDIO_CHAT_COLUMN, STUDIO_ROOT, STUDIO_ROW } from "./layout";
import { type DraftAnswers, QuestionForm } from "./question-form";
import { RecentChats } from "./recent-chats";
import { ScenarioList } from "./scenario-list";
import { type GeneratedScenario, ScenarioPanel } from "./scenario-panel";

const TEXT_LINK =
  "cursor-pointer rounded-sm underline decoration-border-strong underline-offset-[3px] outline-none transition-colors duration-150 hover:text-foreground hover:decoration-foreground focus-visible:ring-3 focus-visible:ring-ring-soft";

/** The move of the box from the centre to the bottom left: on-screen movement, so a strong ease-in-out. */
const MOVE_MS = 400;
const MOVE_EASING_FALLBACK = "cubic-bezier(0.77, 0, 0.175, 1)";

/** The page counts as "at the bottom" within this distance, so that a streaming answer stays in view. */
const PINNED_PX = 48;

const SCENARIO_TOOLS = new Set(["create_scenario", "update_scenario"]);

/** The first message in the box when the page opens from the button of an event. */
const EVENT_START_TEXT = "Make scenarios from this event.";

/**
 * The address of a chat in the address bar, in place of the start page or of `?event=`. The page does not
 * change: Next.js reads the new address (`usePathname`), and a reload opens the stored chat.
 */
function showChatAddress(chatId: string) {
  const path = `/operations/scenarios/${chatId}`;
  if (window.location.pathname + window.location.search !== path) {
    window.history.replaceState(null, "", path);
  }
}

const messageOf = (error: unknown) =>
  error instanceof ScenarioApiError ? error.message : "The scenario builder gave no answer.";

const cut = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;

/** The create or update call that runs in the engine now, if any: the newest one of the turn. */
function calculatingIn(turn: ChatTurn | undefined): "create" | "update" | null {
  if (turn?.state !== "streaming") return null;
  const step = turn.rounds
    .flatMap((round) => round.steps)
    .findLast((item) => item.state === "running" && SCENARIO_TOOLS.has(item.name));
  if (!step) return null;
  return step.name === "create_scenario" ? "create" : "update";
}

interface SendInput {
  key: string;
  message: string;
  eventId: string | undefined;
  history: ScenarioChatMessage[];
  current: GeneratedScenario | null;
  /** The reply to the open questions of the chat. */
  reply: ScenarioReply | undefined;
  /** The message as the log shows it: the server stores the turn with it. */
  display: { message: string; eventHeading: string | null; answers: boolean };
}

/**
 * The questions of the chat that wait for the person (`ask_person`). The conversation ends with the call,
 * so the next message must answer it: with the form, or with a message after the form is closed.
 */
interface OpenQuestions {
  id: string;
  questions: ScenarioQuestion[];
  /** The person closed the form, to answer in words. */
  closed: boolean;
  /** The answers of a try that did not reach the chat (an error, or Stop). */
  draft: DraftAnswers | undefined;
}

export function ScenarioStudio({
  enabled,
  chatId,
  initial = null,
  autoStart = null,
  initialEventId = null,
  initialText = null,
  recent = [],
}: {
  /** False: the server says that the chat is not available. */
  enabled: boolean;
  /** The id of this chat: its page is `/operations/scenarios/<chatId>`. */
  chatId: string;
  /** A stored chat, built again from its turns. Null: a new chat. */
  initial?: RestoredChat | null;
  /** A new chat from an event: its first message goes to the chat at once. */
  autoStart?: { eventId: string; heading: string } | null;
  /** The event of the start page (`?event=<id>`): the box has a first message, not sent. */
  initialEventId?: string | null;
  /** A first message from another page (a forecast of the map, `?prompt=`): in the box, not sent. */
  initialText?: string | null;
  /** The earlier chats, for the history below the box of the start page. */
  recent?: ScenarioChatListItem[];
}) {
  const queryClient = useQueryClient();
  const [log, setLog] = useState<ChatTurn[]>(
    () =>
      initial?.log ?? (autoStart ? [newTurn("turn-1", EVENT_START_TEXT, autoStart.heading)] : []),
  );
  const [history, setHistory] = useState<ScenarioChatMessage[]>(() => initial?.history ?? []);
  /** The scenarios of this chat, each in its newest version. */
  const [scenarios, setScenarios] = useState<ScenarioSet>(initial?.scenarios ?? NO_SCENARIOS);
  // The same set for the stream callback: it numbers each new scenario before React renders again.
  const scenariosRef = useRef<ScenarioSet>(initial?.scenarios ?? NO_SCENARIOS);
  const scenario = scenarios.items[scenarios.current] ?? null;
  const [text, setText] = useState(initialEventId ? EVENT_START_TEXT : (initialText ?? ""));
  const [eventId, setEventId] = useState(initialEventId ?? "");
  // The questions of the last answer of a stored chat still wait for the person.
  const [open, setOpen] = useState<OpenQuestions | null>(() =>
    initial?.questions ? { ...initial.questions, closed: false, draft: undefined } : null,
  );
  const keyRef = useRef(initial?.log.length ?? (autoStart ? 1 : 0));
  const abortRef = useRef<AbortController | null>(null);
  const started = log.length > 0;

  const updateTurn = useCallback((key: string, change: (turn: ChatTurn) => ChatTurn) => {
    setLog((items) => items.map((item) => (item.key === key ? change(item) : item)));
  }, []);

  /**
   * A run is stored in the API: the map, the list `GET /api/scenarios/runs` and the line "Scenarios" of
   * its event read it.
   */
  const rememberRun = useCallback(
    (run: ScenarioRunAnswer) => {
      queryClient.setQueryData(queryKeys.scenarios.run(run.runId), run);
      void queryClient.invalidateQueries({ queryKey: queryKeys.scenarios.runs() });
      if (run.inputs?.event) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.events.lists() });
      }
    },
    [queryClient],
  );

  const send = useMutation({
    mutationFn: async (input: SendInput) => {
      const controller = new AbortController();
      abortRef.current = controller;
      let asked: { id: string; questions: ScenarioQuestion[] } | null = null;
      await sendScenarioChat(
        {
          message: input.message,
          eventId: input.eventId,
          history: input.history,
          currentRunId: input.current?.answer.runId,
          currentVersion: input.current?.version,
          reply: input.reply,
          chat: { chatId, ...input.display },
        },
        (event) => {
          if (event.type === "questions") asked = { id: event.id, questions: event.questions };
          let number = scenariosRef.current.current + 1;
          if (event.type === "scenario") {
            const generated = scenarioOf(event);
            rememberRun(generated.answer);
            const next = withScenario(scenariosRef.current, generated, event.action);
            scenariosRef.current = next;
            setScenarios(next);
            number = next.current + 1;
          }
          if (event.type === "done") {
            setHistory((items) => [...items, ...event.messages]);
            // The turn answered the open questions. New ones open the form again.
            setOpen(
              event.status === "asked" && asked
                ? { ...asked, closed: false, draft: undefined }
                : null,
            );
          }
          updateTurn(input.key, (turn) => applyChatEvent(turn, event, number));
        },
        controller.signal,
      );
    },
    onError: (error, input) => {
      const stopped = error instanceof DOMException && error.name === "AbortError";
      updateTurn(input.key, (turn) =>
        stopped
          ? { ...turn, state: "stopped" }
          : { ...turn, state: "error", error: messageOf(error) },
      );
    },
    onSettled: (_data, _error, input) => {
      abortRef.current = null;
      // A stream that ended with no `done` and no `error` line is not a full answer.
      updateTurn(input.key, (turn) =>
        turn.state === "streaming"
          ? { ...turn, state: "error", error: "The answer stopped. Try again." }
          : turn,
      );
    },
  });

  const busy = send.isPending;
  const calculating = calculatingIn(log.at(-1));

  // The events to act on, for "start from an event" (`?event=<id>`). The same query key as /events.
  const events = useInfiniteQuery(eventQueries.list());
  const eventHeading = (id: string) =>
    (events.data?.pages.flatMap((page) => page.items) ?? [])
      .map((item) => ({ id: item.id, heading: item.headline ?? item.title }))
      .find((item) => item.id === id)?.heading ?? "the selected event";

  // ─── The move of the box ──────────────────────────────────────────────────────────────────────
  // The box is one element in both states, with the same width. Before the first message, `submit`
  // notes where the box is; after the render, the box starts there and moves to its new place at the
  // bottom left (FLIP, Web Animations API, transform only).
  const boxRef = useRef<HTMLDivElement>(null);
  const boxFromRef = useRef<{ left: number; top: number } | null>(null);

  useLayoutEffect(() => {
    const node = boxRef.current;
    const from = boxFromRef.current;
    boxFromRef.current = null;
    if (!started || !node || from === null) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const to = node.getBoundingClientRect();
    const dx = from.left - to.left;
    const dy = from.top - to.top;
    if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;
    const easing =
      getComputedStyle(document.documentElement).getPropertyValue("--ease-in-out-strong").trim() ||
      MOVE_EASING_FALLBACK;
    node.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0, 0)" }], {
      duration: MOVE_MS,
      easing,
    });
  }, [started]);

  // ─── Scrolling ────────────────────────────────────────────────────────────────────────────────
  // The page scrolls, the box stays at the bottom (sticky) and the column at the right stays at the
  // top (sticky). Keep the newest line in view while the answer streams, unless the person scrolled up.
  const pinnedRef = useRef(true);
  useEffect(() => {
    const onScroll = () => {
      const page = document.documentElement;
      pinnedRef.current = page.scrollHeight - window.scrollY - window.innerHeight < PINNED_PX;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    if (log.length > 0 && pinnedRef.current) {
      window.scrollTo({ top: document.documentElement.scrollHeight });
    }
  }, [log]);

  /** The reply that the next message carries: answers of the form, or none (a message in words). */
  function replyTo(answers: ScenarioAnswer[]): ScenarioReply | undefined {
    return open ? { toolUseId: open.id, answers } : undefined;
  }

  /** Sends the answers of the form. The chat shows them as the message of the person. */
  function answer(answers: ScenarioAnswer[], summary: string, draft: DraftAnswers) {
    if (busy || !enabled || !open) return;
    pinnedRef.current = true;
    keyRef.current += 1;
    const key = `turn-${keyRef.current}`;
    setOpen({ ...open, draft });
    setLog((items) => [...items, newTurn(key, summary, null, true)]);
    send.mutate({
      key,
      message: "",
      eventId: undefined,
      history,
      current: scenario,
      reply: replyTo(answers),
      display: { message: summary, eventHeading: null, answers: true },
    });
  }

  function submit() {
    const clean = text.trim();
    if (!clean || busy || !enabled) return;
    if (!started && boxRef.current) {
      const { left, top } = boxRef.current.getBoundingClientRect();
      boxFromRef.current = { left, top };
    }
    pinnedRef.current = true;
    keyRef.current += 1;
    const key = `turn-${keyRef.current}`;
    const startEvent = eventId || undefined;
    const heading = startEvent ? eventHeading(startEvent) : null;
    setLog((items) => [...items, newTurn(key, clean, heading)]);
    setText("");
    setEventId("");
    showChatAddress(chatId);
    send.mutate({
      key,
      message: clean,
      eventId: startEvent,
      history,
      current: scenario,
      reply: replyTo([]),
      display: { message: clean, eventHeading: heading, answers: false },
    });
  }

  // A new chat from an event ("Make scenarios"): the first message is in the log from the first render,
  // and goes to the chat here, one time. The ref keeps it at one time when React runs the effect again
  // (Strict Mode, or the page comes back from the hidden state of a navigation).
  const autoStartedRef = useRef(false);
  const { mutate: sendMessage } = send;
  useEffect(() => {
    if (!autoStart || autoStartedRef.current) return;
    autoStartedRef.current = true;
    showChatAddress(chatId);
    sendMessage({
      key: "turn-1",
      message: EVENT_START_TEXT,
      eventId: autoStart.eventId,
      history: [],
      current: null,
      reply: undefined,
      display: { message: EVENT_START_TEXT, eventHeading: autoStart.heading, answers: false },
    });
  }, [autoStart, chatId, sendMessage]);

  function selectScenario(index: number) {
    if (busy) return;
    const next = { ...scenariosRef.current, current: index };
    scenariosRef.current = next;
    setScenarios(next);
  }

  const many = scenarios.items.length > 1;
  const panel = (
    <div className="space-y-4">
      {many ? (
        <ScenarioList
          items={scenarios.items}
          current={scenarios.current}
          onSelect={selectScenario}
          disabled={busy}
        />
      ) : null}
      <ScenarioPanel
        scenario={scenario}
        number={many ? scenarios.current + 1 : null}
        calculating={calculating}
        working={busy}
      />
    </div>
  );
  // The last thing of the scenario column (and of the sheet): the delete of this chat with its
  // scenarios, in the full width of the column (user request, 2026-12-10).
  const deleteChat = (
    <DeleteChatButton chatId={chatId} scenarios={scenarios.items.length} disabled={busy} />
  );

  return (
    <div className={STUDIO_ROOT}>
      <div className={STUDIO_ROW}>
        <div className={STUDIO_CHAT_COLUMN}>
          {started ? (
            <div
              role="log"
              aria-label="Scenario chat"
              aria-busy={busy}
              className="flex-1 space-y-10 pt-8 pb-6"
            >
              <h1 className="sr-only">Scenario Builder</h1>
              {log.map((turn) => (
                <div
                  key={turn.key}
                  className="transition-[opacity,translate] duration-200 ease-out-strong starting:translate-y-1.5 starting:opacity-0 motion-reduce:starting:translate-y-0"
                >
                  <ChatTurnView turn={turn} />
                </div>
              ))}
            </div>
          ) : (
            <div aria-hidden="true" className="flex-1" />
          )}

          <div
            key="box"
            className={cn("z-10 bg-background", started && "sticky bottom-0 pt-2 pb-3 sm:pb-4")}
          >
            {/* Below 56rem the column at the right does not fit: the scenario opens in a sheet. */}
            {started ? (
              <Sheet>
                <SheetTrigger className="mb-2 flex w-full cursor-pointer items-center gap-2 rounded-lg border bg-card px-3 py-2 text-left outline-none transition-colors duration-150 hover:bg-secondary focus-visible:ring-3 active:bg-secondary focus-visible:ring-ring-soft @4xl:hidden">
                  <span className="min-w-0 flex-1 truncate text-[0.8125rem] leading-5">
                    <span className="text-muted-foreground">
                      {many
                        ? `Scenario ${scenarios.current + 1} of ${scenarios.items.length}: `
                        : "Scenario: "}
                    </span>
                    {scenario
                      ? scenario.answer.result.title
                      : busy
                        ? "Drafting…"
                        : "none yet"}
                  </span>
                  <span className="shrink-0 text-[0.8125rem] leading-5 text-muted-foreground">
                    Details
                  </span>
                  <ChevronUp aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
                </SheetTrigger>
                <SheetContent
                  side="bottom"
                  className="max-h-[85dvh] overflow-y-auto overscroll-contain bg-background px-4 pt-12 pb-6"
                >
                  <SheetTitle className="sr-only">Generated scenario</SheetTitle>
                  {panel}
                  <div className="mt-6">{deleteChat}</div>
                </SheetContent>
              </Sheet>
            ) : null}
            <div ref={boxRef} className="relative">
              {/* The title fades out when the box moves. It stays in the box, so it does not jump. */}
              <h1
                aria-hidden={started}
                className={cn(
                  "pointer-events-none absolute inset-x-0 bottom-full mb-6 text-center text-[1.75rem] leading-tight font-semibold tracking-[-0.022em] text-balance transition-[opacity,translate,visibility] duration-150 ease-out-strong",
                  started && "invisible -translate-y-2 opacity-0 motion-reduce:translate-y-0",
                )}
              >
                Create your own scenarios
              </h1>
              {/* The questions of the chat take the place of the box until the person answers. */}
              {open && !open.closed && !busy ? (
                <QuestionForm
                  key={open.id}
                  questions={open.questions}
                  initial={open.draft}
                  onSubmit={answer}
                  onClose={() => setOpen({ ...open, closed: true })}
                  disabled={!enabled}
                />
              ) : (
                <Composer
                  value={text}
                  onChange={setText}
                  onSend={submit}
                  onStop={() => abortRef.current?.abort()}
                  enabled={enabled}
                  busy={busy}
                  placeholder={
                    !started
                      ? "Describe a scenario you want to simulate..."
                      : open
                        ? "Answer in your own words…"
                        : scenario
                          ? "Change this scenario, ask for another one, or ask about it…"
                          : "Write a reply…"
                  }
                />
              )}
              {started && open?.closed && !busy ? (
                <p className="mt-2 text-center text-xs leading-5 text-muted-foreground">
                  The question still waits for your answer.{" "}
                  <button
                    type="button"
                    className={TEXT_LINK}
                    onClick={() => setOpen({ ...open, closed: false })}
                  >
                    Show it again
                  </button>
                </p>
              ) : started ? (
                <p className="mt-2 text-center text-xs leading-5 text-muted-foreground">
                  Fixed rules draft the inputs. The engine calculates every number, as model output.
                </p>
              ) : null}
              {started ? null : !enabled ? (
                // Below the box, out of the flow: a note does not move the box from the centre.
                <p className="absolute inset-x-0 top-full mt-3 text-center text-[0.8125rem] leading-5 text-pretty text-muted-foreground">
                  The chat is off on this server.
                </p>
              ) : eventId ? (
                <p className="absolute inset-x-0 top-full mt-3 text-center text-[0.8125rem] leading-5 text-pretty text-foreground-soft">
                  The chat starts from the event “{cut(eventHeading(eventId), 110)}”.{" "}
                  <button
                    type="button"
                    className={TEXT_LINK}
                    onClick={() => {
                      setEventId("");
                      if (text === EVENT_START_TEXT) setText("");
                    }}
                  >
                    Start without it
                  </button>
                </p>
              ) : null}
            </div>
          </div>

          {/* Below the box at the start: a little more space than above it, so the box is a little
              above the middle. */}
          {started ? null : (
            <div className="flex-[1.2]">
              {/* The history of earlier chats, below the note under the box if there is one. In the
                  flow of this space, so it does not move the box from its place. */}
              <RecentChats items={recent} className={!enabled || eventId ? "mt-20" : "mt-10"} />
            </div>
          )}
        </div>

        {/* The generated scenario. It slides in from the right when the chat starts, a little after
            the box starts to move, and stays at the top while the chat scrolls. Its details open in
            dialogs, so it fits in the window and does not scroll. Only a window that is too short for
            it scrolls it, so that no row is out of reach: below about 670 px of window height with one
            scenario, 770 px with three (measured 2026-12-10). The column has the height of the window,
            so that "Delete scenario" sits at its bottom, level with the box of the chat; in a short
            window it comes after the details. */}
        {started ? (
          <aside
            aria-label="Generated scenario and its details"
            className="sticky top-12 -mx-1.5 hidden h-[calc(100dvh-3rem)] w-[calc(var(--panel-w)_+_0.75rem)] shrink-0 flex-col self-start overflow-y-auto overscroll-contain px-1.5 pt-8 pb-4 transition-[opacity,translate] delay-100 duration-300 ease-out-strong [scrollbar-width:thin] starting:translate-x-6 starting:opacity-0 motion-reduce:starting:translate-x-0 @4xl:flex"
          >
            {panel}
            <div className="mt-auto shrink-0 pt-6">{deleteChat}</div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}
