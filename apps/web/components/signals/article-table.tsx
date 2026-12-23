"use client";

// The table of the fetched items (the page /monitoring/signals): every article that a source gave, before
// the pipeline filters it, newest first, with a filter bar above it. TanStack Query owns the data in the
// browser: the first page comes from the server render, the other pages and the filtered pages from
// GET /api/articles. No data fetch in `useEffect`. The table shows only the title, the
// link and the outlet of an item.
import { ARTICLE_PAGE_SIZES, type ArticleListItem, GDELT_ATTRIBUTION } from "@grideye/shared";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  CircleAlert,
} from "lucide-react";
import { Fragment, useRef, useState } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatCount } from "@/lib/format";
import {
  ARTICLE_FIRST_PAGE,
  type ArticleFilters,
  type ArticlePage,
  articleQueries,
} from "@/lib/queries/articles";
import { cn } from "@/lib/utils";
import { ArticleFilterBar, hasArticleFilters } from "./article-filters";
import { ArticleDayRow, ArticleRow, articleDay } from "./article-row";
import { ArticleTableSkeleton } from "./article-table-skeleton";

function PageSizeSelect({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  return (
    <label className="flex items-center gap-2 text-[0.8125rem] text-muted-foreground">
      Rows per page
      <span className="relative">
        <select
          className="h-7 cursor-pointer appearance-none rounded-lg border border-input bg-card pr-7 pl-2.5 text-[0.8125rem] text-foreground-soft tabular-nums outline-none transition-[border-color,box-shadow] duration-150 ease-out hover:border-input-hover focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring-soft"
          value={value}
          onChange={(change) => onChange(Number(change.target.value))}
        >
          {ARTICLE_PAGE_SIZES.map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </select>
        <ChevronDown
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-muted-foreground"
        />
      </span>
    </label>
  );
}

/** The items of a page in runs of one UTC day, in the order of the page. */
function groupByDay(items: ArticleListItem[]): { day: string; items: ArticleListItem[] }[] {
  const groups: { day: string; items: ArticleListItem[] }[] = [];
  for (const item of items) {
    const day = articleDay(item);
    const last = groups.at(-1);
    if (last?.day === day) last.items.push(item);
    else groups.push({ day, items: [item] });
  }
  return groups;
}

export function ArticleTable() {
  const queryClient = useQueryClient();
  const [position, setPosition] = useState<ArticlePage>(ARTICLE_FIRST_PAGE);
  const topRef = useRef<HTMLDivElement>(null);
  const query = useQuery({
    ...articleQueries.page(position),
    // The rows of the last page stay in the table while the new page or the new filter loads.
    placeholderData: keepPreviousData,
  });

  if (query.isPending) return <ArticleTableSkeleton />;

  if (query.isError && !query.data) {
    return (
      <Alert variant="destructive" className="mt-6">
        <CircleAlert aria-hidden="true" />
        <AlertTitle>The fetched items did not load.</AlertTitle>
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
    );
  }

  const { items, total, all, live, options } = query.data;
  const sources = options.sources.length;
  const { result, rule, language, sourceId, tier, pageSize } = position;
  const filters: ArticleFilters = { result, rule, language, sourceId, tier };
  const filtered = hasArticleFilters(filters);
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  // A page after the end (the total got smaller) shows the last page.
  const page = Math.min(position.page, lastPage);
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);
  const showsGdelt = items.some((item) => item.sourceKind === "gdelt");

  // A new filter starts again at the first page, with the same page size.
  const setFilters = (next: ArticleFilters) => setPosition({ ...next, page: 1, pageSize });
  const goTo = (target: number) => {
    setPosition({ ...position, page: Math.min(Math.max(1, target), lastPage) });
    // After a click at the bottom of a long page, the new page starts at the top of the table.
    const top = topRef.current;
    if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: "start" });
  };
  // The next page loads when the pointer or the focus comes to its button, so that the click shows it
  // at once.
  const prefetch = (target: number) => {
    if (target < 1 || target > lastPage) return;
    void queryClient.prefetchQuery(articleQueries.page({ ...position, page: target }));
  };

  if (all === 0) {
    return (
      <div className="mt-6 rounded-xl border bg-card px-5 py-8 sm:px-6">
        <p className="font-semibold tracking-[-0.01em]">No items yet.</p>
        <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-pretty text-muted-foreground">
          No source gave an item yet. GRIDEYE reads the sources again while a page is open. Load this page again in a few minutes.
        </p>
      </div>
    );
  }

  return (
    <div>
      {/* The sentence gives the count of the table: all items, or the items that match the filters. */}
      <p className="mt-2 text-base leading-normal text-foreground-soft" aria-live="polite">
        {filtered ? (
          <>
            {formatCount(total)} of {formatCount(all)} items match the filters.
          </>
        ) : (
          <>
            {formatCount(all)} items from {formatCount(sources)}{" "}
            {sources === 1 ? "source" : "sources"}, as the sources gave them, before the noise filter.
          </>
        )}
        {live === all ? " All items are live data." : null}
      </p>

      <ArticleFilterBar filters={filters} options={options} onChange={setFilters} />

      {query.isError ? (
        <Alert className="mt-4">
          <CircleAlert aria-hidden="true" />
          <AlertTitle>The page did not load.</AlertTitle>
          <AlertDescription>The table shows the last page that loaded.</AlertDescription>
        </Alert>
      ) : null}

      <div ref={topRef} className="mt-4 scroll-mt-14 overflow-hidden rounded-xl border bg-card">
        {total === 0 ? (
          <div className="px-5 py-8 sm:px-6">
            <p className="font-semibold tracking-[-0.01em]">No item matches these filters.</p>
            <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-pretty text-muted-foreground">
              Remove a filter, or clear all of them to see the {formatCount(all)} items.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-4"
              onClick={() => setFilters({})}
            >
              Clear filters
            </Button>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table
                className={cn(
                  "w-full min-w-[50rem] table-fixed text-left text-sm transition-opacity duration-200 ease-out",
                  query.isPlaceholderData && "opacity-60",
                )}
                aria-busy={query.isPlaceholderData}
              >
                <caption className="sr-only">
                  {filtered ? "Fetched items that match the filters" : "Fetched items"}, page {page}{" "}
                  of {lastPage}, newest first. The times are UTC.
                </caption>
                <thead className="border-b bg-secondary text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="w-20 py-2.5 pr-2 pl-4 font-medium">
                      Published
                    </th>
                    <th scope="col" className="px-4 py-2.5 font-medium">
                      Item
                    </th>
                    <th scope="col" className="w-48 px-4 py-2.5 font-medium xl:w-52">
                      Noise filter
                    </th>
                    <th scope="col" className="w-48 px-4 py-2.5 font-medium xl:w-64">
                      Source
                    </th>
                    <th scope="col" className="w-28 py-2.5 pr-4 pl-2 text-right font-medium">
                      Fetched
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {groupByDay(items).map((group) => (
                    <Fragment key={group.day}>
                      <ArticleDayRow day={group.day} />
                      {group.items.map((item) => (
                        <ArticleRow key={item.id} item={item} />
                      ))}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>

            <nav
              aria-label="Pages of the table"
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t px-4 py-2.5"
            >
              <PageSizeSelect
                value={pageSize}
                onChange={(size) => setPosition({ ...filters, page: 1, pageSize: size })}
              />
              <div className="flex items-center gap-3">
                <p
                  className="text-[0.8125rem] text-muted-foreground tabular-nums"
                  aria-live="polite"
                >
                  {formatCount(first)}–{formatCount(last)} of {formatCount(total)}
                </p>
                <div className="flex items-center gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="icon-sm"
                    aria-label="First page"
                    disabled={page === 1}
                    onClick={() => goTo(1)}
                  >
                    <ChevronsLeft aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon-sm"
                    aria-label="Previous page"
                    disabled={page === 1}
                    onPointerEnter={() => prefetch(page - 1)}
                    onFocus={() => prefetch(page - 1)}
                    onClick={() => goTo(page - 1)}
                  >
                    <ChevronLeft aria-hidden="true" />
                  </Button>
                  <span className="px-2 text-[0.8125rem] text-foreground-soft tabular-nums">
                    Page {formatCount(page)} of {formatCount(lastPage)}
                  </span>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon-sm"
                    aria-label="Next page"
                    disabled={page === lastPage}
                    onPointerEnter={() => prefetch(page + 1)}
                    onFocus={() => prefetch(page + 1)}
                    onClick={() => goTo(page + 1)}
                  >
                    <ChevronRight aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon-sm"
                    aria-label="Last page"
                    disabled={page === lastPage}
                    onPointerEnter={() => prefetch(lastPage)}
                    onFocus={() => prefetch(lastPage)}
                    onClick={() => goTo(lastPage)}
                  >
                    <ChevronsRight aria-hidden="true" />
                  </Button>
                </div>
              </div>
            </nav>
          </>
        )}
      </div>

      <p className="mt-4 max-w-[72ch] text-xs leading-relaxed text-pretty text-muted-foreground">
        The table shows the title, the link and the outlet of each item. The text of the articles
        stays internal. The noise filter uses rules and the marks that people give (relevant, noise). Only the items that pass show in the list of the events to act on. The times are UTC.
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
    </div>
  );
}
