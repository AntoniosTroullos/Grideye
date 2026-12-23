"use client";

import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox";
import { cn } from "cn";
import { CheckIcon, ChevronDownIcon, SearchIcon } from "lucide-react";

/**
 * The field that opens the list. The border gets darker on hover. It is blue while the list is
 * open and when the field has the keyboard focus.
 */
const comboboxTriggerClassName =
  "group/trigger flex w-fit items-center justify-between gap-1.5 rounded-lg border border-input bg-card py-2 pr-2 pl-2.5 text-sm whitespace-nowrap text-foreground transition-colors outline-none select-none hover:border-input-hover focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring-soft data-popup-open:border-ring disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-critical-subtle-hover data-placeholder:text-muted-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4";

/** The chevron of the field. It turns over while the list is open. */
const comboboxChevronClassName =
  "pointer-events-none size-4 text-muted-foreground transition-transform duration-200 ease-out-strong group-data-popup-open/trigger:rotate-180";

/**
 * The motion of the list. The list unfolds from the field in 200 ms: a clip opens downward
 * (upward when the list is above the field), with a fade. It folds back faster, in 150 ms. When
 * the list is open, the clip is 1rem larger than the list, so that it does not cut the shadow
 * (keep the shadow at `shadow-md` or smaller). With reduced motion, the list only fades.
 */
const comboboxMotionClassName =
  "[clip-path:inset(-1rem)] transition-[clip-path,opacity] duration-200 ease-out-strong data-ending-style:duration-150 motion-reduce:transition-opacity data-starting-style:opacity-0 data-ending-style:opacity-0 data-[side=bottom]:data-starting-style:[clip-path:inset(-1rem_-1rem_100%_-1rem)] data-[side=bottom]:data-ending-style:[clip-path:inset(-1rem_-1rem_100%_-1rem)] data-[side=top]:data-starting-style:[clip-path:inset(100%_-1rem_-1rem_-1rem)] data-[side=top]:data-ending-style:[clip-path:inset(100%_-1rem_-1rem_-1rem)]";

/**
 * A select with a search field in its list, as Select2: the field shows the value, and the
 * list opens below it with the search field at the top and the focus in it. Typing narrows
 * the list; the arrow keys, Enter and Escape work as in a select. Base UI clears the search
 * when the list closes.
 *
 * As in Select2, the first match is highlighted while the user types, so Enter selects it.
 *
 * The items can be flat or in groups. For groups, give `items` as `{ value, items }[]` and
 * render each group with `ComboboxGroup`, `ComboboxGroupLabel` and `ComboboxCollection`.
 * Base UI removes a group when none of its items agree with the search.
 */
function Combobox<Value, Multiple extends boolean | undefined = false, Item = Value>(
  props: ComboboxPrimitive.Root.Props<Value, Multiple, Item>,
) {
  return <ComboboxPrimitive.Root autoHighlight {...props} />;
}

function ComboboxTrigger({ className, children, ...props }: ComboboxPrimitive.Trigger.Props) {
  return (
    <ComboboxPrimitive.Trigger
      data-slot="combobox-trigger"
      className={cn(comboboxTriggerClassName, "h-8", className)}
      {...props}
    >
      {children}
      <ChevronDownIcon className={comboboxChevronClassName} />
    </ComboboxPrimitive.Trigger>
  );
}

/** The value in the field. The content is in one line, and is cut when it is too long. */
function ComboboxValue({
  className,
  ...props
}: ComboboxPrimitive.Value.Props & { className?: string }) {
  return (
    <span
      data-slot="combobox-value"
      className={cn("flex min-w-0 flex-1 items-center gap-1.5 truncate text-left", className)}
    >
      <ComboboxPrimitive.Value {...props} />
    </span>
  );
}

/**
 * The list that opens below the field. It is in a portal, at `z-50`, so that it shows above
 * the map and the floating panels.
 */
