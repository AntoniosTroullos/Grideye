// Text of a simulation that wraps only where a reader expects it (`map-scenario-v4`): a number keeps
// its unit ("465 MW", "EUR 34.9 m"), a word with a hyphen stays whole (a rule version such as
// freq-timeline-v1, a voltage range such as 220-380), and an ISO time of the engine becomes the time
// format of the map. The panel and the timeline are narrow, so a break in the middle of a value or of a
// name is easy to see.
import { formatHour } from "./scenario-format";

const NBSP = " ";
const ISO_TIME = /\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z\b/g;
/** A number and the unit after it. */
const NUMBER_UNIT = /(\d)\s+(?=(?:MWh|MW|GW|Hz\/s|Hz|kV|km|min|bn|h|s|m)(?![\p{L}\d])|%)/gu;
const EUR_NUMBER = /\bEUR\s+(?=[\d+−-])/g;
/** A word with a hyphen between two letters or digits, with the punctuation around it. */
const HYPHEN_WORD = /(\S*[\p{L}\d]-[\p{L}\d]\S*)/u;

/** The text with no break between a number and its unit, and with the times of the map. */
export function tidyText(text: string): string {
  return text
    .replace(ISO_TIME, (iso) => formatHour(iso))
    .replace(NUMBER_UNIT, `$1${NBSP}`)
    .replace(EUR_NUMBER, `EUR${NBSP}`);
}

/** Text that breaks only between words. */
export function Prose({ text }: { text: string }) {
  // `split` with a group keeps the hyphenated words at the odd places.
  return tidyText(text)
    .split(HYPHEN_WORD)
    .map((part, i) =>
      i % 2 === 1 ? (
        <span key={i} className="whitespace-nowrap">
          {part}
        </span>
      ) : (
        part
      ),
    );
}
