// One row of the table of fetched items, and the row that starts a day. Each cell has one main line in
// the body text size, and at most one line of detail below it in a small muted text, so that the main
// lines of a row share one baseline. The row shows only the title, the link and the outlet of an item
//.
import type { ArticleListItem } from "@grideye/shared";
import { DataOriginBadge } from "@/components/data-origin-badge";
import { SOURCE_TIER } from "@/components/source-tier";
import {
  formatLanguage,
  formatUtc,
  formatUtcClock,
  formatUtcDay,
  formatUtcLongDate,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  isPrefilterRule,
  PREFILTER_RESULTS,
  PREFILTER_RULE_LABELS,
  type PrefilterTone,
} from "./prefilter";

/** The number of columns of the table, for the row of a day. */
export const ARTICLE_COLUMNS = 5;

/** The UTC day of an item: its publication time, else its fetch time (the order of the table). */
export const articleDay = (item: ArticleListItem): string =>
  (item.publishedAt ?? item.fetchedAt).slice(0, 10);

/** The row above the items of one UTC day. */
export function ArticleDayRow({ day }: { day: string }) {
  return (
    <tr className="bg-background">
      <th
        colSpan={ARTICLE_COLUMNS}
        scope="colgroup"
        className="px-4 pt-2.5 pb-2 text-left text-xs font-medium text-foreground-soft"
      >
        <time dateTime={day}>{formatUtcLongDate(`${day}T00:00:00Z`)}</time>
      </th>
    </tr>
  );
}

const DOT: Record<PrefilterTone, string> = {
  passed: "bg-primary",
  skipped: "bg-border-strong",
  waiting: "bg-muted-foreground",
  // A state that needs attention has a red dot and ink text, not red text.
  failed: "bg-critical",
};

const TEXT: Record<PrefilterTone, string> = {
  passed: "text-foreground",
  skipped: "text-muted-foreground",
  waiting: "text-foreground-soft",
  failed: "text-foreground",
};

/** The result of the noise filter, with the rule that decided it below. */
function PrefilterCell({ item }: { item: ArticleListItem }) {
  const result = PREFILTER_RESULTS[item.stage];
  const rule = item.prefilterRule;
  return (
    <>
      <span className="flex items-center gap-2" title={result.definition}>
        <span
          aria-hidden="true"
          className={cn("size-1.5 shrink-0 rounded-full", DOT[result.tone])}
        />
        <span className={TEXT[result.tone]}>{result.label}</span>
      </span>
      {rule ? (
        isPrefilterRule(rule) ? (
          <span className="mt-0.5 block truncate pl-3.5 text-xs text-muted-foreground">
            {PREFILTER_RULE_LABELS[rule]}
          </span>
        ) : (
          // A rule of a newer noise filter version that this table does not know yet: its key.
          <span className="mt-0.5 block truncate pl-3.5 font-mono text-xs text-muted-foreground">
            {rule}
          </span>
        )
      ) : null}
    </>
  );
}

export function ArticleRow({ item }: { item: ArticleListItem }) {
  const tier = SOURCE_TIER[item.sourceTier];
  // The fetch time has its date only when it is not the day of the row.
  const fetchedSameDay = item.fetchedAt.slice(0, 10) === articleDay(item);
  const details = [item.outlet, item.language ? formatLanguage(item.language) : null].filter(
    (part): part is string => Boolean(part),
  );

  return (
    <tr className="align-top transition-colors duration-150 ease-out hover:bg-muted">
      <td className="py-3 pr-2 pl-4 whitespace-nowrap text-foreground-soft tabular-nums">
        {item.publishedAt ? (
          <time dateTime={item.publishedAt} title={formatUtc(item.publishedAt)}>
            {formatUtcClock(item.publishedAt)}
          </time>
        ) : (
          <span
            className="text-muted-foreground"
            title="The source gave no publication date. The table uses the fetch time."
          >
            —
          </span>
        )}
      </td>

      <td className="px-4 py-3">
        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          title={item.title}
          className="line-clamp-3 font-medium text-pretty text-foreground underline-offset-[3px] transition-colors duration-150 ease-out hover:text-primary hover:underline"
        >
          {item.title}
        </a>
        {details.length > 0 || item.dataOrigin !== "live" ? (
          <p className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
            {item.dataOrigin !== "live" ? (
              <DataOriginBadge origin={item.dataOrigin} className="shrink-0" />
            ) : null}
            <span className="truncate">
              {details.map((part, index) => (
                <span key={index}>
                  {index > 0 ? <span aria-hidden="true"> · </span> : null}
                  {index > 0 ? <span className="sr-only">, </span> : null}
                  {part}
                </span>
              ))}
            </span>
          </p>
        ) : null}
      </td>

      <td className="px-4 py-3">
        <PrefilterCell item={item} />
      </td>

      <td className="px-4 py-3">
        <span className="line-clamp-2 text-foreground-soft" title={item.sourceName}>
          {item.sourceName}
        </span>
        <span
          className="mt-0.5 block truncate text-xs text-muted-foreground"
          title={tier?.definition}
        >
          Tier {item.sourceTier}: {tier?.label ?? "unknown"}
        </span>
      </td>

      <td className="py-3 pr-4 pl-2 text-right whitespace-nowrap text-muted-foreground tabular-nums">
        <time dateTime={item.fetchedAt} title={formatUtc(item.fetchedAt)}>
          {fetchedSameDay
            ? formatUtcClock(item.fetchedAt)
            : `${formatUtcDay(item.fetchedAt)}, ${formatUtcClock(item.fetchedAt)}`}
        </time>
      </td>
    </tr>
  );
}
