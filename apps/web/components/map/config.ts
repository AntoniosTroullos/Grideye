// The settings of the map.

/** The id of the map in `MapProvider`. */
export const MAP_ID = "gridMap";

/**
 * Belgium: bounds: [west, south, east, north] in WGS 84.
 * The view of a scenario with no place of its own.
 */
export const BELGIUM_BOUNDS = [2.45, 49.45, 6.45, 51.55] as const;

/**
 * From Belgium to eastern Germany: the view of a scenario with a wide reach.
 */
export const WIDE_BOUNDS = [2.3, 49.4, 15.1, 55.0] as const;

/**
 * Central Europe: the area of the grid model (grid-osm-v1): BE, NL, LU, DE and the ring of FR, AT, CH,
 * CZ, PL and DK.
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
