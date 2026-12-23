// The extreme-weather forecast `wx-forecast-v1` (docs/WEATHER_FORECAST.md): the API job `weather`
// makes it twice a day from the Open-Meteo ensembles and stores it in `weather_run` and `weather_item`.
// GET /api/weather/forecast gives the items of the newest run to the map. Every item is model output
// (`data_origin: "model"`): a forecast probability that the weather reaches a threshold, not a
// probability of damage to the grid.
import { z } from "zod";

export const WEATHER_FORECAST_VERSION = "wx-forecast-v1";

export const WEATHER_KINDS = [
  "storm",
  "icing",
  "cold",
  "heat",
  "wildfire",
  "snow",
  "rain",
  "river_flood",
] as const;
export const weatherKindSchema = z.enum(WEATHER_KINDS);
export type WeatherKind = z.infer<typeof weatherKindSchema>;

/** popup: SOP level Act or Emergency; map: Prepare; noise: Watch, or the ensembles disagree. */
export const WEATHER_SHOWS = ["popup", "map", "noise"] as const;
export type WeatherShow = (typeof WEATHER_SHOWS)[number];

/** confirmed needs an official warning (MeteoAlarm), which is off until its terms are checked. */
export const WEATHER_VALIDATIONS = ["confirmed", "reported", "unconfirmed", "disputed"] as const;
export type WeatherValidation = (typeof WEATHER_VALIDATIONS)[number];

/** The SOP part of an item: the level from the rules heatmap and the matching rule of the rulebook. */
export const weatherSopSchema = z.object({
  level: z.string().nullable().optional(),
  ruleId: z.string().nullable().optional(),
  rule: z.string().nullable().optional(),
  firstActions: z.array(z.string()),
});

export const weatherMapItemSchema = z.object({
  id: z.string(),
  kind: weatherKindSchema,
  label: z.string(),
  place: z.string(),
  country: z.string(),
  lat: z.number().min(-90).max(90),
  lon: z.number().min(-180).max(180),
  /** The UTC day of the worst forecast value (YYYY-MM-DD). */
  day: z.string(),
  /** Share of ensemble members over the threshold, in % (mean of the ensembles). */
  pct: z.number(),
  severePct: z.number().nullable().optional(),
  ics: z.number().nullable().optional(),
  unit: z.string().nullable().optional(),
  models: z.record(z.string(), z.object({ pct: z.number(), members: z.number() })),
  agree: z.boolean().nullable().optional(),
  validation: z.string().nullable().optional(),
  show: z.enum(WEATHER_SHOWS),
  noiseReason: z.string().nullable().optional(),
  sop: weatherSopSchema,
});
export type WeatherMapItem = z.infer<typeof weatherMapItemSchema>;

export const weatherMapResponseSchema = z.object({
  version: z.string().nullable(),
  /** When the run made the items. Null: no run has succeeded yet. */
  generatedAt: z.string().nullable(),
  /** ok; stale: the newest run is older than WEATHER_STALE_HOURS; not_run: no run yet. */
  status: z.enum(["ok", "stale", "not_run"]),
  dataOrigin: z.literal("model"),
  sources: z.array(z.string()),
  items: z.array(weatherMapItemSchema),
});
export type WeatherMapResponse = z.infer<typeof weatherMapResponseSchema>;

/** A run that is older than this is stale: two runs a day were missed and one more. */
export const WEATHER_STALE_HOURS = 36;
