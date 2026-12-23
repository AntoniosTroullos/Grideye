import "server-only";
// Hourly weather forecast for the zones of the PyPSA zonal model (weather-drive-v2, docs/LIVE_SIMULATION.md).
// v2 (user decision, 2026-12-10): the cloud cover and the point of each zone go to the engine, because
// the solar output is the clear-sky output of the hour x (1 - 0.75 x C^3) with the cloud cover C.
// Open-Meteo forecast API: one request for the four zone points, UTC hours from the current hour on.
// Open-Meteo's free tier is for non-commercial use; a failed call gives null, and the
// engine then uses its typical profiles.
import type { WeatherForecast } from "@grideye/engine-client";
import { z } from "zod";

/** A point for each zone: the same points as the zonal model of the GridEye app of GRIDEYE. */
const ZONE_POINTS = [
  { zone: "BE", lat: 50.64, lon: 4.67 },
  { zone: "DE", lat: 51.1, lon: 10.4 },
  { zone: "NL", lat: 52.2, lon: 5.5 },
  { zone: "FR", lat: 46.6, lon: 2.4 },
] as const;

const FORECAST_URL = "https://api.open-meteo.com/v1/forecast";
const TIMEOUT_MS = 8_000;

const hourlySchema = z.object({
  hourly: z.object({
    time: z.array(z.string()),
    temperature_2m: z.array(z.number().nullable()),
    wind_speed_100m: z.array(z.number().nullable()),
    shortwave_radiation: z.array(z.number().nullable()),
    cloud_cover: z.array(z.number().nullable()),
  }),
});

/** A gap in a series takes the value before it (or 0 at the start). */
function filled(values: (number | null)[]): number[] {
  let last = 0;
  return values.map((value) => {
    if (value !== null && Number.isFinite(value)) last = value;
    return last;
  });
}

/** The forecast for `hours` hours from the start of the current UTC hour. Null when it fails. */
export async function zoneForecast(hours: number): Promise<WeatherForecast | null> {
  const start = new Date();
  start.setUTCMinutes(0, 0, 0);
  const params = new URLSearchParams({
    latitude: ZONE_POINTS.map((p) => p.lat).join(","),
    longitude: ZONE_POINTS.map((p) => p.lon).join(","),
    hourly: "temperature_2m,wind_speed_100m,shortwave_radiation,cloud_cover",
    wind_speed_unit: "ms",
    timezone: "UTC",
    forecast_days: String(Math.min(16, Math.ceil(hours / 24) + 1)),
  });
  try {
    const response = await fetch(`${FORECAST_URL}?${params.toString()}`, {
      headers: { "user-agent": "GRIDEYE scenario engine (hackathon prototype)" },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!response.ok) return null;
    const json: unknown = await response.json();
    const list = z.array(hourlySchema).safeParse(Array.isArray(json) ? json : [json]);
    if (!list.success || list.data.length !== ZONE_POINTS.length) return null;
    const first = `${start.toISOString().slice(0, 13)}:00`;
    const zones = list.data.map((item, index) => {
      const at = Math.max(0, item.hourly.time.indexOf(first));
      const take = (values: (number | null)[]) => filled(values).slice(at, at + hours);
      return {
        zone: ZONE_POINTS[index]!.zone,
        temperature_c: take(item.hourly.temperature_2m),
        wind_speed_100m_ms: take(item.hourly.wind_speed_100m),
        shortwave_radiation_wm2: take(item.hourly.shortwave_radiation),
        // Total cloud cover in % (0 clear, 100 overcast), and the point of the forecast.
        cloud_cover_pct: take(item.hourly.cloud_cover),
        latitude: ZONE_POINTS[index]!.lat,
        longitude: ZONE_POINTS[index]!.lon,
      };
    });
    if (zones.some((zone) => zone.temperature_c.length === 0)) return null;
    return {
      start: start.toISOString(),
      source: `Open-Meteo forecast (best match), fetched ${start.toISOString().slice(0, 13)}:00Z`,
      zones,
    };
  } catch {
    return null;
  }
}
