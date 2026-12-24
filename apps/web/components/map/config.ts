// The settings of the map.

/** The id of the map in `MapProvider`. */
export const MAP_ID = "gridMap";

/**
 * Central Europe: the area of the grid model (grid-osm-v1): BE, NL, LU, DE and the ring of FR, AT, CH,
 * CZ, PL and DK. Bounds: [west, south, east, north] in WGS 84. Also the view of a scenario with no place of
 * its own.
 */
export const CENTRAL_EUROPE_BOUNDS = [-1.0, 45.5, 19.0, 57.8] as const;

/**
 * The first view of the map: Europe from Portugal to Ukraine and from Crete to the North Cape. The grid layers (grid-layers-v4) also
 * have Iceland, at the edge of this view.
 */
export const EUROPE_BOUNDS = [-11.0, 34.5, 40.0, 71.0] as const;

/**
 * The basemap: the OpenFreeMap "positron" style (OpenMapTiles vector tiles, OpenStreetMap data).
 * It needs no API key. Its grey land and water keep the data layers and the palette readable.
 * The attribution control of the map shows the attribution of the style.
 */
export const BASEMAP_STYLE = "https://tiles.openfreemap.org/styles/positron";
