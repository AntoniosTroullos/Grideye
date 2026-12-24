// The words of the noise filter (apps/api/app/ui/events.py) for the table of the
// fetched items and its filters: the result of an item and the rule that decided it.
import type { ArticleStage, PrefilterRule } from "@grideye/shared";

/** The rule that let an item pass, or the reason of a skip, in words. */
export const PREFILTER_RULE_LABELS: Record<PrefilterRule, string> = {
  high_priority: "High priority for grid operators",
  tracked_company: "Names a tracked company",
  marked_relevant: "Marked as relevant by a person",
  model_relevant: "Like items marked as relevant",
  off_topic: "Not about the grid",
  section_page: "A section page, not an article",
  model_noise: "Like items marked as noise",
  marked_noise: "Marked as noise by a person",
  synthetic_item: "Synthetic demo item",
};

export const isPrefilterRule = (rule: string): rule is PrefilterRule =>
  Object.hasOwn(PREFILTER_RULE_LABELS, rule);

export type PrefilterTone = "passed" | "skipped" | "waiting" | "failed";

/** The result of the noise filter for each enrich stage. The stages after the noise filter are "Passed". */
export const PREFILTER_RESULTS: Record<
  ArticleStage,
  { label: string; tone: PrefilterTone; definition: string }
> = {
  pending: {
    label: "Waiting",
    tone: "waiting",
    definition: "The item waits for the noise filter.",
  },
  skipped: {
    label: "Skipped",
    tone: "skipped",
    definition: "The noise filter stopped the item. It stays in this table.",
  },
  embedded: {
    label: "Passed",
    tone: "passed",
    definition: "The item passed the noise filter.",
  },
  clustered: {
    label: "Passed",
    tone: "passed",
    definition: "The item passed the noise filter and is part of an event.",
  },
  classified: {
    label: "Passed",
    tone: "passed",
    definition: "The item passed the noise filter, and its event has a level.",
  },
  failed: {
    label: "Failed",
    tone: "failed",
    definition: "GRIDEYE could not process this item.",
  },
};
