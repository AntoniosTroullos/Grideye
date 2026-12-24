// One event of the list. It shows our own headline and summary, and for each article only the outlet,
// the link and the title as a tooltip: never the text of the publisher. A person must be
// able to decide from the event alone, with no need to read the articles.
// The event is text, not a card with badges, with one left edge for all its parts: the context line, the
// headline and the summary say what happened; one paragraph says why it matters; then a strip of three
// facts in the same columns for every event (confidence, sources, scenarios), each with one main line and
// at most one small line below it. The action level is the section of the list (event-list.tsx), so it
// is not on each event. "Make scenarios" opens a new scenario chat with the event, which
// sends its first message at once: The chat names the assets near the place and asks for the numbers, and
// each answer gives one scenario. The scenarios made from the event open below the strip.
import {
  EVENT_KIND_LABELS,
  type EventListItem,
  type EventSource,
  type EventStatusReason,
  RISK_CATEGORIES,
} from "@grideye/shared";
import { ChevronDown } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import {
  CONFIDENCE_DEFINITION,
  confidencePercent,
  confidenceReason,
} from "@/components/confidence";
import { DataOriginBadge } from "@/components/data-origin-badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { formatPlace, formatUtc, formatUtcClock, formatUtcDay, plural } from "@/lib/format";
import { cn } from "@/lib/utils";
import { EventTime } from "./event-time";

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

const outletOf = (source: EventSource) => source.outlet ?? hostOf(source.url);

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const TEXT_LINK =
  "rounded-sm underline decoration-primary-border underline-offset-[3px] outline-none transition-colors duration-150 hover:text-primary hover:decoration-primary focus-visible:ring-3 focus-visible:ring-ring-soft";

/** Why the rules keep an event out of the list "To act on". */
const DISMISSED_REASON: Partial<Record<EventStatusReason, string>> = {
  not_energy: "It is not about the electricity system.",
  background: "It is background, with no new fact to act on.",
  low_significance: "It needs no action from a grid operator.",
  
};

/**
 * One fact of the strip: a small label, the main line, and at most one small line of detail. The
 * facts have the same columns in every event, so the eye can go down the list.
 */
function Fact({
  label,
  detail,
  className,
  children,
}: {
  label: string;
  detail?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="text-xs leading-5 text-muted-foreground">{label}</dt>
      <dd className="text-sm leading-6 text-pretty text-foreground">{children}</dd>
      {detail ? <dd className="text-xs leading-5 text-muted-foreground">{detail}</dd> : null}
    </div>
  );
}

/**
 * The independent publishers, each a link to its first article. A syndicated copy is not a source of
 * its own, so it has no link: it is in the count of the other articles.
 */
function sourceLinks(event: EventListItem): { links: EventSource[]; others: number } {
  const seen = new Set<string>();
  let links = event.sources.filter((source) => {
    const outlet = outletOf(source);
    if (source.isSyndicatedCopy || seen.has(outlet)) return false;
    seen.add(outlet);
    return true;
  });
  if (links.length === 0) links = event.sources.slice(0, 1);
  return { links, others: event.articleCount - links.length };
}

/**
 * The newest scenarios made from the event. Each one opens on the live map, which plays the stored
 * run. A scenario is model output of the engine, not a forecast.
 */
function ScenarioRuns({ event }: { event: EventListItem }) {
  const more = event.scenarioCount - event.scenarios.length;
  return (
    <div className="pt-3">
      <div className="rounded-lg bg-secondary px-3.5 py-3">
        <p className="text-xs leading-5 text-muted-foreground">
          Model output of the engine, not a forecast. Each run opens on the live map.
        </p>
        <ul className="mt-1.5 space-y-1">
          {event.scenarios.map((scenario) => (
            <li
              key={scenario.runId}
              className="flex items-baseline justify-between gap-4 text-sm leading-6"
            >
              <Link
                href={`/monitoring/live-grid-map?scenario=${scenario.runId}`}
                title={scenario.title}
                className={cn(TEXT_LINK, "min-w-0 truncate text-foreground")}
              >
                {scenario.title}
              </Link>
              <time
                dateTime={scenario.finishedAt}
                title={formatUtc(scenario.finishedAt)}
                className="shrink-0 text-xs text-muted-foreground tabular-nums"
              >
                {formatUtcDay(scenario.finishedAt)}, {formatUtcClock(scenario.finishedAt)} UTC
              </time>
            </li>
          ))}
        </ul>
        {more > 0 ? (
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            And {plural(more, "older run", "older runs")}.
          </p>
        ) : null}
      </div>
    </div>
  );
}

