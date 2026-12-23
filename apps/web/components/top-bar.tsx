"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment, type ReactNode, Suspense, useState } from "react";
import { ACTION_GROUPS } from "@/components/events/action-level";
import { Logo } from "@/components/logo";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { UtcClock } from "@/components/utc-clock";
import { useMinute } from "@/hooks/use-minute";
import { formatAge, formatCount, formatDuration, formatUtc } from "@/lib/format";
import { statusQueries } from "@/lib/queries/status";

/** One part of the path as a label: `scenario-builder` becomes "Scenario Builder". */
function segmentLabel(segment: string): string {
  return segment
    .split("-")
    .filter((word) => word !== "")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The label of an id in the path, by the part before it: `/operations/scenarios/<id>` is a chat. */
const ID_LABELS: Record<string, string> = { scenarios: "Chat" };

/** The label of part `index` of the path: an id gets the label of its page, not the id itself. */
function itemLabel(segments: string[], index: number): string {
  const segment = segments[index] ?? "";
  if (UUID.test(segment)) return ID_LABELS[segments[index - 1] ?? ""] ?? "Details";
  return segmentLabel(segment);
}

/** The index of the first item that is not the same in the two paths. */
function firstChange(before: string[], after: string[]): number {
  let index = 0;
  while (index < before.length && index < after.length && before[index] === after[index]) index++;
  return index;
}

// After a page change, the items that changed come in: a fade and a 4 px rise, 200 ms, with the strong
// ease-out of globals.css. Each later item starts 40 ms after the item before it. The items that did not
// change do not move. With reduced motion, only the fade stays. `starting:` is CSS `@starting-style`:
// it applies only to an element that React puts in the page, so a changed item gets a new key.
const CRUMB_ENTER =
  "transition-[opacity,translate] duration-200 ease-out-strong starting:opacity-0 motion-safe:starting:translate-y-1 motion-reduce:transition-opacity";
const CRUMB_STAGGER_MS = 40;

// The bar is one line. In a narrow bar (below 42rem), "Elia Group" and its chevron go first; after
// that, each item cuts its text with an ellipsis.
const ROOT_NARROW = "hidden @2xl/top-bar:block";

/** "Elia Group", then one item for each part of the path: `/operations/scenarios` gives
 *  Elia Group > Operations > Scenarios. The last item is the current page. */
function TopBarBreadcrumb() {
  const pathname = usePathname();
  const segments = pathname.split("/").filter((s) => s !== "");
  // The path of the last render, and the first item that changed with it (`null` before the first
  // page change, so that nothing moves when the app opens). React: "storing information from
  // previous renders", so no effect is necessary.
  const [shown, setShown] = useState<{ segments: string[]; enterFrom: number | null }>({
    segments,
    enterFrom: null,
  });
  if (shown.segments.join("/") !== segments.join("/")) {
    // Index 0 is "Elia Group", so segment n is item n + 1.
    setShown({ segments, enterFrom: firstChange(shown.segments, segments) + 1 });
  }
  const enterFrom = shown.enterFrom;
  const items = ["Elia Group", ...segments.map((_, index) => itemLabel(segments, index))];

  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 md:block">
      <ol className="flex items-center gap-1.5 text-xs whitespace-nowrap">
        {items.map((label, index) => {
          const last = index === items.length - 1;
          const enters = enterFrom !== null && index >= enterFrom;
          return (
            <Fragment key={index}>
              {index > 0 ? (
                <li aria-hidden="true" className={`shrink-0 ${index === 1 ? ROOT_NARROW : ""}`}>
                  <ChevronRight className="size-3.5 text-sidebar-muted-foreground" />
                </li>
              ) : null}
              {/* The key is the path up to this item: a changed item, or an item after it, is a new
                  element and comes in; the chevrons and the items before it stay. */}
              <li
                key={segments.slice(0, index).join("/")}
                aria-current={last && index > 0 ? "page" : undefined}
                style={
                  enters
                    ? { transitionDelay: `${(index - enterFrom) * CRUMB_STAGGER_MS}ms` }
                    : undefined
                }
                className={`min-w-0 truncate ${
                  last && index > 0
                    ? "font-semibold text-foreground"
                    : "font-medium text-sidebar-muted-foreground"
                } ${index === 0 && !last ? ROOT_NARROW : ""} ${enters ? CRUMB_ENTER : ""}`}
              >
                {label}
              </li>
            </Fragment>
          );
        })}
      </ol>
    </nav>
  );
}

/** A state that needs attention: a red dot and the text in ink. The dot alone is not the signal: the text
 *  says the state. Ink, not red text: red text has less than 4.5:1 on the grey of the bar. */
function Signal({ children }: { children: ReactNode }) {
  return (
    <>
      <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-critical" />
      <span>{children}</span>
    </>
  );
}

const STATUS_TEXT = "inline-flex shrink-0 items-center gap-1.5 text-xs whitespace-nowrap";

