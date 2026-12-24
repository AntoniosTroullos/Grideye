// The settings of the map.

/** The id of the map in `MapProvider`. */
export const MAP_ID = "gridMap";

/**
 * Belgium (Elia control area) bounds: [west, south, east, north] in WGS 84.
 * Default dashboard view showing Elia's Belgian 220-380 kV transmission infrastructure.
 */
export const BELGIUM_BOUNDS = [2.45, 49.45, 6.45, 51.55] as const;

/**
 * Full Elia Group area (Belgium + 50Hertz control area in north-east Germany).
 */
export const ELIA_GROUP_BOUNDS = [2.3, 49.4, 15.1, 55.0] as const;

/**
 * Central Europe: the area of the grid model (grid-osm-v1): BE, NL, LU, DE and the ring of FR, AT, CH,
 * CZ, PL and DK.
 */
export const CENTRAL_EUROPE_BOUNDS = [-1.0, 45.5, 19.0, 57.8] as const;

/**
 * Europe from Portugal to Ukraine and from Crete to the North Cape. The grid layers (grid-layers-v4) also
 * have Iceland, at the edge of this view.
 */
export const EUROPE_BOUNDS = [-11.0, 34.5, 40.0, 71.0] as const;

/**
 * The basemap: the OpenFreeMap "positron" style (OpenMapTiles vector tiles, OpenStreetMap data).
 * It needs no API key. Its grey land and water keep the data layers and the palette readable.
 * The attribution control of the map shows the attribution of the style.
 */
export const BASEMAP_STYLE = "https://tiles.openfreemap.org/styles/positron";
