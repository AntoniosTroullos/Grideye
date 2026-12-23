"use client";

// The log of the alert bot (the page /administration/logs, user request of 2026-12-11): one row for each
// message to one channel, newest first, with the time, the channel, what the message was, and its status
// with the reason of a failure. TanStack Query owns the data in the browser: the first page comes from
// the server render, the other pages from GET /api/notifications. No data fetch in `useEffect`
//.
import { NOTIFY_CHANNELS, type NotificationKind, type NotificationLogItem } from "@grideye/shared";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, CircleAlert } from "lucide-react";
import { useRef, useState } from "react";
import { DataOriginBadge } from "@/components/data-origin-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatCount } from "@/lib/format";
import { notificationLogQueries } from "@/lib/queries/notification-log";
import { cn } from "@/lib/utils";
import { NotificationLogSkeleton } from "./notification-log-skeleton";

/** `11 Dec 2026, 00:29:20`: UTC, with the seconds, because one alert goes to many channels in a second. */
const TIME = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

const KIND_LABEL: Record<NotificationKind, string> = {
  event_alert: "Event alert",
  weather_alert: "Weather alert",
  digest: "Daily digest",
  test: "Test message",
  other: "Message",
};

/** The channels that have no switch on the Settings page. */
const OTHER_CHANNELS: Record<string, string> = { in_app: "In the app", teams: "Microsoft Teams" };

/** The name of a channel. */
function channelLabel(channel: string): string {
  const known = NOTIFY_CHANNELS.find((entry) => entry.id === channel);
  if (known) return known.label;
  return OTHER_CHANNELS[channel] ?? channel;
}

const STATUS: Record<
  NotificationLogItem["status"],
  { label: string; dotClassName: string; note?: string }
> = {
  sent: { label: "Sent", dotClassName: "bg-primary" },
  failed: { label: "Failed", dotClassName: "bg-critical" },
  recorded: {
    label: "Recorded",
    dotClassName: "bg-border-strong",
    note: "Sandbox mode: not sent.",
  },
  pending: { label: "Pending", dotClassName: "bg-border-strong" },
};

function LogRow({ item }: { item: NotificationLogItem }) {
  const status = STATUS[item.status];
  const detail = item.status === "failed" ? (item.error ?? "No reason was recorded.") : status.note;
  return (
    <tr className="align-top">
      <td className="py-3 pr-2 pl-4 text-foreground-soft tabular-nums">
        {TIME.format(new Date(item.createdAt))}
      </td>
      <td className="px-4 py-3">{channelLabel(item.channel)}</td>
      <td className="px-4 py-3">
        <p className="font-medium">
          {KIND_LABEL[item.kind]}
          {item.level ? `: ${item.level}` : null}
        </p>
        {item.subject || (item.subjectOrigin && item.subjectOrigin !== "live") ? (
          <p className="mt-0.5 truncate text-xs text-muted-foreground" title={item.subject ?? ""}>
            {item.subjectOrigin && item.subjectOrigin !== "live" ? (
              <DataOriginBadge origin={item.subjectOrigin} className="mr-1.5 align-[-1px]" />
            ) : null}
            {item.subject}
          </p>
        ) : null}
      </td>
      <td className="py-3 pr-4 pl-2">
        <p className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className={cn("size-2 shrink-0 rounded-full", status.dotClassName)}
          />
          {status.label}
        </p>
        {detail ? (
          <p className="mt-0.5 pl-4 text-xs break-words text-muted-foreground">{detail}</p>
        ) : null}
      </td>
    </tr>
  );
}

export function NotificationLogTable() {
  const queryClient = useQueryClient();
  const [requested, setRequested] = useState(1);
  const topRef = useRef<HTMLDivElement>(null);
  const query = useQuery({
    ...notificationLogQueries.page(requested),
    // The rows of the last page stay in the table while the new page loads.
    placeholderData: keepPreviousData,
  });

  if (query.isPending) return <NotificationLogSkeleton />;

  if (query.isError && !query.data) {
    return (
      <Alert variant="destructive" className="mt-6">
        <CircleAlert aria-hidden="true" />
        <AlertTitle>The log did not load.</AlertTitle>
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

  const { items, total, pageSize } = query.data;
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  // A page after the end shows the last page.
  const page = Math.min(requested, lastPage);
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  const goTo = (target: number) => {
    setRequested(Math.min(Math.max(1, target), lastPage));
    // After a click at the bottom of a long page, the new page starts at the top of the table.
    const top = topRef.current;
    if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: "start" });
  };
  // The next page loads when the pointer or the focus comes to its button.
  const prefetch = (target: number) => {
    if (target < 1 || target > lastPage) return;
    void queryClient.prefetchQuery(notificationLogQueries.page(target));
  };

  if (total === 0) {
    return (
      <div className="mt-6 rounded-xl border bg-card px-5 py-8 sm:px-6">
        <p className="font-semibold tracking-[-0.01em]">No messages yet.</p>
        <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-pretty text-muted-foreground">
          Each alert and digest that GRIDEYE sends to you gets one row here for each channel.
        </p>
      </div>
    );
  }

  return (
    <div>
      <p className="mt-2 text-base leading-normal text-foreground-soft" aria-live="polite">
        {formatCount(total)} {total === 1 ? "message" : "messages"} to you, newest first.
      </p>

      {query.isError ? (
        <Alert className="mt-4">
          <CircleAlert aria-hidden="true" />
          <AlertTitle>The page did not load.</AlertTitle>
          <AlertDescription>The table shows the last page that loaded.</AlertDescription>
        </Alert>
      ) : null}

      <div ref={topRef} className="mt-4 scroll-mt-14 overflow-hidden rounded-xl border bg-card">
        <div className="overflow-x-auto">
          <table
            className={cn(
              "w-full min-w-[46rem] table-fixed text-left text-sm transition-opacity duration-200 ease-out",
              query.isPlaceholderData && "opacity-60",
            )}
            aria-busy={query.isPlaceholderData}
          >
            <caption className="sr-only">
              Messages to you, page {page} of {lastPage}, newest first. The times are UTC.
            </caption>
            <thead className="border-b bg-secondary text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="w-44 py-2.5 pr-2 pl-4 font-medium">
                  Time (UTC)
                </th>
                <th scope="col" className="w-36 px-4 py-2.5 font-medium">
                  Channel
                </th>
                <th scope="col" className="px-4 py-2.5 font-medium">
                  Notification
                </th>
                <th scope="col" className="w-60 py-2.5 pr-4 pl-2 font-medium">
                  Status
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {items.map((item) => (
                <LogRow key={item.id} item={item} />
              ))}
            </tbody>
          </table>
        </div>

        {lastPage > 1 ? (
          <nav
            aria-label="Pages of the log"
            className="flex items-center justify-end gap-3 border-t px-4 py-2.5"
          >
            <p className="text-[0.8125rem] text-muted-foreground tabular-nums" aria-live="polite">
              {formatCount(first)}–{formatCount(last)} of {formatCount(total)}
            </p>
            <div className="flex items-center gap-1">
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
            </div>
          </nav>
        ) : null}
      </div>

      <p className="mt-4 max-w-[72ch] text-xs leading-relaxed text-pretty text-muted-foreground">
        The log shows only your own messages, with one row for each channel. In sandbox mode GRIDEYE records a message and does not send it. A channel that is off on the Settings page gets no message and no row.
      </p>
    </div>
  );
}
