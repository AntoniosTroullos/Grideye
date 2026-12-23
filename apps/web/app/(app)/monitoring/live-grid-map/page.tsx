// The live grid map. The root path `/`
// comes here (next.config.ts). This page is not in the route group `(pages)`, because the map fills
// the area below the top bar. The event list is on `/monitoring/events`.
// `?scenario=<runId>` opens and starts a stored engine scenario.
import type { Metadata } from "next";
import { Suspense } from "react";
import { MapShell } from "@/components/map/map-shell";
import { ScenarioFromUrl } from "@/components/map/scenario-from-url";

export const metadata: Metadata = { title: "Live Grid Map" };

export default function LiveGridMapPage() {
  return (
    <>
      <h1 className="sr-only">Map of the Elia Group area</h1>
      <MapShell />
      {/* The search params are request data: the hook is in Suspense (Next.js cacheComponents). */}
      <Suspense fallback={null}>
        <ScenarioFromUrl />
      </Suspense>
    </>
  );
}
