"use client";

// When the last article of an event was seen. The event has no "live" tag: this time tells a person
// if the event is current, so the browser adds the age ("2 h ago"). The server render has no clock
// (useMinute gives null there) and shows the date and the time only.
import { useMinute } from "@/hooks/use-minute";
import { formatAge, formatUtc, formatUtcDate, formatUtcDay, formatUtcTime } from "@/lib/format";

export function EventTime({
  firstSeenAt,
  lastSeenAt,
}: {
  firstSeenAt: string;
  lastSeenAt: string;
}) {
  const minute = useMinute();
  const now = minute === null ? null : minute * 60_000;
  const age = now === null ? null : formatAge(lastSeenAt, now);
  // The same UTC day as now: the time is enough. Another day: the day comes before the time.
  const sameDay =
    now !== null && formatUtcDay(lastSeenAt) === formatUtcDay(new Date(now).toISOString());

  return (
    <time
      dateTime={lastSeenAt}
      title={`Last seen ${formatUtc(lastSeenAt)}. First seen ${formatUtc(firstSeenAt)}.`}
      className="shrink-0 whitespace-nowrap tabular-nums"
    >
      <span className="sr-only">Last seen </span>
      {age ? (
        <>
          <span className="text-foreground-soft">{age}</span>
          {" · "}
          {sameDay ? null : `${formatUtcDay(lastSeenAt)}, `}
          {formatUtcTime(lastSeenAt)}
        </>
      ) : (
        <>
          {formatUtcDate(lastSeenAt)}
          {" · "}
          {formatUtcTime(lastSeenAt)}
        </>
      )}
    </time>
  );
}
