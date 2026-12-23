// The log of the alert bot (user request, 2026-12-11): every message that GRIDEYE sent or recorded,
// one row for each channel, newest first. The second page of the section Administration.
import { dehydrate, HydrationBoundary, QueryClient } from "@tanstack/react-query";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { NotificationLogSkeleton } from "@/components/logs/notification-log-skeleton";
import { NotificationLogTable } from "@/components/logs/notification-log-table";
import { notificationLogQueries } from "@/lib/queries/notification-log";
import { listNotificationLog } from "@/lib/server/notification-log";

export const metadata: Metadata = {
  title: "Logs",
  description: "Every alert and digest that GRIDEYE sent to you or recorded.",
};

export default function LogsPage() {
  return (
    <div className="w-full">
      <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">Logs</h1>
      {/* The title is static. The table reads the database for each request and streams in. */}
      <Suspense fallback={<NotificationLogSkeleton />}>
        <LogsSection />
      </Suspense>
    </div>
  );
}

async function LogsSection() {
  // The log is live data: render it for each request, not at build time.
  await connection();
  const queryClient = new QueryClient();
  // The same key as the client component, with a direct database read. A failed read leaves the cache
  // empty: the client component then asks the API and shows the error state.
  await queryClient.prefetchQuery({
    ...notificationLogQueries.page(1),
    queryFn: () => listNotificationLog({ page: 1 }),
  });
  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <NotificationLogTable />
    </HydrationBoundary>
  );
}
