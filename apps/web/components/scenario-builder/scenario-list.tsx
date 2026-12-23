"use client";

// The scenarios of one chat: one event or what-if can give
// many scenarios, each with other numbers (`scenario-chat-v3`). The list is above the current scenario
// in the column at the right, from the second scenario on. A click makes a scenario the current one:
// the panel shows it, and the chat changes it on the next "change" in the chat. Text only, as the rest of
// the page: a number, the title and the version.
import { cn } from "@/lib/utils";
import type { GeneratedScenario } from "./scenario-panel";

export function ScenarioList({
  items,
  current,
  onSelect,
  disabled,
}: {
  items: GeneratedScenario[];
  current: number;
  onSelect: (index: number) => void;
  /** True while the chat answers: the answer changes the scenario that was current when it started. */
  disabled: boolean;
}) {
  return (
    <nav aria-label="Scenarios of this chat">
      <p className="text-xs leading-5 font-medium text-muted-foreground">Scenarios of this chat</p>
      <ol className="mt-1 -mx-2 space-y-px">
        {items.map((item, index) => (
          <li key={item.answer.runId}>
            <button
              type="button"
              aria-current={index === current ? "true" : undefined}
              disabled={disabled}
              onClick={() => onSelect(index)}
              className={cn(
                "flex w-full cursor-pointer items-baseline gap-2.5 rounded-md px-2 py-1 text-left text-[0.8125rem] leading-5 text-foreground-soft outline-none transition-colors duration-150 hover:bg-secondary hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring-soft disabled:cursor-not-allowed",
                index === current && "bg-secondary font-medium text-foreground",
              )}
            >
              <span className="w-4 shrink-0 text-right text-muted-foreground tabular-nums">
                {index + 1}
              </span>
              <span className="min-w-0 flex-1 truncate">{item.answer.result.title}</span>
              {item.version > 1 ? (
                <span className="shrink-0 text-muted-foreground">version {item.version}</span>
              ) : null}
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
