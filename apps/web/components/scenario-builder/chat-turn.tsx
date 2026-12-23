"use client";

// One turn of the scenario chat: the message of the person at the right, then the answer
// of the chat as text at the left (the chat of journey-jolt is the reference, user request 2026-12-10).
// Each tool call is one short line: what the chat does, then what it did. The details of the scenario are
// not in the chat: the panel at the right of the page shows them (`scenario-panel.tsx`). Text first, as
// on the page /events: no badges, no chips, no stat tiles (user decision, 2026-12-09).
//
// When the chat asks for the numbers (`ask_person`, `scenario-chat-v4`), its intro (the assets near the
// place) shows as its text, and one line names the questions: the
// form with the steps is in the place of the box (`question-form.tsx`). The answers come back as the
// next message of the person, one line for each question.
//
// Motion (user request, 2026-12-10): The chat's text comes in word by word (`reveal-text.tsx`). While
// The chat thinks or a tool runs, a muted line with a moving band says so (`thinking.tsx`). A finished step
// and the end note fade in.
import { Check, CornerDownRight, X } from "lucide-react";
import type { ScenarioQuestion } from "@grideye/shared";
import { cn } from "@/lib/utils";
import { type ChatRound, type ChatStep, type ChatTurn, endNote } from "./chat-state";
import { RevealText } from "./reveal-text";
import { Thinking } from "./thinking";

/** The entry of a line that replaces a loading line: a short fade. */
const FADE_IN = "transition-opacity duration-200 ease-out-strong starting:opacity-0";

/**
 * The names of the steps of the questions, each one time: the "How much" of each asset is one step for
 * the person ("How much (line)" and "How much (plant)" give "How much").
 */
function askedFor(questions: readonly ScenarioQuestion[]): string {
  const names = questions.map((question) => question.header.replace(/\s*\(.*\)$/, ""));
  return [...new Set(names)].join(", ");
}

/** What a finished tool call did, in the past tense. */
function doneText(step: ChatStep): string {
  if (step.scenario) {
    const { action, number, title, version } = step.scenario;
    return action === "created"
      ? `Created scenario ${number}, “${title}”, and calculated it`
      : `Updated scenario ${number} to version ${version} and calculated it again`;
  }
  switch (step.name) {
    case "find_events":
      return "Looked for the event";
    case "find_weather_forecasts":
      return "Looked for the weather forecast";
    case "draft_scenarios":
      return "Drafted with the engine rules";
    case "get_scenario_details":
      return "Read the details of the result";
    default:
      return step.label;
  }
}

function Step({ step }: { step: ChatStep }) {
  // The keys make the finished line a new element, so it fades in where the loading line was.
  if (step.state === "running") return <Thinking key="running" label={step.label} />;
  const failed = step.state === "failed";
  const Icon = failed ? X : Check;
  return (
    <p
      key="done"
      className={cn("flex gap-1.5 text-[0.8125rem] leading-5 text-muted-foreground", FADE_IN)}
    >
      <Icon aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
      <span className="text-pretty">
        {failed ? `${step.label}: this step did not work.` : doneText(step)}
      </span>
    </p>
  );
}

/**
 * One request to the chat. `streaming`: it is the last round of a turn that streams. Its notes are complete
 * when its text starts, and its text is complete when its first tool call starts.
 */
function Round({ round, streaming }: { round: ChatRound; streaming: boolean }) {
  const writing = streaming && round.steps.length === 0;
  if (!round.note.trim() && !round.text.trim() && round.steps.length === 0) return null;
  return (
    <div className="space-y-2.5">
      <RevealText
        text={round.note}
        streaming={writing && !round.text}
        className="space-y-1.5"
        paragraphClassName="text-[0.8125rem] leading-5 text-muted-foreground"
      />
      <RevealText text={round.text} streaming={writing} />
      {round.steps.length > 0 ? (
        <div className="space-y-1">
          {round.steps.map((step) => (
            <Step key={step.id} step={step} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

/**
 * The thinking line at the end of a turn that streams, when nothing else on the page moves: before the
 * first word, and after a finished tool call (the chat reads the result). While the chat writes, the line
 * shows only when the text stops for a moment (the chat then writes a tool call, which the page does not
 * see yet): each new piece of text gives the line a new key, so its wait starts again. A running tool
 * call has its own loading line. Null: no line.
 */
function thinkingLine(turn: ChatTurn): { key: string; wait: boolean } | null {
  // After the questions, the chat waits for the person: nothing more comes in this turn.
  if (turn.state !== "streaming" || turn.questions) return null;
  const last = turn.rounds.at(-1);
  if (last?.steps.some((step) => step.state === "running")) return null;
  // The same key from the start to the first word, and from a finished tool call to the next word: a
  // new round with nothing in it does not make the line blink.
  const steps = turn.rounds.reduce((count, round) => count + round.steps.length, 0);
  if (!last || last.steps.length > 0 || (!last.text.trim() && !last.note.trim())) {
    return { key: `idle-${steps}`, wait: false };
  }
  return { key: `wait-${turn.rounds.length}-${last.note.length + last.text.length}`, wait: true };
}

export function ChatTurnView({ turn }: { turn: ChatTurn }) {
  const note = endNote(turn);
  const streaming = turn.state === "streaming";
  const { rounds } = turn;
  const thinking = thinkingLine(turn);
  return (
    <div className="space-y-5">
      <div className="ml-auto w-fit max-w-[85%] rounded-2xl bg-secondary px-4 py-2.5">
        {turn.answers ? (
          <p className="mb-0.5 text-xs leading-5 text-muted-foreground">Your answers</p>
        ) : null}
        <p className="text-[0.9375rem] leading-7 whitespace-pre-line text-pretty">{turn.message}</p>
        {turn.eventHeading ? (
          <p className="text-xs leading-5 text-muted-foreground">
            From the event: {turn.eventHeading}
          </p>
        ) : null}
      </div>
      {/* The thinking line is out of the flow, just below the answer (in the bottom padding of the
          log): it comes and goes with no jump of the text. */}
      <div className="relative">
        <div className="space-y-4">
          {rounds.map((round, index) => (
            <Round key={index} round={round} streaming={streaming && index === rounds.length - 1} />
          ))}
          {turn.questions?.intro ? (
            // The intro of the questions is the chat's text: the assets near the place.
            <RevealText text={turn.questions.intro} streaming={streaming} />
          ) : null}
          {turn.questions ? (
            <p
              className={cn(
                "flex gap-1.5 text-[0.8125rem] leading-5 text-muted-foreground",
                FADE_IN,
              )}
            >
              <CornerDownRight aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
              <span className="text-pretty">
                Asked you for: {askedFor(turn.questions.questions)}
              </span>
            </p>
          ) : null}
          {note ? (
            <p
              role={turn.state === "error" ? "alert" : undefined}
              className={cn(
                "text-[0.8125rem] leading-5",
                FADE_IN,
                turn.state === "error" ? "text-destructive" : "text-muted-foreground",
              )}
            >
              {note}
            </p>
          ) : null}
        </div>
        {thinking ? (
          <Thinking
            key={thinking.key}
            label="Thinking"
            live={!thinking.wait}
            className={cn(
              "absolute top-full left-0 mt-1 transition-opacity duration-200 ease-out-strong starting:opacity-0",
              thinking.wait && "delay-700",
            )}
          />
        ) : null}
      </div>
    </div>
  );
}
