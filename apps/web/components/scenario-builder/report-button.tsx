"use client";

// The PDF report of one scenario run (scenario-report-v1), in the title card of the scenario column.
// No report yet: "PDF report" makes it (the engine builds the content and the PDF, and fixed rules write two
// short texts that code checks); while it works, the label is "Writing…" with a moving band. Then
// "Open report" opens the stored PDF in a new tab. The report is stored once for the run, so every chat
// that shows the run has it.
//
// Motion (a rare action, so a standard state change): the box keeps one width in all states (the three
// labels share one grid cell), and only the label changes: the new one fades in from a 2 px blur and the
// old one fades out (200 ms, strong ease-out, the curve of reveal-text.tsx). Transitions, not keyframes,
// so a change in the middle turns back from where it is. The disabled state fades too. Reduced motion:
// no blur, only the fade.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { type MouseEvent, useRef } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { queryKeys } from "@/lib/queries/keys";
import { scenarioReportApi, scenarioReportQueries } from "@/lib/queries/scenario-reports";
import { cn } from "@/lib/utils";

type Face = "loading" | "idle" | "busy" | "ready";
type Label = Exclude<Face, "loading">;

const LABELS: Record<Label, string> = {
  idle: "PDF report",
  busy: "Writing…",
  ready: "Open report",
};
const LABEL_KEYS = Object.keys(LABELS) as Label[];

/** The fade of a label and of the error line: opacity and a 2 px blur, no movement. */
const FADE =
  "transition-[opacity,filter] duration-200 ease-out-strong starting:opacity-0 starting:blur-[2px] motion-reduce:starting:blur-none";

/** The button transition of ui/button.tsx, with opacity, so that the disabled state fades. */
const BOX = "transition-[color,background-color,border-color,box-shadow,scale,opacity]";

/**
 * The three labels in one grid cell: the cell has the width of the longest label, so the box does not
 * jump when the label changes. While the stored report loads, no label shows (the box is there), so a
 * run with a report does not show "PDF report" first.
 */
function Labels({ face }: { face: Face }) {
  // The name for a screen reader while no label shows.
  const named = face === "loading" ? "idle" : face;
  return (
    <span className="grid">
      {LABEL_KEYS.map((key) => (
        <span
          key={key}
          aria-hidden={key !== named}
          className={cn(
            "col-start-1 row-start-1",
            FADE,
            key === face ? "opacity-100" : "opacity-0 blur-[2px] motion-reduce:blur-none",
            key === "busy" && "text-shimmer",
          )}
        >
          {LABELS[key]}
        </span>
      ))}
    </span>
  );
}

export function ReportButton({ runId, disabled }: { runId: string; disabled: boolean }) {
  const queryClient = useQueryClient();
  const stored = useQuery(scenarioReportQueries.report(runId));
  const create = useMutation({
    mutationFn: () => scenarioReportApi.create(runId),
    onSuccess: (state) => queryClient.setQueryData(queryKeys.scenarios.report(runId), state),
  });
  const report = create.data?.report ?? stored.data?.report ?? null;
  const busy = create.isPending;
  const face: Face = report ? "ready" : busy ? "busy" : stored.isPending ? "loading" : "idle";
  // The link takes the focus from the button when the button had it, so a keyboard user stays in place.
  const focusLink = useRef(false);

  const start = (event: MouseEvent<HTMLButtonElement>) => {
    focusLink.current = event.currentTarget === document.activeElement;
    create.mutate();
  };

  return (
    <>
      <span role="status" className="sr-only">
        {busy ? "Writing the report" : create.isSuccess ? "The report is ready" : ""}
      </span>
      {report ? (
        // A plain link, not next/link: the target is a file of a route handler, not a page. While the
        // column calculates a new version, the link has no address and is dimmed.
        <a
          ref={(link) => {
            if (link && focusLink.current) {
              focusLink.current = false;
              link.focus();
            }
          }}
          href={disabled ? undefined : report.pdfUrl}
          target="_blank"
          rel="noopener"
          aria-disabled={disabled || undefined}
          className={cn(
            buttonVariants({ variant: "outline", size: "lg" }),
            BOX,
            "aria-disabled:pointer-events-none aria-disabled:opacity-50",
          )}
        >
          <FileText data-icon="inline-start" aria-hidden="true" />
          <Labels face={face} />
        </a>
      ) : (
        <Button
          type="button"
          variant="outline"
          size="lg"
          // Not clickable while it works or loads, but at full strength: the label says the state. While
          // it works, the button keeps the focus (Base UI then sets aria-disabled, not disabled). Only
          // the calculation of the column dims it.
          disabled={disabled || face === "busy" || face === "loading"}
          focusableWhenDisabled={busy}
          aria-busy={busy || undefined}
          className={cn(
            BOX,
            "aria-disabled:pointer-events-none",
            disabled ? "opacity-50" : "disabled:opacity-100",
          )}
          onClick={start}
        >
          <FileText data-icon="inline-start" aria-hidden="true" />
          <Labels face={face} />
        </Button>
      )}
      {create.isError && !busy ? (
        <p
          role="alert"
          className={cn("basis-full text-[0.8125rem] leading-5 text-pretty text-critical", FADE)}
        >
          The report was not made. {create.error.message}
        </p>
      ) : null}
    </>
  );
}
