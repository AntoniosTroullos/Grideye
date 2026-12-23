// The loading state of the block "Notifications" of the Settings page: the rows of the channels, with no
// data.
import { Skeleton } from "@/components/ui/skeleton";

export function NotificationChannelsSkeleton() {
  return (
    <div aria-busy="true" className="mt-4 divide-y overflow-hidden rounded-xl border bg-card">
      <span className="sr-only">The notification settings load.</span>
      {Array.from({ length: 3 }, (_, index) => (
        <div key={index} className="flex h-12 items-center justify-between gap-4 px-4">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-5 w-8 rounded-full" />
        </div>
      ))}
    </div>
  );
}
