// The settings (user request, 2026-12-11): the page of the section Administration. Its first block is
// "Notifications": an on/off switch for each channel of the alert bot.
import { dehydrate, HydrationBoundary, QueryClient } from "@tanstack/react-query";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { NotificationChannels } from "@/components/settings/notification-channels";
import { NotificationChannelsSkeleton } from "@/components/settings/notification-channels-skeleton";
import { settingsQueries } from "@/lib/queries/settings";
import { getNotifyChannelSettings } from "@/lib/server/notify-settings";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <div className="w-full max-w-4xl">
      <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">Settings</h1>
      <section aria-labelledby="settings-notifications" className="mt-8">
        <h2 id="settings-notifications" className="text-base font-semibold tracking-[-0.011em]">
          Notifications
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Alerts always show in the app. These switches are yours alone: GRIDEYE also sends your alerts to each channel that is on.
        </p>
        {/* The text is static. The switches read the database for each request and stream in. */}
        <Suspense fallback={<NotificationChannelsSkeleton />}>
          <NotificationsSection />
        </Suspense>
      </section>
    </div>
  );
}

async function NotificationsSection() {
  // The switches are live state: render them for each request, not at build time.
  await connection();
  const queryClient = new QueryClient();
  // The same key as the client component, with a direct database read. A failed read leaves the cache
  // empty: the client component then asks the API and shows the loading or the error state.
  await queryClient.prefetchQuery({
    ...settingsQueries.notifications(),
    queryFn: () => getNotifyChannelSettings(),
  });
  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <NotificationChannels />
    </HydrationBoundary>
  );
}