/** The events to act on now, as a link to the event list. The map shows no events, so from the map this
 *  is the way to them. With no such event the link is not there: the bar says nothing, not "all clear". */
function ActNowLink() {
  const { data } = useQuery(statusQueries.current());
  const count = data?.actNowEvents ?? 0;
  if (count === 0) return null;

  return (
    <Link
      href="/monitoring/events"
      title={ACTION_GROUPS.act_now.definition}
      className={`${STATUS_TEXT} rounded-sm font-medium text-foreground underline-offset-4 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-sidebar-ring`}
    >
      <Signal>
        <span className="tabular-nums">{formatCount(count)}</span>{" "}
        <span className="hidden @3xl/top-bar:inline">{count === 1 ? "event " : "events "}</span>
        to act now
      </Signal>
    </Link>
  );
}

/** How old the data is: the end of the newest ingest run that succeeded. When it is older than
 *  DATA_STALE_AFTER_MINUTES, or when an admin paused the pipeline, the text says so, because an empty
 *  event list then does not mean "calm". */
function DataAge() {
  const query = useQuery(statusQueries.current());
  // The age needs the clock of the browser: the server render shows nothing here.
  const minute = useMinute();

  if (query.data === undefined) {
    // Loading: nothing. A failed refresh after a good one keeps the last data, and its age grows.
    return query.isError ? (
      <span
        title="The web app cannot read the state of the data now."
        className={`${STATUS_TEXT} text-sidebar-muted-foreground`}
      >
        Status not available
      </span>
    ) : null;
  }

  const { lastIngestAt, pipelinePaused, staleAfterMinutes } = query.data;
  if (pipelinePaused) {
    return (
      <span
        title="An administrator paused the pipeline: no source runs, so no new data comes in."
        className={`${STATUS_TEXT} font-medium text-foreground-soft`}
      >
        Pipeline paused
      </span>
    );
  }
  if (minute === null) return null;
  if (lastIngestAt === null) {
    return (
      <span
        title="No ingest run has succeeded yet. An empty event list does not mean that nothing happened."
        className={`${STATUS_TEXT} font-medium text-foreground`}
      >
        <Signal>No data yet</Signal>
      </span>
    );
  }

  const ageMinutes = Math.max(0, Math.floor((minute * 60_000 - Date.parse(lastIngestAt)) / 60_000));
  const definition = `The end of the newest ingest run that succeeded: ${formatUtc(lastIngestAt)}. An ingest run reads one source.`;
  if (ageMinutes >= staleAfterMinutes) {
    return (
      <span
        title={`${definition} After ${formatDuration(staleAfterMinutes)} with no such run, the data is old: an empty event list then does not mean that nothing happened.`}
        className={`${STATUS_TEXT} font-medium text-foreground`}
      >
        <Signal>No update for {formatDuration(ageMinutes)}</Signal>
      </span>
    );
  }

  const age = formatAge(lastIngestAt, minute * 60_000);
  return (
    <span
      title={definition}
      // Not STATUS_TEXT: its `inline-flex` wins over `hidden`. This text has no dot, so it needs no flex.
      className="hidden shrink-0 text-xs whitespace-nowrap text-sidebar-muted-foreground @3xl/top-bar:inline"
    >
      Updated {age === "now" ? "just now" : age}
    </span>
  );
}

// The items of the bar come and go with the width of the bar, not of the window: the bar is a size
// container (`@container/top-bar`), so the open or closed sidebar counts. The breadcrumb cuts its text
// last. Widths: the word "events", the normal age of the data ("Updated … ago") and
// the date from 48rem. A state that needs attention (events to act on, old data) shows at each width.
export function TopBar() {
  return (
    <header className="@container/top-bar sticky top-0 z-30 flex h-12 shrink-0 items-center gap-3 border-b border-sidebar-border bg-sidebar px-4 text-sidebar-foreground">
      <Link
        href="/monitoring/live-grid-map"
        className="rounded-md px-1 text-sidebar-foreground outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring md:hidden"
      >
        <Logo />
      </Link>

      <SidebarTrigger className="ml-auto text-foreground-soft hover:bg-sidebar-accent hover:text-sidebar-accent-foreground aria-expanded:bg-sidebar-accent focus-visible:border-transparent focus-visible:ring-2 focus-visible:ring-sidebar-ring md:ml-0" />

      <span className="hidden h-4 w-px shrink-0 bg-sidebar-border md:block" />

      <Suspense fallback={null}>
        <TopBarBreadcrumb />
      </Suspense>

      <div className="ml-auto hidden min-w-0 items-center gap-6 md:flex">
        <ActNowLink />
        <DataAge />
        <UtcClock
          className="shrink-0 text-sidebar-muted-foreground"
          dayClassName="hidden @3xl/top-bar:inline"
        />
      </div>
    </header>
  );
}
