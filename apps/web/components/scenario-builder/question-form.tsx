"use client";

// The questions of the chat as a form with steps (`scenario-chat-v4`, user request of
// 2026-12-10; the question form of an earlier chat app is the reference). When the chat needs the numbers of a
// scenario, it calls `ask_person`, and this form takes the place of the text box: one step for each
// question (which asset, how much of it, how long; no conditions since `scenario-chat-v8`: the weather
// forecast gives them). A question with `showIf` is a step
// only after its option of an earlier question: "How much" of a line only when the line is the asset. Each step has the options of the chat, the default
// selected at the start, and "Something else" for an answer in the person's own words. An option can
// take a number (the MW that a plant loses, the rating of a line in %). Keys: 1 to 9 choose an option,
// the arrow keys move in the list, Enter goes to the next step. The close button gives the text box back,
// so that the person can answer with a message.
import { type ScenarioAnswer, type ScenarioQuestion, visibleQuestions } from "@grideye/shared";
import { Check, X } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useCallback, useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** The entry of the form and of each step: a short fade, up from 4 px. */
const ENTER =
  "transition-[opacity,translate] duration-200 ease-out-strong starting:translate-y-1 starting:opacity-0 motion-reduce:starting:translate-y-0";

const OPTION_ROW =
  "flex cursor-pointer gap-3 rounded-lg border border-transparent px-3 py-2 transition-colors duration-150 hover:bg-secondary has-checked:border-primary-border has-checked:bg-primary-subtle has-focus-visible:ring-3 has-focus-visible:ring-ring-soft";

const KEY_MARK =
  "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border border-border-strong bg-card text-xs leading-none text-muted-foreground tabular-nums";

const FIELD =
  "rounded-md border border-input bg-card px-2 py-1 text-sm leading-5 text-foreground outline-none transition-[border-color,box-shadow] duration-150 placeholder:text-muted-foreground focus:border-ring focus:ring-3 focus:ring-ring-soft aria-invalid:border-destructive";

/** What the person chose in one step. `option` null: "Something else". */
export interface DraftAnswer {
  option: number | null;
  /** The number of an option with an input, as typed. */
  value: string;
  text: string;
}

export type DraftAnswers = Record<string, DraftAnswer>;

function startAnswers(questions: readonly ScenarioQuestion[], initial?: DraftAnswers) {
  return Object.fromEntries(
    questions.map((question) => [
      question.id,
      initial?.[question.id] ?? { option: question.default, value: "", text: "" },
    ]),
  );
}

/** The number of an answer, or null when it is missing or out of the range of its option. */
function numberOf(question: ScenarioQuestion, answer: DraftAnswer): number | null {
  const input = answer.option === null ? undefined : question.options[answer.option]?.input;
  if (!input) return null;
  const value = Number(answer.value.replace(",", "."));
  if (!answer.value.trim() || !Number.isFinite(value)) return null;
  if (input.min !== undefined && value < input.min) return null;
  if (input.max !== undefined && value > input.max) return null;
  return value;
}

function isComplete(question: ScenarioQuestion, answer: DraftAnswer | undefined): boolean {
  if (!answer) return false;
  if (answer.option === null) return answer.text.trim().length > 0;
  const option = question.options[answer.option];
  if (!option) return false;
  return !option.input || numberOf(question, answer) !== null;
}

/** The answer in words, for the message of the person in the chat: "1 week (168 hours)", "50 %". */
function answerText(question: ScenarioQuestion, answer: DraftAnswer): string {
  if (answer.option === null) return answer.text.trim();
  const option = question.options[answer.option];
  if (!option) return "";
  const value = numberOf(question, answer);
  return option.input && value !== null
    ? `${option.label}: ${value} ${option.input.unit}`
    : option.label;
}

function rangeText(input: { unit: string; min?: number; max?: number }): string {
  const { min, max, unit } = input;
  if (min !== undefined && max !== undefined) return `${min} to ${max} ${unit}`;
  if (min !== undefined) return `at least ${min} ${unit}`;
  if (max !== undefined) return `at most ${max} ${unit}`;
  return unit;
}

