// The frame of the pages that are not the map (the route group `(pages)` does not change the URL): the
// page width and the padding. The live grid map (`app/monitoring/live-grid-map/page.tsx`) fills the
// area below the top bar, so it is not in this group. The demo footer is removed (user request,
// 2026-12-11).
import type { ReactNode } from "react";

export default function PagesLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col bg-background">
      <div className="mx-auto w-full max-w-7xl flex-1 px-4 py-5 sm:px-6 sm:py-6">{children}</div>
    </div>
  );
}
