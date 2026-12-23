"use client";

// The full history of the Scenario Builder: "See full
// history" below the box of the start page opens a dialog with a search box and all stored chats, the
// newest change first. The search filters the titles in the browser as the person types (all words must
// be in the title); Enter opens the first chat that matches. TanStack Query reads the chats when the
// dialog opens (`scenarioChatQueries.list`), so the list is current each time.
import type { ScenarioChatListItem } from "@grideye/shared";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { scenarioChatQueries } from "@/lib/queries/scenario-chats";
import { ChatRow } from "./chat-row";

const plural = (count: number) => (count === 1 ? "1 chat" : `${count} chats`);

/** The chats whose title has every word of the search, in the order of the list. */
function matching(items: ScenarioChatListItem[], search: string): ScenarioChatListItem[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return items;
  return items.filter((item) => {
    const title = item.title.toLowerCase();
    return words.every((word) => title.includes(word));
  });
}

export function HistoryDialog({ className }: { className?: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const chats = useQuery({ ...scenarioChatQueries.list(), enabled: open });
  const all = chats.data ?? [];
  const items = matching(all, search);

  function change(next: boolean) {
    setOpen(next);
    // A new search each time the dialog opens.
    if (!next) setSearch("");
  }

  function openChat(id: string) {
    // Close first: Next.js keeps this page when it navigates, and Back must not show the dialog again.
    change(false);
    router.push(`/operations/scenarios/${id}`);
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger className={className}>See full history</DialogTrigger>
      <DialogContent initialFocus={inputRef} className="gap-0 overflow-hidden p-0">
        <div className="px-4 pt-4 pb-3">
          <DialogTitle className="text-[0.9375rem] leading-6">Scenario history</DialogTitle>
          <label className="relative mt-3 block">
            <span className="sr-only">Search the chats</span>
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <input
              ref={inputRef}
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && items[0]) {
                  event.preventDefault();
                  openChat(items[0].id);
                }
              }}
              placeholder="Search by event or first message"
              autoComplete="off"
              className="h-9 w-full min-w-0 rounded-lg border border-input bg-transparent pr-2.5 pl-8 text-base outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring-soft md:text-sm"
            />
          </label>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain border-t px-2 py-2 [scrollbar-width:thin]">
          {chats.isPending ? (
            <div aria-busy="true" className="space-y-2.5 px-2 py-1.5">
              <span className="sr-only">The history loads.</span>
              <Skeleton className="h-4 w-4/5" />
              <Skeleton className="h-4 w-3/5" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ) : chats.isError ? (
            <p className="px-2 py-1.5 text-[0.8125rem] leading-5 text-foreground-soft">
              The history did not load.{" "}
              <button
                type="button"
                onClick={() => void chats.refetch()}
                className="cursor-pointer rounded-sm font-medium text-primary underline-offset-[3px] outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring-soft"
              >
                Try again
              </button>
            </p>
          ) : all.length === 0 ? (
            <p className="px-2 py-1.5 text-[0.8125rem] leading-5 text-muted-foreground">
              No chats yet. Your first message starts one.
            </p>
          ) : items.length === 0 ? (
            <p className="px-2 py-1.5 text-[0.8125rem] leading-5 text-muted-foreground">
              No chat matches “{search.trim()}”.
            </p>
          ) : (
            <ul>
              {items.map((item) => (
                <li key={item.id}>
                  <ChatRow item={item} onOpen={() => change(false)} />
                </li>
              ))}
            </ul>
          )}
        </div>

        {chats.isSuccess && all.length > 0 ? (
          <p className="border-t px-4 py-2 text-xs leading-5 text-muted-foreground tabular-nums">
            {search.trim() ? `${items.length} of ${plural(all.length)}` : plural(all.length)}
          </p>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
