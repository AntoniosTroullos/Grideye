// The geometry of the Scenario Builder page, for the page and its loading state. A plain
// module (no "use client"), so that the server page can use the same class names.
//
// The page is a container (`@container`). From a width of 56rem (`@4xl`) it has two columns: the chat at
// the left and the generated scenario at the right (`--panel-w`). The chat column has the same width at
// the start, when the box is alone in the centre, and in the chat: so the first message moves the box
// (translate only, FLIP) and never resizes it. Below 56rem the page has one column, and the scenario opens
// in a sheet from the bottom.

/** The page below the top bar (h-12). */
export const STUDIO_ROOT = "@container flex min-h-[calc(100dvh-3rem)] flex-col";

/**
 * The row of the columns. Its widest size holds the chat column (44rem), the gap and the panel, so the
 * chat column is never wider than 44rem. At the start it has only the chat column, in the centre.
 */
export const STUDIO_ROW =
  "mx-auto flex w-full flex-1 justify-center gap-x-(--gap) px-(--pad) [--gap:0rem] [--pad:1rem] [--panel-w:0rem] @xl:[--pad:1.5rem] @4xl:[--gap:2.5rem] @4xl:[--panel-w:21rem] @6xl:[--panel-w:23rem] max-w-[calc(44rem_+_var(--gap)_+_var(--panel-w)_+_2_*_var(--pad))]";

/** The chat column: the row without the gap and the panel, in the two states. */
export const STUDIO_CHAT_COLUMN =
  "flex w-[calc(100%_-_var(--gap)_-_var(--panel-w))] min-w-0 shrink-0 flex-col";