export function EventItem({ event }: { event: EventListItem }) {
  const representative =
    event.sources.find((source) => source.isRepresentative) ?? event.sources[0];
  // Our own headline, when there is one. Without it the title of the article, with its link.
  const heading = event.headline ?? event.title;
  const place = formatPlace(event.placeName, event.country);
  const acts = event.status === "active" && (event.relevance ?? 0) >= 2;
  // The view "All signals" also shows the topics that are not events to act on. Each one says why.
  const notListed =
    event.status === "active"
      ? null
      : event.status === "candidate"
        ? "This topic has no priority yet."
        : ((event.statusReason ? DISMISSED_REASON[event.statusReason] : null) ??
          "The noise filter removed it.");
  // The kind of news, the risk categories and the place, as one line of plain text.
  const context: { key: string; text: string; title?: string }[] = [
    ...(event.kind
      ? [{ key: "kind", text: EVENT_KIND_LABELS[event.kind], title: "The kind of news." }]
      : []),
    ...event.categories.map((category) => ({
      key: category,
      text: RISK_CATEGORIES[category].label,
      title: RISK_CATEGORIES[category].definition,
    })),
    ...(place ? [{ key: "place", text: place }] : []),
  ];
  // What the event means: a paragraph with a lead-in label, on the same left edge as the summary.
  const notes = [
    ...(notListed ? [{ label: "Not listed", text: notListed }] : []),
    ...(event.relevanceReason
      ? [{ label: acts ? "Why it matters" : "Assessment", text: event.relevanceReason }]
      : []),
  ];
  const { links, others } = sourceLinks(event);
  const hasRuns = event.scenarios.length > 0;

  return (
    <article className="px-5 py-5 sm:px-6">
      {/* When the two parts do not fit on one line (a phone), the time goes below. */}
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-[0.8125rem] leading-5 text-muted-foreground">
        <p className="min-w-0">
          {/* Events are live data, and the page says so one time. Only another origin gets a label. */}
          {event.dataOrigin !== "live" ? (
            <DataOriginBadge origin={event.dataOrigin} className="mr-2 align-[-1px]" />
          ) : null}
          {context.map((part, index) => (
            <span key={part.key}>
              {index > 0 ? <span aria-hidden="true"> · </span> : null}
              <span title={part.title}>{part.text}</span>
            </span>
          ))}
        </p>
        <EventTime firstSeenAt={event.firstSeenAt} lastSeenAt={event.lastSeenAt} />
      </div>

      <h3 className="mt-1.5 text-[1.125rem] leading-[1.3] font-semibold tracking-[-0.014em] text-balance">
        {representative && !event.headline ? (
          <a
            href={representative.url}
            target="_blank"
            rel="noopener noreferrer"
            className="underline-offset-4 transition-colors duration-150 hover:text-primary hover:underline"
          >
            {heading}
          </a>
        ) : (
          heading
        )}
      </h3>

      {event.summary ? (
        <p className="mt-2 max-w-[68ch] text-[0.9375rem] leading-[1.6] text-pretty text-foreground-soft">
          {event.summary}
        </p>
      ) : null}

      {notes.length > 0 ? (
        <div className="mt-3 max-w-[68ch] space-y-1 text-sm leading-6 text-pretty">
          {notes.map((note) => (
            <p key={note.label}>
              <span className="font-medium text-foreground">{note.label}:</span>{" "}
              <span className="text-foreground-soft">{note.text}</span>
            </p>
          ))}
        </div>
      ) : null}

      <Collapsible>
        {/* Three columns from the `sm` width; on a phone, confidence and scenarios, then the sources. */}
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t pt-3.5 sm:grid-cols-3">
          <Fact
            label="Confidence"
            detail={
              event.confidence === null ? null : event.evidenceStatus === "disputed" ? (
                <>
                  <span className="font-medium text-critical">Sources disagree</span>,{" "}
                  {confidenceReason(event.evidenceStatus, event.sourceCount)}
                </>
              ) : (
                capital(confidenceReason(event.evidenceStatus, event.sourceCount))
              )
            }
          >
            {event.confidence === null ? (
              <span className="text-muted-foreground">Not calculated yet</span>
            ) : (
              <span title={CONFIDENCE_DEFINITION} className="font-semibold tabular-nums">
                {confidencePercent(event.confidence)}%
              </span>
            )}
          </Fact>

          <Fact
            label={event.articleCount === 1 ? "Source" : "Sources"}
            className="max-sm:order-last max-sm:col-span-2"
            detail={others > 0 ? `And ${plural(others, "more article", "more articles")}` : null}
          >
            {links.length === 0 ? <span className="text-muted-foreground">None</span> : null}
            {links.map((source, index) => (
              <span key={source.articleId}>
                {index > 0 ? ", " : null}
                <a
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={source.title}
                  className={TEXT_LINK}
                >
                  {outletOf(source)}
                </a>
              </span>
            ))}
          </Fact>

          <Fact
            label="Scenarios"
            detail={
              hasRuns ? (
                <CollapsibleTrigger className="group/runs inline-flex items-center gap-1 rounded-sm outline-none transition-colors duration-150 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring-soft">
                  {plural(event.scenarioCount, "run", "runs")}
                  <ChevronDown
                    aria-hidden="true"
                    className="size-3.5 transition-transform duration-200 ease-out-strong group-data-panel-open/runs:rotate-180 motion-reduce:transition-none"
                  />
                </CollapsibleTrigger>
              ) : (
                "None yet"
              )
            }
          >
            {/* A new chat for each click (`new/` gives a new id): no prefetch. */}
            <Link
              href={`/operations/scenarios/new?event=${event.id}`}
              prefetch={false}
              className={cn(TEXT_LINK, "font-medium text-primary")}
            >
              Make scenarios
            </Link>
          </Fact>
        </dl>

        {hasRuns ? (
          <CollapsibleContent>
            <ScenarioRuns event={event} />
          </CollapsibleContent>
        ) : null}
      </Collapsible>
    </article>
  );
}