function ComboboxContent({
  className,
  children,
  side = "bottom",
  sideOffset = 4,
  align = "start",
  ...props
}: ComboboxPrimitive.Popup.Props &
  Pick<ComboboxPrimitive.Positioner.Props, "align" | "side" | "sideOffset">) {
  return (
    <ComboboxPrimitive.Portal>
      <ComboboxPrimitive.Positioner
        side={side}
        sideOffset={sideOffset}
        align={align}
        className="isolate z-50"
      >
        <ComboboxPrimitive.Popup
          data-slot="combobox-content"
          className={cn(
            "flex max-h-[min(22rem,var(--available-height))] w-(--anchor-width) min-w-36 flex-col overflow-hidden rounded-lg border border-border-strong bg-popover text-popover-foreground shadow-md outline-none",
            comboboxMotionClassName,
            className,
          )}
          {...props}
        >
          {children}
        </ComboboxPrimitive.Popup>
      </ComboboxPrimitive.Positioner>
    </ComboboxPrimitive.Portal>
  );
}

/**
 * The search field at the top of the list. It gets the focus when the list opens. Below the
 * `md` width, the text is 16 px: with a smaller text, Safari on iOS zooms the page into the
 * field.
 */
function ComboboxSearch({ className, ...props }: ComboboxPrimitive.Input.Props) {
  return (
    <div className="flex shrink-0 items-center gap-2 border-b border-border px-2.5">
      <SearchIcon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
      <ComboboxPrimitive.Input
        data-slot="combobox-search"
        className={cn(
          "h-9 w-full min-w-0 text-base text-foreground outline-none placeholder:text-muted-foreground md:text-sm",
          className,
        )}
        {...props}
      />
    </div>
  );
}

/** The text when no item agrees with the search. It shows only then. */
function ComboboxEmpty({ className, ...props }: ComboboxPrimitive.Empty.Props) {
  return (
    <ComboboxPrimitive.Empty
      data-slot="combobox-empty"
      className={cn("px-3 py-6 text-center text-sm text-muted-foreground empty:p-0", className)}
      {...props}
    />
  );
}

/**
 * The items. Give a function as the child: Base UI calls it for each item (or each group)
 * that agrees with the search.
 */
function ComboboxList({ className, ...props }: ComboboxPrimitive.List.Props) {
  return (
    <ComboboxPrimitive.List
      data-slot="combobox-list"
      className={cn(
        "min-h-0 flex-1 scroll-py-1 overflow-y-auto overscroll-contain p-1 empty:p-0",
        className,
      )}
      {...props}
    />
  );
}

/**
 * A group of items. Give the items of the group in `items`, and render them with
 * `ComboboxCollection`.
 */
function ComboboxGroup({ className, ...props }: ComboboxPrimitive.Group.Props) {
  return (
    <ComboboxPrimitive.Group
      data-slot="combobox-group"
      className={cn("not-first:mt-1", className)}
      {...props}
    />
  );
}

/** The name of a group, above its items. */
function ComboboxGroupLabel({ className, ...props }: ComboboxPrimitive.GroupLabel.Props) {
  return (
    <ComboboxPrimitive.GroupLabel
      data-slot="combobox-group-label"
      className={cn("px-2 pt-2 pb-1 text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  );
}

/** The items of one group. Give a function as the child, as in `ComboboxList`. */
const ComboboxCollection = ComboboxPrimitive.Collection;

/** One item. The highlighted item has a grey fill; the selected item has a blue check. */
function ComboboxItem({ className, children, ...props }: ComboboxPrimitive.Item.Props) {
  return (
    <ComboboxPrimitive.Item
      data-slot="combobox-item"
      className={cn(
        "relative flex w-full cursor-default items-center gap-2 rounded-md py-1.5 pr-8 pl-2 text-sm text-foreground outline-hidden select-none data-disabled:pointer-events-none data-disabled:opacity-50 data-highlighted:bg-muted data-selected:font-medium [&_svg]:pointer-events-none [&_svg]:shrink-0",
        className,
      )}
      {...props}
    >
      {children}
      <ComboboxPrimitive.ItemIndicator
        render={
          <span className="pointer-events-none absolute right-2 flex size-4 items-center justify-center text-primary" />
        }
      >
        <CheckIcon className="size-4" />
      </ComboboxPrimitive.ItemIndicator>
    </ComboboxPrimitive.Item>
  );
}

export {
  Combobox,
  ComboboxCollection,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxGroup,
  ComboboxGroupLabel,
  ComboboxItem,
  ComboboxList,
  ComboboxSearch,
  ComboboxTrigger,
  ComboboxValue,
};
