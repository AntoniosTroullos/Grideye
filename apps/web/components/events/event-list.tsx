"use client";

// The event list of the page /events. TanStack Query owns the data in the
// browser: the first page comes from the server render, the next pages and the refresh come from
// GET /api/events. No data fetch in `useEffect`.
// The page is one column of text. A sentence says how many events need action, the list has one
// section for each action level, and one note at the end says how the texts and the numbers are made.
import {
  EVENT_KIND_LABELS,
  EVENT_KINDS,
  type EventListItem,
  type EventListResponse,
  eventKindSchema,
  GDELT_ATTRIBUTION,
  RISK_CATEGORIES,
  RISK_CATEGORY_KEYS,
  type RiskCategory,
} from "@grideye/shared";
import { useInfiniteQuery } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { useState } from "react";
import { FilterSelect, FilterSwitch, type FilterSwitchOption } from "@/components/filter-controls";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { countWord, formatCount, formatCountry } from "@/lib/format";
import { EVENT_PAGE_SIZE, type EventFilters, eventQueries } from "@/lib/queries/events";
import { cn } from "@/lib/utils";
import {
  ACTION_GROUP_ORDER,
  ACTION_GROUPS,
  type ActionGroupKey,
  actionGroupOf,
} from "./action-level";
import { EventItem } from "./event-item";
import { EventListSkeleton } from "./event-list-skeleton";

const REFRESH_MS = 60_000;
// New events fade in one after the other. The delay stops after a few events, so that a long page does
// not wait for its last event.
const STAGGER_MS = 30;
const STAGGER_MAX_STEPS = 6;

type EventView = NonNullable<EventFilters["view"]>;

const VIEWS: FilterSwitchOption<EventView>[] = [
  {
    value: "important",
    label: "To act on",
    definition: "Only the energy events that Elia Group must act on or prepare for.",
  },
  {
    value: "all",
    label: "All signals",
    definition:
      "Also the topics with a low priority and the topics that the noise filter removed. Use it to check what is not in the list.",
  },
];

/** The countries of the Elia Group area: Elia (Belgium) and 50Hertz (Germany). */
const HOME_COUNTRIES = ["BE", "DE"];

/** Belgium and Germany first (the Elia Group area), then the other countries by name. */
function orderCountries(codes: string[]): string[] {
  const rank = (code: string) => {
    const index = HOME_COUNTRIES.indexOf(code);
    return index === -1 ? HOME_COUNTRIES.length : index;
  };
  return [...codes].sort(
    (a, b) => rank(a) - rank(b) || formatCountry(a).localeCompare(formatCountry(b)),
  );
}

/** The filters, without the view: the view is not a filter, and "Clear" keeps it. */
const hasFilters = (filters: EventFilters) =>
  Boolean(filters.minConfidence || filters.category || filters.kind || filters.country);

/** A select of the filter bar of this page: narrower than the default, so that the bar is one row. */
const SELECT_WIDTH = "sm:w-[9.75rem]";

