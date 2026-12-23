// The confidence of an event: how well its sources support it, as a percentage.
// Code calculates the value from the sources (scoring-v3 in the API): the best source tier, plus the
// number of independent publishers. A language model does not set it. The reason is in words next to the number.
import type { EvidenceStatus } from "@grideye/shared";
import { plural } from "@/lib/format";

export const CONFIDENCE_DEFINITION =
  "Unit: percent. How well the sources support the event (rule scoring-v3). The best source gives the start value: 75% for an official source, 50% for established media, 30% for other outlets. Each more independent publisher adds 10 points, to a maximum of 20. Copies and social posts add nothing. Sources that disagree take off 25 points, and hedged words (“reportedly”, “could”) take off 15. Code calculates it; a language model does not set it. It is not the probability that the event is true.";

/** 0–1 from the database as a whole percent. */
export function confidencePercent(value: number): number {
  return Math.round(value * 100);
}

/** Why the confidence has its value, in words (the evidence status of scoring-v3). */
export function confidenceReason(evidenceStatus: EvidenceStatus, sourceCount: number): string {
  const publishers = plural(sourceCount, "independent publisher", "independent publishers");
  switch (evidenceStatus) {
    case "confirmed":
      return sourceCount > 1 ? `official source, ${publishers}` : "official source";
    case "corroborated":
    case "disputed":
      return publishers;
    default:
      return sourceCount === 0 ? "no independent publisher" : "one publisher only";
  }
}

/** `60% · 2 independent publishers`. The definition and the unit are in the tooltip. */
export function Confidence({
  value,
  evidenceStatus,
  sourceCount,
}: {
  /** 0–1, or null when it is not calculated yet. */
  value: number | null;
  evidenceStatus: EvidenceStatus;
  /** The number of independent publishers. */
  sourceCount: number;
}) {
  if (value === null) return <span className="text-muted-foreground">Not calculated yet</span>;
  return (
    <span title={CONFIDENCE_DEFINITION}>
      <span className="font-semibold tabular-nums">{confidencePercent(value)}%</span>
      <span className="text-foreground-soft">
        <span aria-hidden="true"> · </span>
        {evidenceStatus === "disputed" ? (
          <>
            <span className="font-medium text-critical">sources disagree</span>,{" "}
          </>
        ) : null}
        {confidenceReason(evidenceStatus, sourceCount)}
      </span>
    </span>
  );
}
