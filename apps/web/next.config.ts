import type { NextConfig } from "next";

// The pages are under the path of their sidebar section (/monitoring, /operations, /administration),
// and the top bar makes its breadcrumb from the path. A section path, the root path and the old page
// paths (before 2026-12-10) go to a page. Temporary (307), so that browsers do not keep them.
const PAGE_REDIRECTS: [source: string, destination: string][] = [
  ["/", "/monitoring/live-grid-map"],
  ["/monitoring", "/monitoring/live-grid-map"],
  ["/operations", "/operations/scenarios"],
  ["/signals", "/monitoring/signals"],
  ["/events", "/monitoring/events"],
  // The Grid Balancer page is removed (user request, 2026-12-10). The numbers of a scenario are in the
  // scenario panel of the live map, so its paths go there.
  ["/balancer", "/monitoring/live-grid-map"],
  ["/operations/grid-balancer", "/monitoring/live-grid-map"],
  ["/scenarios", "/operations/scenarios"],
  ["/scenario-builder", "/operations/scenarios"],
  // The Scenario Builder had this path until it took the path of the old Scenarios page (2026-12-10).
  // `:path*` also matches the path with no part after it, so a chat link (`/<id>`) keeps its chat.
  ["/operations/scenario-builder/:path*", "/operations/scenarios/:path*"],
  // The section Administration goes to its Settings page (user request, 2026-12-11). The Media Sources
  // page is removed (user request, 2026-12-10): its path goes to the live map.
  ["/administration", "/administration/settings"],
  ["/administration/media-sources", "/monitoring/live-grid-map"],
  ["/sources", "/monitoring/live-grid-map"],
  // The paths of the app before December 2026: old links and links in sent alerts still open a page.
  ["/map", "/monitoring/live-grid-map"],
  ["/market", "/monitoring/signals"],
  ["/live-grid", "/monitoring/live-grid-map"],
  ["/infrastructure", "/monitoring/live-grid-map"],
  ["/forecast", "/monitoring/live-grid-map"],
  ["/events/:id", "/monitoring/events"],
  ["/alerts", "/monitoring/events"],
  ["/event-alerts", "/monitoring/events"],
  ["/demonstrations", "/monitoring/events"],
  ["/threat-brief", "/monitoring/events"],
  ["/cases", "/monitoring/events"],
  ["/reports", "/operations/scenarios"],
  ["/what-if", "/operations/scenarios"],
  ["/bot", "/administration/settings"],
  ["/settings", "/administration/settings"],
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // A minimal server in .next/standalone for the Docker image (docs: next-config-js/output.md). The
  // Dockerfile sets NEXT_OUTPUT; the Vercel build does not.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // The API route of the outages reads this layer from the disk.
  outputFileTracingIncludes: { "/api/outages/map": ["./public/grid/plants.geojson"] },
  // The query (for example `?event=<id>`) goes with the redirect (docs: next-config-js/redirects.md).
  redirects() {
    return Promise.resolve(
      PAGE_REDIRECTS.map(([source, destination]) => ({ source, destination, permanent: false })),
    );
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