function Toolbar({
  filters,
  options,
  onChange,
}: {
  filters: EventFilters;
  /** The kinds and the countries of the events of the view. Undefined before the first answer. */
  options: EventListResponse["options"] | undefined;
  onChange: (filters: EventFilters) => void;
}) {
  // A value that is set stays in its list, also when the new view has no event with it.
  const kinds = EVENT_KINDS.filter(
    (kind) => kind === filters.kind || options?.kinds.includes(kind),
  );
  const countries = orderCountries([
    ...new Set([...(options?.countries ?? []), ...(filters.country ? [filters.country] : [])]),
  ]);

  return (
    <form
      className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:gap-2"
      aria-label="View and filters"
      onSubmit={(submit) => submit.preventDefault()}
    >
      <FilterSwitch
        name="view"
        label="View"
        options={VIEWS}
        value={filters.view ?? "important"}
        onChange={(view) => onChange({ ...filters, view })}
      />
      {/* On a phone the selects are a grid of two columns below the view switch. */}
      <div className="grid grid-cols-2 gap-2 sm:contents">
        <FilterSelect
          label="Kind of news"
          className={SELECT_WIDTH}
          value={filters.kind ?? ""}
          onChange={(value) => {
            const kind = eventKindSchema.safeParse(value);
            onChange({ ...filters, kind: kind.success ? kind.data : undefined });
          }}
        >
          <option value="">Any kind</option>
          {kinds.map((kind) => (
            <option key={kind} value={kind}>
              {EVENT_KIND_LABELS[kind]}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          label="Country"
          className={SELECT_WIDTH}
          value={filters.country ?? ""}
          onChange={(value) => onChange({ ...filters, country: value || undefined })}
        >
          <option value="">All countries</option>
          {countries.map((code) => (
            <option key={code} value={code}>
              {formatCountry(code)}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          label="Risk category"
          className={SELECT_WIDTH}
          value={filters.category ?? ""}
          onChange={(value) =>
            onChange({ ...filters, category: (value || undefined) as RiskCategory | undefined })
          }
        >
          <option value="">All categories</option>
          {RISK_CATEGORY_KEYS.map((key) => (
            <option key={key} value={key}>
              {RISK_CATEGORIES[key].label}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          label="Confidence"
          className={SELECT_WIDTH}
          value={filters.minConfidence ? String(filters.minConfidence) : ""}
          onChange={(value) =>
            onChange({ ...filters, minConfidence: value ? Number(value) : undefined })
          }
        >
          <option value="">Any confidence</option>
          <option value="50">Confidence 50%+</option>
          <option value="75">Confidence 75%+</option>
        </FilterSelect>
      </div>
      {hasFilters(filters) ? (
        // The view is not a filter: it stays.
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="self-start sm:self-auto"
          onClick={() => onChange({ view: filters.view })}
        >
          Clear
        </Button>
      ) : null}
    </form>
  );
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The events of the list in their action groups, in the order of the page. */
function groupByAction(
  events: EventListItem[],
): { key: ActionGroupKey; events: EventListItem[] }[] {
  const byKey = new Map<ActionGroupKey, EventListItem[]>();
  for (const event of events) {
    const key = actionGroupOf(event.status, event.relevance);
    const group = byKey.get(key);
    if (group) group.push(event);
    else byKey.set(key, [event]);
  }
  return ACTION_GROUP_ORDER.flatMap((key) => {
    const group = byKey.get(key);
    return group ? [{ key, events: group }] : [];
  });
}

export function EventList() {
  const [filters, setFilters] = useState<EventFilters>({});
  const query = useInfiniteQuery({
    ...eventQueries.list(filters),
    // The list of the last filter stays on the page while the new one loads.
    placeholderData: (previous) => previous,
    refetchInterval: REFRESH_MS,
  });

  const view = filters.view ?? "important";
  const hasFilter = hasFilters(filters);
  const totals = query.data?.pages[0]?.totals;
  const events = query.data?.pages.flatMap((page) => page.items) ?? [];
  const groups = groupByAction(events);
  const more = Boolean(query.hasNextPage);
  // The list is in the order of the level. With more pages to load, a group can get more events only
  // when its lowest level is not above the level of the last loaded event.
  const lastLevel = events.at(-1)?.relevance ?? -1;
  // The default view is empty, but the pipeline has topics that the gate dismissed or that wait.
  const hasOtherTopics =
    view === "important" && (totals?.dismissedEvents ?? 0) + (totals?.candidateEvents ?? 0) > 0;
  const showsGdelt = events.some((event) => event.sources.some((source) => source.viaGdelt));

  if (query.isPending) return <EventListSkeleton />;

  if (query.isError && !query.data) {
    return (
      <div className="mt-6 space-y-6">
        <Toolbar filters={filters} options={undefined} onChange={setFilters} />
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertTitle>The events did not load.</AlertTitle>
          <AlertDescription>
            <p>
              The GRIDEYE API gave no answer. Try again in a minute.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              {query.isFetching ? "Trying…" : "Try again"}
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  // One sentence in place of a row of numbers: how many events need action.
  let lead: string | null = null;
  if (totals && events.length > 0) {
    const active = totals.activeEvents;
    if (hasFilter) {
      const one = events.length === 1 && !more;
      lead = `${capital(countWord(events.length))}${more ? " or more" : ""} of ${countWord(totals.events)} ${view === "all" ? "signals" : "events"} ${one ? "matches" : "match"} the filters.`;
    } else if (view === "all") {
      lead = `${capital(countWord(totals.events))} signals. ${capital(countWord(active))} of them ${active === 1 ? "is an event" : "are events"} to act on.`;
    } else {
      const now = events.filter(
        (event) => actionGroupOf(event.status, event.relevance) === "act_now",
      ).length;
      lead = `${capital(countWord(active))} ${active === 1 ? "event" : "events"} to act on.`;
      if (!more && now > 0)
        lead += ` ${capital(countWord(now))} ${now === 1 ? "needs" : "need"} action now.`;
    }
  }

  return (
    <div>
      {lead ? <p className="mt-2 text-base leading-normal text-foreground-soft">{lead}</p> : null}

      <div className="mt-6 space-y-6">
        <Toolbar filters={filters} options={query.data?.pages[0]?.options} onChange={setFilters} />

        {query.isError ? (
          <Alert>
            <CircleAlert aria-hidden="true" />
            <AlertTitle>The refresh failed.</AlertTitle>
            <AlertDescription>The list shows the last data that loaded.</AlertDescription>
          </Alert>
        ) : null}

        {events.length === 0 ? (
          <div className="rounded-xl border bg-card px-5 py-8 sm:px-6">
            <p className="font-semibold tracking-[-0.01em]">
              {hasFilter
                ? "No event matches these filters."
                : hasOtherTopics
                  ? "No event needs action now."
                  : "No events yet."}
            </p>
            <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-pretty text-muted-foreground">
              {hasFilter
                ? "Clear the filters to see all events."
                : hasOtherTopics
                  ? "The sources gave topics, but the rules rated none of them as an event that Elia Group must act on or prepare for."
                  : "The sources gave no event yet. GRIDEYE reads them again while this page is open, and the list then refreshes."}
            </p>
            {hasFilter || hasOtherTopics ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="mt-4"
                onClick={() => setFilters(hasFilter ? { view: filters.view } : { view: "all" })}
              >
                {hasFilter ? "Clear filters" : "Show all signals"}
              </Button>
            ) : null}
          </div>
        ) : (
          <div
            className={cn(
              "space-y-7 transition-opacity duration-200 ease-out",
              query.isPlaceholderData && "opacity-60",
            )}
            aria-busy={query.isPlaceholderData}
          >
            {groups.map((group) => {
              const item = ACTION_GROUPS[group.key];
              const id = `events-${group.key}`;
              const open = more && item.minLevel <= lastLevel;
              return (
                <section key={group.key} aria-labelledby={id}>
                  {/* The header stays under the top bar (3rem) while its events scroll. */}
                  <header className="sticky top-12 z-10 flex items-baseline gap-2 bg-background py-2.5">
                    <span
                      aria-hidden="true"
                      className={cn("size-2 shrink-0 self-center rounded-full", item.dotClassName)}
                    />
                    <h2
                      id={id}
                      title={item.definition}
                      className="text-sm font-semibold tracking-[-0.006em]"
                    >
                      {item.label}
                    </h2>
                    <span className="text-sm text-muted-foreground tabular-nums">
                      {formatCount(group.events.length)}
                      {open ? "+" : null}
                      <span className="sr-only">
                        {group.events.length === 1 ? " event" : " events"}
                        {open ? " loaded, more to load" : null}
                      </span>
                    </span>
                    <p className="ml-auto hidden text-[0.8125rem] text-muted-foreground sm:block">
                      {item.hint}
                    </p>
                  </header>
                  <ul
                    className={cn(
                      "divide-y overflow-hidden rounded-xl border bg-card",
                      group.key === "act_now" && "border-critical-border",
                    )}
                  >
                    {group.events.map((event, index) => (
                      <li
                        key={event.id}
                        // An event fades in when it first appears: on the first load, on a new filter, on
                        // the next page, and when a new event arrives with the refresh. No movement with
                        // reduced motion.
                        className="transition-[opacity,translate] duration-250 ease-out-strong starting:opacity-0 motion-safe:starting:translate-y-1"
                        style={{
                          transitionDelay: `${Math.min(index % EVENT_PAGE_SIZE, STAGGER_MAX_STEPS) * STAGGER_MS}ms`,
                        }}
                      >
                        <EventItem event={event} />
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}

        {query.hasNextPage ? (
          <div className="flex justify-center">
            <Button
              type="button"
              variant="outline"
              disabled={query.isFetchingNextPage}
              onClick={() => void query.fetchNextPage()}
            >
              {query.isFetchingNextPage ? "Loading…" : "Load more"}
            </Button>
          </div>
        ) : null}

        {events.length > 0 ? (
          // What a person must know about the texts and the numbers, said one time for the list.
          <p className="max-w-[72ch] text-xs leading-relaxed text-pretty text-muted-foreground">
            The heading is the title of the main article, in its own language, and the summary comes from its source. Fixed rules set the level of each event. The
            confidence shows how well the sources support the event. Code calculates it from the
            sources, and it is not a probability.
            {showsGdelt ? (
              <>
                {" "}
                {GDELT_ATTRIBUTION.text}{" "}
                <a
                  href={GDELT_ATTRIBUTION.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline decoration-primary-border underline-offset-[3px] transition-colors duration-150 hover:text-foreground hover:decoration-foreground"
                >
                  gdeltproject.org
                </a>
              </>
            ) : null}
          </p>
        ) : null}
      </div>
    </div>
  );
}
