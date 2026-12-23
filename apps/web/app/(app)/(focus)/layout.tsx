// The frame of the pages that use the whole area below the top bar (the route group `(focus)` does not
// change the URL): no page width and no padding, because the page sets its own column. The
// Scenario Builder is here (user request, 2026-12-10): a full-page chat with the text box at the bottom.
import type { ReactNode } from "react";

export default function FocusLayout({ children }: { children: ReactNode }) {
  return <div className="flex flex-1 flex-col bg-background">{children}</div>;
}
