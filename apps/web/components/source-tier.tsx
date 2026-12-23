// The reliability tier of a source. The tier belongs to the source that gave the article.
// An outlet that GDELT found has tier 3: nobody rated the outlet itself.
import { cn } from "@/lib/utils";

export const SOURCE_TIER: Record<number, { label: string; definition: string }> = {
  1: { label: "official", definition: "An official source: a regulator, a TSO or an EU body." },
  2: { label: "media", definition: "Established media and trade press." },
  3: { label: "not rated", definition: "An aggregator, or an outlet that nobody rated." },
};

export function SourceTierTag({ tier, className }: { tier: number; className?: string }) {
  const item = SOURCE_TIER[tier];
  return (
    <span
      title={`Reliability tier ${tier}: ${item?.definition ?? "unknown."}`}
      className={cn(
        "inline-flex h-4.5 items-center rounded-sm border px-1 font-mono text-[0.65rem] leading-none font-medium tracking-wide",
        // The tag is on white and on the grey sources panel: the borders are greys that show on both.
        tier === 1
          ? "border-muted-foreground text-foreground"
          : "border-border-strong text-muted-foreground",
        className,
      )}
    >
      T{tier}
      <span className="sr-only"> ({item?.label ?? "unknown"})</span>
    </span>
  );
}
