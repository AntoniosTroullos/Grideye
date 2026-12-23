// The weather hazards on the live map (GET /v1/ui/weather): a rule-based chance from the public
// Open-Meteo forecast, not an observation.
import "server-only";
import { type WeatherMapResponse, weatherMapResponseSchema } from "@grideye/shared";
import { readUi } from "./api";

export function getWeatherForecast(): Promise<WeatherMapResponse> {
  return readUi("weather", weatherMapResponseSchema);
}