export function QuestionForm({
  questions,
  initial,
  onSubmit,
  onClose,
  disabled,
}: {
  questions: readonly ScenarioQuestion[];
  /** The answers of an earlier try that did not reach the chat. */
  initial?: DraftAnswers;
  /** The answers for the server, their text for the chat, and the draft to keep. */
  onSubmit: (answers: ScenarioAnswer[], summary: string, draft: DraftAnswers) => void;
  /** Gives the text box back. */
  onClose: () => void;
  disabled: boolean;
}) {
  const formId = useId();
  const [answers, setAnswers] = useState<DraftAnswers>(() => startAnswers(questions, initial));
  // The steps of the form now: the choices decide which questions with `showIf` are steps.
  const steps = visibleQuestions(questions, (id) => answers[id]?.option);
  const [stepId, setStepId] = useState(() => steps[0]?.id ?? "");
  // The steps that the person opened. A default counts as an answer only after the person saw it.
  const [seen, setSeen] = useState<ReadonlySet<string>>(() => new Set([stepId]));
  const setStep = (index: number) => {
    const next = steps[index];
    if (!next) return;
    setStepId(next.id);
    setSeen((items) => new Set(items).add(next.id));
  };
  // Each step is a new fieldset: its chosen option gets the focus, so the keys work at once. Not on a
  // touch screen (as the text box): there the focus would open the keyboard.
  const focusStep = useCallback((node: HTMLFieldSetElement | null) => {
    if (!node || node.contains(document.activeElement)) return;
    if (!window.matchMedia("(pointer: fine)").matches) return;
    node
      .querySelector<HTMLInputElement>("input[type=radio]:checked")
      ?.focus({ preventScroll: true });
  }, []);
  // A step that is no longer a step (its condition changed) gives its place to the first step.
  const step = Math.max(
    0,
    steps.findIndex((item) => item.id === stepId),
  );
  const question = steps[step];
  if (!question) return null;
  const answer = answers[question.id] ?? { option: question.default, value: "", text: "" };
  const last = step === steps.length - 1;
  const complete = isComplete(question, answer);
  const allComplete = steps.every((item) => isComplete(item, answers[item.id]));
  const name = `${formId}-${question.id}`;

  const change = (next: Partial<DraftAnswer>) =>
    setAnswers((items) => ({ ...items, [question.id]: { ...answer, ...next } }));

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (disabled || !complete) return;
    if (!last) {
      setStep(step + 1);
      return;
    }
    if (!allComplete) {
      setStep(steps.findIndex((item) => !isComplete(item, answers[item.id])));
      return;
    }
    // Only the steps of the form: an answer to a question that was not a step does not go to the chat.
    const result = steps.map((item): ScenarioAnswer => {
      const draft = answers[item.id] ?? { option: item.default, value: "", text: "" };
      return {
        questionId: item.id,
        option: draft.option,
        value: numberOf(item, draft),
        text: draft.option === null ? draft.text.trim() : null,
      };
    });
    const summary = steps
      .map((item) => {
        const draft = answers[item.id];
        return `${item.header}: ${draft ? answerText(item, draft) : ""}`;
      })
      .join("\n");
    onSubmit(result, summary, answers);
  }

  // 1 to 9 choose an option, outside a text field. Enter in a field goes to the next step.
  function onKeyDown(event: KeyboardEvent<HTMLFormElement>) {
    const target = event.target as HTMLElement;
    const typing = target instanceof HTMLInputElement && target.type !== "radio";
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
      return;
    }
    if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
    // Enter on an option goes to the next step, as in a text field.
    if (event.key === "Enter") {
      event.preventDefault();
      submit();
      return;
    }
    const digit = Number(event.key);
    if (!question || !Number.isInteger(digit) || digit < 1) return;
    if (digit <= question.options.length) {
      event.preventDefault();
      change({ option: digit - 1 });
      document.getElementById(`${name}-${digit - 1}`)?.focus();
    } else if (digit === question.options.length + 1) {
      event.preventDefault();
      change({ option: null });
      document.getElementById(`${name}-other-text`)?.focus();
    }
  }

  return (
    <form
      onSubmit={submit}
      onKeyDown={onKeyDown}
      aria-label="Questions about the scenario"
      className={cn("rounded-xl border border-input bg-card shadow-xs", ENTER)}
    >
      <div className="flex items-start gap-2 border-b px-3 py-2 sm:px-4">
        {/* The steps. Each one can be opened; a step that the person saw and answered has a check. */}
        <ol className="flex min-w-0 flex-1 flex-wrap gap-x-1 gap-y-1">
          {steps.map((item, index) => {
            const done = index !== step && seen.has(item.id) && isComplete(item, answers[item.id]);
            return (
              <li key={item.id}>
                <button
                  type="button"
                  aria-current={index === step ? "step" : undefined}
                  onClick={() => setStep(index)}
                  disabled={disabled}
                  className={cn(
                    "flex cursor-pointer items-center gap-1.5 rounded-md px-2 py-1 text-[0.8125rem] leading-5 outline-none transition-colors duration-150 hover:bg-secondary focus-visible:ring-3 focus-visible:ring-ring-soft",
                    index === step
                      ? "bg-secondary font-medium text-foreground"
                      : "text-muted-foreground",
                  )}
                >
                  {done ? (
                    <Check aria-hidden="true" className="size-3.5 text-primary" />
                  ) : (
                    <span aria-hidden="true" className="tabular-nums">
                      {index + 1}
                    </span>
                  )}
                  {item.header}
                </button>
              </li>
            );
          })}
        </ol>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Close the questions and write a message"
          title="Close the questions and write a message"
          onClick={onClose}
        >
          <X aria-hidden="true" />
        </Button>
      </div>

      <fieldset
        key={question.id}
        ref={focusStep}
        disabled={disabled}
        className={cn("min-w-0 px-2 pt-3 pb-1 sm:px-3", ENTER)}
      >
        <legend className="float-left mb-2 w-full px-1 text-[0.9375rem] leading-6 font-medium text-pretty sm:px-1.5">
          {question.question}
        </legend>
        <div className="clear-both max-h-[min(22rem,45dvh)] space-y-0.5 overflow-y-auto overscroll-contain">
          {question.options.map((option, index) => {
            const id = `${name}-${index}`;
            const checked = answer.option === index;
            const value = checked ? numberOf(question, answer) : null;
            return (
              <label key={index} htmlFor={id} className={OPTION_ROW}>
                <input
                  id={id}
                  type="radio"
                  name={name}
                  className="sr-only"
                  checked={checked}
                  onChange={() => change({ option: index })}
                />
                <span aria-hidden="true" className={KEY_MARK}>
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm leading-6 text-foreground">
                    {option.label}
                    {index === question.default ? (
                      <span className="text-muted-foreground"> · default</span>
                    ) : null}
                  </span>
                  {option.detail ? (
                    <span className="block text-[0.8125rem] leading-5 text-muted-foreground">
                      {option.detail}
                    </span>
                  ) : null}
                  {checked && option.input ? (
                    <span className="mt-1.5 flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`${option.label}, in ${option.input.unit}`}
                        aria-invalid={answer.value.trim() !== "" && value === null}
                        placeholder={option.input.unit}
                        className={cn(FIELD, "w-28")}
                        value={answer.value}
                        onChange={(event) => change({ value: event.target.value })}
                        // The field is new when the option is chosen: the number comes next.
                        autoFocus
                      />
                      <span className="text-[0.8125rem] leading-5 text-muted-foreground">
                        {rangeText(option.input)}
                      </span>
                    </span>
                  ) : null}
                </span>
              </label>
            );
          })}
          <label htmlFor={`${name}-other`} className={OPTION_ROW}>
            <input
              id={`${name}-other`}
              type="radio"
              name={name}
              className="sr-only"
              checked={answer.option === null}
              onChange={() => change({ option: null })}
            />
            <span aria-hidden="true" className={KEY_MARK}>
              {question.options.length + 1}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm leading-6 text-foreground">Something else</span>
              <input
                id={`${name}-other-text`}
                type="text"
                maxLength={500}
                aria-label={`${question.header}: your own answer`}
                placeholder="Write your own answer"
                className={cn(FIELD, "mt-1 w-full")}
                value={answer.text}
                onFocus={() => {
                  if (answer.option !== null) change({ option: null });
                }}
                onChange={(event) => change({ option: null, text: event.target.value })}
              />
            </span>
          </label>
        </div>
      </fieldset>

      <div className="flex items-center gap-2 px-3 pt-1 pb-3 sm:px-4">
        <p className="min-w-0 flex-1 text-xs leading-5 text-muted-foreground">
          {steps.length > 1 ? `Question ${step + 1} of ${steps.length}. ` : ""}
          <span className="max-sm:hidden">Keys 1 to {question.options.length + 1} choose.</span>
        </p>
        {step > 0 ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            onClick={() => setStep(step - 1)}
          >
            Back
          </Button>
        ) : null}
        <Button type="submit" size="sm" disabled={disabled || !complete}>
          {last ? "Send answers" : "Next"}
        </Button>
      </div>
    </form>
  );
}
