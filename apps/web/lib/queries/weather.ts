// Query options of the extreme-weather forecast of the map (wx-forecast-v1, docs/WEATHER_FORECAST.md).
// The API makes the forecast twice a day and stores it in Postgres; GET /api/weather/forecast gives
// the items of the newest run. The server drops the days before today; the client drops them again,
// because a tab can stay open past midnight.
import {
  WEATHER_KINDS,
  type WeatherKind,
  type WeatherMapItem,
  type WeatherMapResponse,
  weatherMapResponseSchema,
} from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

export { WEATHER_KINDS };
export type WeatherItem = WeatherMapItem;
export type { WeatherKind };
export type WeatherForecast = WeatherMapResponse;

async function fetchWeather(signal: AbortSignal): Promise<WeatherForecast> {
  const response = await fetch("/api/weather/forecast", { signal });
  if (!response.ok) throw new Error(`The weather forecast answered HTTP ${response.status}.`);
  const data = weatherMapResponseSchema.parse(await response.json());
  const today = new Date().toISOString().slice(0, 10);
  return { ...data, items: data.items.filter((item) => item.day >= today) };
}

export const weatherQueries = {
  /** The forecast items for the map. A run comes twice a day, so it asks again each 30 minutes. */
  map: () =>
    queryOptions({
      queryKey: queryKeys.weather.map(),
      queryFn: ({ signal }) => fetchWeather(signal),
      staleTime: 10 * 60_000,
      refetchInterval: 30 * 60_000,
    }),
};
