"use client";

import { Switch as SwitchPrimitive } from "@base-ui/react/switch";
import { cn } from "cn";

// The shadcn switch on Base UI, with the solid tokens of globals.css (no opacity on a colour, CLAUDE.md
// §10): a blue track when it is on, the strong border grey when it is off, as the layer switches of the
// map legend. The thumb moves in 150 ms with the strong ease-out; with reduced motion it jumps. Put it
// in a <label> with its name, so that a click on the name also changes it.
function Switch({ className, ...props }: SwitchPrimitive.Root.Props) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      className={cn(
        "inline-flex h-5 w-8 shrink-0 cursor-pointer items-center rounded-full p-0.5 transition-colors duration-150 ease-out-strong outline-none focus-visible:ring-3 focus-visible:ring-ring-soft data-checked:bg-primary data-disabled:cursor-not-allowed data-disabled:opacity-50 data-unchecked:bg-border-strong motion-reduce:transition-none",
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none block size-4 rounded-full bg-card transition-transform duration-150 ease-out-strong data-checked:translate-x-3 motion-reduce:transition-none"
      />
    </SwitchPrimitive.Root>
  );
}

export { Switch };
