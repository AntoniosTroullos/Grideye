// The loading state of the event list: the shape of the sentence, the filter bar and the events (the
// context line, the headline, the summary, the paragraph "Why it matters" and the strip of three facts),
// with no data.
import { Skeleton } from "@/components/ui/skeleton";

export function EventListSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div aria-busy="true" aria-live="polite">
      <span className="sr-only">The events load.</span>
      <Skeleton className="mt-3 h-5 w-64 max-w-full" />
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <Skeleton className="h-8 w-44 rounded-lg" />
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-8 w-[9.75rem] rounded-lg max-sm:hidden" />
        ))}
      </div>
      <div className="mt-6">
        <Skeleton className="my-2.5 h-5 w-24" />
        <div className="divide-y overflow-hidden rounded-xl border bg-card">
          {Array.from({ length: count }, (_, index) => (
            <div key={index} className="px-5 py-5 sm:px-6">
              <div className="flex justify-between gap-4">
                <Skeleton className="h-4 w-48" />
                <Skeleton className="h-4 w-28" />
              </div>
              <Skeleton className="mt-2.5 h-5 w-4/5" />
              <Skeleton className="mt-3 h-4 w-full max-w-[60ch]" />
              <Skeleton className="mt-2 h-4 w-3/5" />
              <Skeleton className="mt-4 h-4 w-full max-w-[56ch]" />
              <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t pt-3.5 sm:grid-cols-3">
                {Array.from({ length: 3 }, (_, fact) => (
                  <div key={fact} className="space-y-1.5">
                    <Skeleton className="h-3 w-16" />
                    <Skeleton className="h-4 w-24" />
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
