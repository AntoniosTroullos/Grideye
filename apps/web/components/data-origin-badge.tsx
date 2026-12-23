// Each record shows where its data comes from: model output and synthetic data must
// never look like real data. So live data is blue, reference data is neutral, and model output and
// synthetic data have the model colour of the palette (violet), with a tint behind the text.
// Synthetic data also has a dashed border.
import type { DataOrigin } from "@grideye/shared";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

export const ORIGINS: Record<DataOrigin, { label: string; definition: string; className: string }> =
  {
    live: {
      label: "live",
      definition: "Live data: collected from a public source.",
      className: "border-primary-border text-primary",
    },
    reference: {
      label: "reference",
      definition: "Reference data: a published data set, loaded one time.",
      className: "border-border text-muted-foreground",
    },
    model: {
      label: "model",
      definition: "Model output: calculated by GRIDEYE. It is not a measured value.",
      className: "border-model-border bg-model-subtle text-model",
    },
    synthetic: {
      label: "synthetic",
      definition: "Synthetic data: made for a test or a demonstration. It is not real.",
      className: "border-dashed border-model bg-model-subtle text-model",
    },
  };

export function DataOriginBadge({ origin, className }: { origin: DataOrigin; className?: string }) {
  const item = ORIGINS[origin];
  return (
    <Badge
      variant="outline"
      title={item.definition}
      className={cn(
        "h-5.5 rounded-md px-1.5 font-mono text-[0.66rem] font-medium tracking-[0.08em] uppercase",
        item.className,
        className,
      )}
    >
      <span className="sr-only">Data origin: </span>
      {item.label}
    </Badge>
  );
}
