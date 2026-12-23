// Text formats of the Scenario Builder: its scenario panel and the tool results of its
// chat. Each one gives the same result on the server and in the browser. Code only formats the numbers of
// the engine: it calculates nothing.
import type { ScenarioInputs } from "@grideye/shared";
import { plural } from "@/lib/format";

const ONE_DIGIT = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });
const WHOLE = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const THREE_DIGITS = new Intl.NumberFormat("en-GB", { maximumSignificantDigits: 3 });

/** `1,234.5` */
export function formatNumber(value: number): string {
  return ONE_DIGIT.format(value);
}

/** `EUR 44.8m`, `EUR 1.2bn`, `EUR 12,300`. The sign stays in front: `-EUR 2.1m`. */
export function formatEur(value: number): string {
  const size = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (size >= 1e9) return `${sign}EUR ${ONE_DIGIT.format(size / 1e9)}bn`;
  if (size >= 1e6) return `${sign}EUR ${ONE_DIGIT.format(size / 1e6)}m`;
  return `${sign}EUR ${WHOLE.format(size)}`;
}

/** A small value with a sign, for a price or a tariff change: `+20.4`, `-0.012`. */
export function formatSigned(value: number): string {
  const text = Math.abs(value) < 1 ? THREE_DIGITS.format(value) : ONE_DIGIT.format(value);
  return value > 0 ? `+${text}` : text;
}

/** `72 h`, `7 days`, `one year` */
export function formatDuration(hours: number): string {
  if (hours === 8760) return "one year";
  if (hours >= 48 && hours % 24 === 0) return `${WHOLE.format(hours / 24)} days`;
  return `${ONE_DIGIT.format(hours)} h`;
}

/** One sentence that says which GRIDEYE data went into the engine request. */
export function inputsSentence(inputs: ScenarioInputs): string {
  const parts: string[] = [];
  if (inputs.event) {
    const place =
      inputs.event.point === "sent"
        ? "with its place, so the engine looked at the grid near it"
        : inputs.event.point === "not_precise"
          ? "without its place, because its point is only the centre of an area or the seat of an authority"
          : "without a place, because it has none";
    parts.push(`the event "${inputs.event.heading}" (${place})`);
  }
  parts.push(
    inputs.loadCountries.length > 0
      ? `the stored load of ${joinList(inputs.loadCountries)}${
          inputs.loadAsOf
            ? ` (reference data, not live: stored values of ${inputs.loadAsOf.slice(0, 16).replace("T", " ")} UTC or later)`
            : ""
        }`
      : "no stored load (the model balances the load of each country to its own generation)",
  );
  return `Inputs from GRIDEYE: ${joinList(parts)}.`;
}

/** `a`, `a and b`, `a, b and c` */
export function joinList(items: string[]): string {
  if (items.length <= 1) return items[0] ?? "";
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** `2 lines` */
export function lineCount(count: number): string {
  return plural(count, "line", "lines");
}
