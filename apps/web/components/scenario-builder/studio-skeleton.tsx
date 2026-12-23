// The Scenario Builder while its page loads: the start (title and box in the centre) or a
// chat (lines of the log, the box at the bottom, the scenario column at the right), in the places of
// `scenario-studio.tsx`.
import { Skeleton } from "@/components/ui/skeleton";
import { STUDIO_CHAT_COLUMN, STUDIO_ROOT, STUDIO_ROW } from "./layout";

export function StudioSkeleton({ chat = false }: { chat?: boolean }) {
  if (chat) {
    return (
      <div className={STUDIO_ROOT} aria-busy="true">
        <span className="sr-only">The scenario chat loads.</span>
        <div className={STUDIO_ROW}>
          <div className={STUDIO_CHAT_COLUMN}>
            <div className="flex-1 space-y-4 pt-8 pb-6">
              <Skeleton className="ml-auto h-10 w-2/3 rounded-2xl" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
              <Skeleton className="h-4 w-2/5" />
            </div>
            <div className="sticky bottom-0 bg-background pt-2 pb-3 sm:pb-4">
              <Skeleton className="h-[3.125rem] w-full rounded-xl" />
            </div>
          </div>
          <div className="hidden w-(--panel-w) shrink-0 pt-8 @4xl:block">
            <Skeleton className="h-44 w-full rounded-xl" />
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className={STUDIO_ROOT} aria-busy="true">
      <span className="sr-only">The scenario builder loads.</span>
      <div className={STUDIO_ROW}>
        <div className={STUDIO_CHAT_COLUMN}>
          <div aria-hidden="true" className="flex-1" />
          <div className="relative">
            <h1 className="absolute inset-x-0 bottom-full mb-6 text-center text-[1.75rem] leading-tight font-semibold tracking-[-0.022em] text-balance">
              Create your own scenarios
            </h1>
            <Skeleton className="h-[3.125rem] w-full rounded-xl" />
          </div>
          <div aria-hidden="true" className="flex-[1.2]" />
        </div>
      </div>
    </div>
  );
}
