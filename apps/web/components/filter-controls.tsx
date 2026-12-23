// The controls of a filter bar above a list or a table (the event list, the fetched items): a switch
// for the main view and native selects for the filters. Native controls: the keyboard, the screen
// reader and the phone picker work with no extra code.
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface FilterSwitchOption<Value extends string> {
  value: Value;
  label: string;
  /** Shown as the tooltip of the option. */
  definition?: string;
}

/**
 * A segmented switch: one of a few options. Native radio buttons: the arrow keys move between them,
 * and a screen reader names the group.
 */
export function FilterSwitch<Value extends string>({
  name,
  label,
  options,
  value,
  onChange,
}: {
  /** The name of the radio group. Unique on the page. */
  name: string;
  /** The name of the group for a screen reader. */
  label: string;
  options: FilterSwitchOption<Value>[];
  value: Value;
  onChange: (value: Value) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex shrink-0 items-center rounded-lg bg-secondary p-0.5"
    >
      {options.map((option) => (
        <label
          key={option.value}
          title={option.definition}
          className="flex h-7 cursor-pointer items-center rounded-md px-3 text-[0.8125rem] font-medium whitespace-nowrap text-muted-foreground transition-[color,background-color,box-shadow,scale] duration-150 ease-out select-none hover:text-foreground active:scale-[0.97] has-checked:bg-card has-checked:text-foreground has-checked:shadow-xs has-focus-visible:ring-3 has-focus-visible:ring-ring-soft"
        >
          <input
            type="radio"
            name={name}
            className="sr-only"
            checked={value === option.value}
            onChange={() => onChange(option.value)}
          />
          {option.label}
        </label>
      ))}
    </div>
  );
}

/**
 * A native select that looks like a quiet button. It has a blue tint when a filter is set: the empty
 * value (`""`) is "no filter".
 */
export function FilterSelect({
  label,
  value,
  onChange,
  className,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={cn("relative min-w-0 flex-1 sm:w-[11.75rem] sm:flex-none", className)}>
      <select
        aria-label={label}
        data-active={value ? "" : undefined}
        className="h-8 w-full cursor-pointer appearance-none truncate rounded-lg border border-input bg-card pr-7 pl-2.5 text-[0.8125rem] text-foreground-soft outline-none transition-[border-color,box-shadow,background-color] duration-150 ease-out hover:border-input-hover focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring-soft data-active:border-primary-border data-active:bg-primary-subtle data-active:text-foreground"
        value={value}
        onChange={(change) => onChange(change.target.value)}
      >
        {children}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-muted-foreground"
      />
    </div>
  );
}
