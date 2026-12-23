// The loading line of the scenario chat: a short label in muted text with a band that
// moves across it (`text-shimmer`, globals.css) while the chat thinks or the engine calculates. It is a
// live status, so a screen reader reads each new label once. With reduced motion the text is still.
import { cn } from "@/lib/utils";

export function Thinking({
  label,
  className,
  live = true,
}: {
  label: string;
  className?: string;
  /** False: not a live status (a line that waits before it shows, and that comes again often). */
  live?: boolean;
}) {
  return (
    <p
      role={live ? "status" : undefined}
      aria-hidden={live ? undefined : true}
      className={cn("text-shimmer w-fit text-[0.8125rem] leading-5 text-pretty", className)}
    >
      {label}…
    </p>
  );
}
