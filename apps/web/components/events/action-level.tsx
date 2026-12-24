// The action level of an event: what the grid operator must do with it. The rules of the API give
// the level (0 to 3) with its reason (scoring-v4), and only levels 2 and 3 are in the default list.
// The event list has one section for each group, so the level is said one time and not on each event.
// Colours (globals.css): critical is "Act now", blue is "Prepare". The label always says the group, so
// the colour is never the only signal.

import type { EventStatus } from "@grideye/shared";
import { cn } from "@/lib/utils";

export type ActionGroupKey = "act_now" | "prepare" | "no_action" | "not_rated";

/** The order of the sections on the page. */
export const ACTION_GROUP_ORDER: ActionGroupKey[] = [
  "act_now",
  "prepare",
  "no_action",
  "not_rated",
];

export const ACTION_GROUPS: Record<
  ActionGroupKey,
  {
    label: string;
    hint: string;
    definition: string;
    dotClassName: string;
    /** The lowest level (-1: no level) that an event of this group can have. */
    minLevel: number;
  }
> = {
  act_now: {
    label: "Act now",
    hint: "Highest priority for European grid operators",
    definition:
      "A new event of the highest priority for European grid operators: a direct tie to an operator, its assets, its suppliers or its partners, with a high impact. Level 3 of 3, from the priority P0 or P1 of the rules (scoring-v4). It is not a probability.",
    dotClassName: "bg-critical",
    minLevel: 3,
  },
  prepare: {
    label: "Prepare",
    hint: "Can change a plan, a cost, a schedule or the security measures",
    definition:
      "A new fact that can change a plan, a cost, a schedule or the security measures of a grid operator. Level 2 of 3, from the priority P2 of the rules (scoring-v4). It is not a probability.",
    dotClassName: "bg-primary",
    minLevel: 2,
  },
  no_action: {
    label: "No action",
    hint: "No consequence for a grid operator",
    definition:
      "Topics that the rules put aside: a low priority (P3), or an item that the noise filter removed, such as news that is not about the grid. They are not in the list “To act on”.",
    dotClassName: "bg-border-strong",
    minLevel: 0,
  },
  not_rated: {
    label: "Not rated",
    hint: "These topics have no priority yet",
    definition:
      "Topics that wait for their priority.",
    dotClassName: "border border-input-hover",
    minLevel: -1,
  },
};

/**
 * Only an active event is in "Act now" or "Prepare". An event that the noise filter removed is "No action" * at each level.
 */
export function actionGroupOf(status: EventStatus, relevance: number | null): ActionGroupKey {
  if (relevance === null) return "not_rated";
  if (status !== "active" || relevance < 2) return "no_action";
  return relevance >= 3 ? "act_now" : "prepare";
}

/** The action group of one event, as a dot and its label. For a view that has no sections (the map). */
export function ActionMark({
  status,
  relevance,
  className,
}: {
  status: EventStatus;
  relevance: number | null;
  className?: string;
}) {
  const group = ACTION_GROUPS[actionGroupOf(status, relevance)];
  return (
    <span
      title={group.definition}
      className={cn(
        "inline-flex items-center gap-1.5 text-[0.8125rem] font-semibold whitespace-nowrap",
        className,
      )}
    >
      <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", group.dotClassName)} />
      {group.label}
    </span>
  );
}
