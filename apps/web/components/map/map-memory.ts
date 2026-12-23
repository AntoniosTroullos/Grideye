// What the map keeps while a person is on another page.
// The home page does not keep one MapLibre map for all of the session: Next.js hides the page when a
// person opens another page (React <Activity>) and removes it after 3 other pages, and each time the
// map view mounts again with a new map (map-shell.tsx). This object holds the camera between those
// maps, so the map shows the same place when the person comes back. It lives as long as the browser
// tab, as the simulation state does (simulation-context.tsx).
import type { Map as MaplibreMap, PaddingOptions } from "maplibre-gl";

export interface SavedView {
  center: [number, number];
  zoom: number;
  padding: PaddingOptions;
}

export const mapMemory: {
  /** The last view of the map, or null before the first map. */
  view: SavedView | null;
  /** The `seq` of the last camera target that a map applied: a new map does not fly to it again. */
  appliedCameraSeq: number;
} = { view: null, appliedCameraSeq: 0 };

/** Keeps the view of the map. Call it at the end of each move. */
export function rememberView(map: MaplibreMap): void {
  const { lng, lat } = map.getCenter();
  mapMemory.view = { center: [lng, lat], zoom: map.getZoom(), padding: map.getPadding() };
}
