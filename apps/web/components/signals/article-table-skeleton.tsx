// The loading state of the table of fetched items: the shape of the sentence, the filter bar, the table
// (a day row, then rows of a time, a title with its detail line, a result, a source and a time) and the
// page controls, with no data.
import { Skeleton } from "@/components/ui/skeleton";

export function ArticleTableSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-live="polite">
      <span className="sr-only">The fetched items load.</span>
      <Skeleton className="mt-3 h-5 w-[28rem] max-w-full" />
      <div className="mt-6 flex flex-wrap gap-2">
        <Skeleton className="h-8 w-56" />
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-8 w-[11.75rem] max-sm:hidden" />
        ))}
      </div>
      <div className="mt-4 overflow-hidden rounded-xl border bg-card">
        <div className="h-9 border-b bg-secondary" />
        <div className="h-8 border-b bg-background" />
        <div className="divide-y">
          {Array.from({ length: rows }, (_, index) => (
            <div key={index} className="flex gap-6 px-4 py-3">
              <Skeleton className="h-4 w-10 shrink-0" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-4 w-4/5" />
                <Skeleton className="h-3 w-32" />
              </div>
              <Skeleton className="h-4 w-40 shrink-0 max-md:hidden" />
              <Skeleton className="h-4 w-36 shrink-0 max-md:hidden" />
              <Skeleton className="h-4 w-10 shrink-0 max-md:hidden" />
            </div>
          ))}
        </div>
        <div className="flex justify-between border-t px-4 py-2.5">
          <Skeleton className="h-7 w-36" />
          <Skeleton className="h-7 w-56" />
        </div>
      </div>
    </div>
  );
}
