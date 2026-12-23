// Text formats of a simulation on the live map: the same on the map, on the timeline and in the panel.
// Each number has its unit.

const whole = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const oneDecimal = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });

/** The number of `formatMw` with no unit: `1,230`, `38.8`. */
export function formatMwValue(value: number): string {
  return Math.abs(value) < 100 ? oneDecimal.format(value) : whole.format(value);
}

/** `1,230 MW`; one decimal below 100 MW (`38.8 MW`). */
export function formatMw(value: number): string {
  return `${formatMwValue(value)} MW`;
}

/** `+620 MW` or `−1,038 MW`: a change, with its sign. */
export function formatMwChange(value: number): string {
  const text = formatMw(Math.abs(value));
  return `${value < 0 ? "−" : "+"}${text}`;
}

/** `1,230 MWh` */
export function formatMwh(value: number): string {
  return `${whole.format(value)} MWh`;
}

/** `104 %` */
export function formatPct(value: number): string {
  return `${whole.format(value)} %`;
}

/** `EUR 106`, for a price for each MWh. */
export function formatEur(value: number): string {
  return `EUR ${Math.abs(value) < 100 ? oneDecimal.format(value) : whole.format(value)}`;
}

/** An amount in euros: `EUR 15.3 m`, `EUR 820,000`, `EUR 0`. */
export function formatEurAmount(value: number): string {
  const size = Math.abs(value);
  if (size >= 1_000_000_000) return `EUR ${oneDecimal.format(value / 1_000_000_000)} bn`;
  if (size >= 1_000_000) return `EUR ${oneDecimal.format(value / 1_000_000)} m`;
  return `EUR ${whole.format(value)}`;
}

export function formatCount(value: number): string {
  return whole.format(value);
}

/** `line` or `lines`. */
export function plural(count: number, word: string): string {
  return count === 1 ? word : `${word}s`;
}

const COUNTRIES: Record<string, string> = {
  BE: "Belgium",
  NL: "the Netherlands",
  DE: "Germany",
  FR: "France",
  LU: "Luxembourg",
  GB: "Great Britain",
  PL: "Poland",
  CZ: "the Czech Republic",
  AT: "Austria",
  CH: "Switzerland",
  DK: "Denmark",
};

/** A country code in words (BE → Belgium). An unknown code stays as it is. */
export function countryName(code: string): string {
  return COUNTRIES[code] ?? code;
}

/** The same, for the start of a sentence or a table row: "The Netherlands". */
export function countryTitle(code: string): string {
  const name = countryName(code);
  return name.charAt(0).toUpperCase() + name.slice(1);
}

const CONDITIONS: Record<string, string> = {
  normal: "Normal",
  low_wind: "Low wind",
  high_wind: "High wind",
  high_solar: "High solar output",
  high_demand: "High demand",
  low_demand: "Low demand",
};

export function conditionsLabel(value: string): string {
  return CONDITIONS[value] ?? value.replaceAll("_", " ");
}

/** `72 hours`, or `7 days (168 hours)` for whole days from 2 days. */
export function durationLabel(hours: number): string {
  const text = `${whole.format(hours)} ${plural(hours, "hour")}`;
  return hours >= 48 && hours % 24 === 0 ? `${hours / 24} days (${text})` : text;
}

const HOUR = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

/** `Thu 10 Dec, 18:00 UTC` */
export function formatHour(iso: string): string {
  return `${HOUR.format(new Date(iso))} UTC`;
}

/** Seconds as the frequency curve shows them: `8 s`, `45 s`, `5 min`. */
export function formatSeconds(seconds: number): string {
  if (seconds < 60) return `${whole.format(seconds)} s`;
  const minutes = seconds / 60;
  return `${Number.isInteger(minutes) ? minutes : oneDecimal.format(minutes)} min`;
}
