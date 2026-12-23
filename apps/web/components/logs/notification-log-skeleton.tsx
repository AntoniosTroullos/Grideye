// The loading state of the log of the alert bot: the shape of the sentence and of the table (rows of a
// time, a channel, a notification with its subject line and a status), with no data.
import { Skeleton } from "@/components/ui/skeleton";

export function NotificationLogSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-live="polite">
      <span className="sr-only">The log loads.</span>
      <Skeleton className="mt-3 h-5 w-72 max-w-full" />
      <div className="mt-4 overflow-hidden rounded-xl border bg-card">
        <div className="h-9 border-b bg-secondary" />
        <div className="divide-y">
          {Array.from({ length: rows }, (_, index) => (
            <div key={index} className="flex gap-6 px-4 py-3">
              <Skeleton className="h-4 w-36 shrink-0" />
              <Skeleton className="h-4 w-20 shrink-0 max-md:hidden" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-3 w-3/5" />
              </div>
              <Skeleton className="h-4 w-24 shrink-0 max-md:hidden" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
