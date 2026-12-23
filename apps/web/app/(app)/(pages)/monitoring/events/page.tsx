// The event list. It was the home page; the home page is now the map. No login
// and no personal view in v1. The page is one reading column: the events are text to read, not a grid.
import { dehydrate, HydrationBoundary, QueryClient } from "@tanstack/react-query";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { EventList } from "@/components/events/event-list";
import { EventListSkeleton } from "@/components/events/event-list-skeleton";
import { EVENT_PAGE_SIZE, eventQueries } from "@/lib/queries/events";
import { listEvents } from "@/lib/server/events";

export const metadata: Metadata = { title: "Events" };

export default function EventsPage() {
  return (
    <div className="w-full max-w-4xl">
      <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">Events</h1>
      {/* The title is static. The list reads the database for each request and streams in. */}
      <Suspense fallback={<EventListSkeleton />}>
        <EventsSection />
      </Suspense>
    </div>
  );
}

async function EventsSection() {
  // The list is live data: render it for each request, not at build time.
  await connection();
  const queryClient = new QueryClient();
  // The same key as the client component, with a direct database read. A failed read leaves the cache
  // empty: the client component then asks the API and shows the error state.
  await queryClient.prefetchInfiniteQuery({
    ...eventQueries.list(),
    queryFn: () => listEvents({ limit: EVENT_PAGE_SIZE }),
  });
  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <EventList />
    </HydrationBoundary>
  );
}
