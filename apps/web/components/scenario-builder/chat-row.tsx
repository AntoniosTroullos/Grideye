"use client";

// One chat in the history of the Scenario Builder: its title, then the count of its
// scenarios and its age, in one line. The start page list and the full history use it. The browser adds
// the age ("3 h ago"); the server render has no clock (`useMinute` gives null there) and shows the date.
import type { ScenarioChatListItem } from "@grideye/shared";
import Link from "next/link";
import { useMinute } from "@/hooks/use-minute";
import { formatAge, formatUtcDay } from "@/lib/format";

const scenarioCount = (count: number) =>
  count === 0 ? "No scenario" : count === 1 ? "1 scenario" : `${count} scenarios`;

export function ChatRow({ item, onOpen }: { item: ScenarioChatListItem; onOpen?: () => void }) {
  const minute = useMinute();
  const age =
    (minute === null ? null : formatAge(item.updatedAt, minute * 60_000)) ??
    formatUtcDay(item.updatedAt);
  return (
    <Link
      href={`/operations/scenarios/${item.id}`}
      onClick={onOpen}
      className="group flex items-baseline gap-4 rounded-md px-2 py-1.5 outline-none transition-colors duration-150 hover:bg-secondary focus-visible:ring-3 focus-visible:ring-ring-soft"
    >
      <span className="min-w-0 flex-1 truncate text-[0.8125rem] leading-5 text-foreground-soft transition-colors duration-150 group-hover:text-foreground">
        {item.title}
      </span>
      <span className="shrink-0 text-xs leading-5 text-muted-foreground tabular-nums">
        {item.fromEvent ? <span className="hidden sm:inline">From an event · </span> : null}
        {scenarioCount(item.scenarios)} · <time dateTime={item.updatedAt}>{age}</time>
      </span>
    </Link>
  );
}
