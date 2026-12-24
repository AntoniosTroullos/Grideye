"use client";

// The column at the right of the scenario chat (user request 2026-12-10; the right column
// of a the chat project page is the reference). At the top, the generated scenario: its title, its main
// result, the button "Run in map", which plays the stored run on the live grid map (the pipeline of
//, and the PDF report of the run (report-button.tsx). Below it, one row for each part
// of the details: inputs, grid impact, cost for Elia, market model, actions, assumptions and limits.
// Each row opens its own dialog (user request, 2026-12-10), so the column keeps its height and the
// scenario stays in view: the column does not scroll. The chat does not show the details. Each number
// is model output of the engine; the note under the chat box says so (the tag "Model output of the
// GRIDEYE engine..." of the column and the dialogs is removed, user request of 2026-12-10).
import type { Assumption, LoadFlowResult, ScenarioRunResponse } from "@grideye/engine-client";
import type { ScenarioInputRow } from "@grideye/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChartLine,
  ChevronRight,
  Coins,
  ListChecks,
  type LucideIcon,
  Play,
  SlidersHorizontal,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { Actions, CostItems, Fact } from "@/components/scenarios/scenario-result";
import {
  formatDuration,
  formatEur,
  formatNumber,
  formatSigned,
  inputsSentence,
  lineCount,
} from "@/components/scenarios/scenario-text";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { countWord, formatCountry, plural } from "@/lib/format";
import {
  type ScenarioRunAnswer,
  scenarioApi,
  scenarioQueries,
  type ZonalRunAnswer,
} from "@/lib/queries/scenarios";
import { cn } from "@/lib/utils";
import { ReportButton } from "./report-button";
import { Thinking } from "./thinking";

/** The generated scenario of the conversation: the newest version that the engine calculated. */
export interface GeneratedScenario {
  answer: ScenarioRunAnswer;
  version: number;
  /** The engine's rows of the spec, each with its source. */
  inputs: ScenarioInputRow[];
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The engine's headline starts with the title of the scenario. The title is above it, so cut it. */
function summaryOf(result: ScenarioRunResponse): string {
  const prefix = `${result.title}: `;
  const text = result.headline.startsWith(prefix)
    ? result.headline.slice(prefix.length)
    : result.headline;
  return capital(text);
}

/** The engine names a line by its two ends, `A - B`: an en dash reads better. */
const branchName = (name: string) => name.replaceAll(" - ", " – ");

const lineName = (line: { name: string; kv: number | null }) =>
  line.kv ? `${branchName(line.name)} (${line.kv} kV)` : branchName(line.name);

/** The live map draws a result with a load flow or with new sites. */
const onTheMap = (result: ScenarioRunResponse) =>
  result.load_flow !== null || result.sites.length > 0;

// ─── The generated scenario ─────────────────────────────────────────────────────────────────────

function ScenarioCard({
  scenario,
  number,
  calculating,
  working,
}: {
  scenario: GeneratedScenario | null;
  /** Its number in the chat. Null: the chat has only one scenario, or none. */
  number: number | null;
  /** A create or an update call runs in the engine now. */
  calculating: "create" | "update" | null;
  /** An answer comes in now. */
  working: boolean;
}) {
  if (!scenario) {
    return (
      <section
        aria-label="Generated scenario"
        aria-busy={working}
        className="rounded-xl border bg-card p-5"
      >
        <p className="text-xs leading-5 font-medium text-muted-foreground">Generated scenario</p>
        {working ? (
          <>
            <Skeleton className="mt-2 h-5 w-4/5" />
            <Skeleton className="mt-2 h-4 w-3/5" />
            <Thinking
              className="mt-4"
              label={
                calculating ? "The engine calculates the scenario" : "The engine drafts the scenario"
              }
            />
          </>
        ) : (
          <p className="mt-1.5 text-sm leading-6 text-pretty text-foreground-soft">
            No scenario yet. Describe a what-if on the grid, and the rules draft one for the engine to
            calculate.
          </p>
        )}
      </section>
    );
  }

  const { answer, version } = scenario;
  const { result } = answer;
  const mappable = onTheMap(result);
  return (
    <section
      aria-label="Generated scenario"
      aria-busy={calculating !== null}
      className="rounded-xl border bg-card p-5"
    >
      {/* A new version comes in with a short fade, so the change of the card is visible. */}
      <div
        key={answer.runId}
        className="transition-[opacity,translate] duration-200 ease-out-strong starting:translate-y-1 starting:opacity-0 motion-reduce:starting:translate-y-0"
      >
        <p className="text-xs leading-5 font-medium text-muted-foreground">
          {number === null ? "Generated scenario" : `Scenario ${number}`}
          {version > 1 ? (
            <>
              <span aria-hidden="true"> · </span>version {version}
            </>
          ) : null}
        </p>
        <h2 className="mt-1 text-base leading-6 font-semibold tracking-[-0.011em] text-balance">
          {result.title}
        </h2>
        <p className="mt-1.5 text-sm leading-6 text-pretty text-foreground-soft">
          {summaryOf(result)}
        </p>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        {mappable && calculating === null ? (
          <Link
            href={`/monitoring/live-grid-map?scenario=${answer.runId}`}
            className={buttonVariants({ size: "lg" })}
          >
            <Play data-icon="inline-start" aria-hidden="true" />
            Run in map
          </Link>
        ) : (
          <Button type="button" size="lg" disabled>
            <Play data-icon="inline-start" aria-hidden="true" />
            Run in map
          </Button>
        )}
        {/* The PDF report of this version: made once, then stored for the run. */}
        <ReportButton key={answer.runId} runId={answer.runId} disabled={calculating !== null} />
        {calculating ? (
          <Thinking
            label={
              calculating === "update"
                ? `Calculating version ${version + 1}`
                : "Calculating a new scenario"
            }
          />
        ) : null}
      </div>
      {!mappable ? (
        <p className="mt-2 text-[0.8125rem] leading-5 text-pretty text-muted-foreground">
          The live map shows a scenario with a load flow or with new sites. This one has neither.
        </p>
      ) : null}
    </section>
  );
}

// ─── The sections ───────────────────────────────────────────────────────────────────────────────

/** The rows come in one after the other when the first scenario arrives (once in a chat). */
const ROW_STAGGER_MS = 40;

/**
 * One part of the details: a row with an icon, a name and a short value, which opens its own dialog.
 * `version` keys the value: a new version fades it in, so the person sees which values changed. An open
 * dialog stays open across versions, and its content changes to the new version. `scenarioName` (the
 * title and the version) is under the title of the dialog, so the dialog says which scenario it shows.
 */
function Section({
  icon: Icon,
  title,
  meta,
  index,
  version,
  scenarioName,
  wide = false,
  children,
}: {
  icon: LucideIcon;
  title: string;
  meta: string;
  index: number;
  version: string;
  scenarioName: string;
  /** A wider dialog, for a table or for long names. */
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <Dialog>
      <div
        className="border-b transition-[opacity,translate] duration-200 ease-out-strong starting:translate-y-1 starting:opacity-0 motion-reduce:starting:translate-y-0"
        style={{ transitionDelay: `${index * ROW_STAGGER_MS}ms` }}
      >
        <DialogTrigger className="group flex w-full cursor-pointer items-center gap-3 rounded-md py-2.5 text-left outline-none transition-colors duration-150 focus-visible:ring-3 focus-visible:ring-ring-soft">
          <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1 text-sm leading-5 font-medium">{title}</span>
          <span
            key={version}
            className="shrink-0 text-[0.8125rem] leading-5 text-muted-foreground transition-[color,opacity] duration-200 ease-out-strong group-hover:text-foreground starting:opacity-0"
          >
            {meta}
          </span>
          <ChevronRight
            aria-hidden="true"
            className="size-4 shrink-0 text-muted-foreground transition-[color,translate] duration-150 ease-out-strong group-hover:translate-x-0.5 group-hover:text-foreground motion-reduce:transition-colors motion-reduce:group-hover:translate-x-0"
          />
        </DialogTrigger>
      </div>
      <DialogContent className={cn("gap-0 overflow-hidden p-0", wide ? "max-w-2xl" : "max-w-xl")}>
        <div className="border-b py-4 pr-12 pl-5">
          <DialogTitle className="flex items-center gap-2 text-[0.9375rem] leading-6 font-semibold">
            <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            {title}
          </DialogTitle>
          <DialogDescription className="mt-0.5 text-[0.8125rem] leading-5 text-pretty">
            {scenarioName}
          </DialogDescription>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-5 [scrollbar-width:thin]">
          {children}
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ─── The content of the dialogs ─────────────────────────────────────────────────────────────────
// Human readable first (user review, 2026-12-10): each dialog starts with the answer in one sentence or
// in a few facts, then the parts under their own headings. A fact is a row with its name at the left and
// its value at the right, with a hairline between rows (the `Fact` of an event). A list of values is a
// list, never a line joined with semicolons. Numbers that the eye compares are in a table, with the
// numbers at the right in tabular figures. Engine keys and codes are shown in words: `BE` is Belgium,
// `line_rating_380_kv` is "Line rating 380 kV". Code only formats the numbers of the engine.

/** A part of a dialog under its own heading. */
function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-2 text-[0.8125rem] leading-5 font-semibold">{title}</h3>
      {children}
    </section>
  );
}

/** Facts as rows with a hairline between them: the name at the left, the value at the right. */
const FACTS = "divide-y *:py-2 *:first:pt-0 *:last:pb-0";

/** A short muted text: what a number means, or where it comes from. */
const NOTE = "text-[0.8125rem] leading-5 text-pretty text-muted-foreground";

// Tables of numbers: names at the left, numbers at the right, in tabular figures.
const TABLE = "w-full text-[0.8125rem] leading-5 tabular-nums";
const TH = "py-1.5 pr-4 text-left align-bottom font-normal text-muted-foreground last:pr-0";
const TH_NUMBER = "py-1.5 pr-4 text-right align-bottom font-normal text-muted-foreground last:pr-0";
const TD = "py-1.5 pr-4 text-left align-top font-normal text-pretty last:pr-0";
const TD_NUMBER = "py-1.5 pr-4 text-right align-top whitespace-nowrap last:pr-0";
const ROW = "border-b last:border-b-0";

/** The source of a value, under the value. */
function SourceLine({ children }: { children: ReactNode }) {
  return <span className="block text-[0.8125rem] leading-5 text-muted-foreground">{children}</span>;
}

function List({ items }: { items: string[] }) {
  return (
    <ul className="space-y-0.5">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

/** The same name once, with its count: parallel circuits have the same name in the grid model. */
function counted(names: string[]): string[] {
  const counts = new Map<string, number>();
  for (const name of names) counts.set(name, (counts.get(name) ?? 0) + 1);
  return [...counts].map(([name, count]) => (count > 1 ? `${name} × ${count}` : name));
}

function inputValue(row: ScenarioInputRow): string {
  if (row.value === null || row.value === "") return "Not set";
  const value =
    typeof row.value === "number"
      ? formatNumber(row.value)
      : row.key === "country"
        ? formatCountry(row.value)
        : capital(row.value);
  return row.unit ? `${value} ${row.unit}` : value;
}

function Inputs({ rows }: { rows: ScenarioInputRow[] }) {
  if (rows.length === 0) {
    return <p className="text-sm leading-6 text-foreground-soft">The engine gave no input rows.</p>;
  }
  return (
    <div className="space-y-4">
      <p className="text-sm leading-6 text-pretty text-foreground-soft">
        The values that the engine calculated with. Under each value: where it comes from.
      </p>
      <dl className={FACTS}>
        {rows.map((row, index) => (
          <Fact key={`${row.key}-${index}`} label={row.label}>
            {inputValue(row)}
            <SourceLine>{capital(row.source)}</SourceLine>
          </Fact>
        ))}
      </dl>
    </div>
  );
}

/** Lines with their loading in the baseline and in the scenario: `before` and `after` are formatted. */
function LineTable({
  rows,
}: {
  rows: { id: number; name: string; kv: number | null; before: string; after: string }[];
}) {
  return (
    <div className="overflow-x-auto">
      <table className={TABLE}>
        <thead>
          <tr className="border-b">
            <th scope="col" className={TH}>
              Line
            </th>
            <th scope="col" className={TH_NUMBER}>
              kV
            </th>
            <th scope="col" className={TH_NUMBER}>
              Baseline
            </th>
            <th scope="col" className={TH_NUMBER}>
              Scenario
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className={ROW}>
              <th scope="row" className={TD}>
                {branchName(row.name)}
              </th>
              <td className={cn(TD_NUMBER, "text-foreground-soft")}>{row.kv ?? "–"}</td>
              <td className={cn(TD_NUMBER, "text-foreground-soft")}>{row.before}</td>
              <td className={cn(TD_NUMBER, "font-medium")}>{row.after}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const percent = (value: number) => `${formatNumber(value)}%`;

function GridImpact({ result }: { result: ScenarioRunResponse }) {
  const { outputs } = result;
  const lines = outputs.overloaded_lines.value;
  const price = outputs.price_change_eur_mwh.value;
  const flow: LoadFlowResult | null = result.load_flow;
  const takenOut =
    flow !== null &&
    flow.open_branches.length +
      flow.derated_lines.length +
      flow.lost_substations.length +
      flow.lost_plants.length >
      0;
  return (
    <div className="space-y-6">
      <dl className={FACTS}>
        {lines != null ? (
          <Fact label="New overloads">
            {lines.length === 0
              ? "None. No line is newly overloaded."
              : `${capital(lineCount(lines.length))}, in the table below.`}
          </Fact>
        ) : null}
        {outputs.unserved_mwh.value !== null ? (
          <Fact label="Unserved energy">
            {outputs.unserved_mwh.value === 0
              ? "None. The modelled grid supplies all demand."
              : `${formatNumber(outputs.unserved_mwh.value)} MWh over ${formatDuration(result.spec.duration_hours ?? 24)}`}
          </Fact>
        ) : null}
        {price != null ? (
          <Fact label="Day-ahead price">
            <List
              items={Object.entries(price).map(
                ([zone, value]) => `${formatCountry(zone)}: ${formatSigned(value)} EUR/MWh`,
              )}
            />
            {outputs.price_change_eur_mwh.formula ? (
              <SourceLine>{outputs.price_change_eur_mwh.formula}</SourceLine>
            ) : null}
          </Fact>
        ) : null}
        {outputs.tariff_eur_mwh.value !== null ? (
          <Fact label="Tariff effect">
            {formatSigned(outputs.tariff_eur_mwh.value)} EUR/MWh on the Belgian transmission tariffs
          </Fact>
        ) : null}
        {result.sites.length > 0 ? (
          <Fact label="New loads">
            <List
              items={result.sites.map(
                (site) =>
                  `${site.name}: ${formatNumber(site.drawn_mw)} MW at ${site.substation} (${site.kv} kV)`,
              )}
            />
          </Fact>
        ) : null}
        {flow?.generation_trip ? (
          <Fact label="Generation trip">
            {formatNumber(flow.generation_trip.mw)} MW in{" "}
            {formatCountry(flow.generation_trip.country)}
          </Fact>
        ) : null}
        {flow?.interconnector_outage ? (
          <Fact label="Interconnector">
            {branchName(flow.interconnector_outage.name)}:{" "}
            {flow.interconnector_outage.kind === "HVDC"
              ? `${formatNumber(flow.interconnector_outage.lost_import_mw)} MW of import lost at ${flow.interconnector_outage.landing_substation ?? "its landing point"}, replaced by ${formatNumber(flow.interconnector_outage.replaced_in_country_mw)} MW in ${formatCountry(flow.interconnector_outage.countries[0] ?? "")} and ${formatNumber(flow.interconnector_outage.replaced_from_abroad_mw)} MW from abroad`
              : `${formatNumber(flow.interconnector_outage.opened_lines)} border lines open, ${formatNumber(Math.abs(flow.interconnector_outage.lost_import_mw))} MW of border flow rerouted`}
          </Fact>
        ) : null}
        {flow?.unserved_range ? (
          <Fact label="Unserved load range">
            {formatNumber(flow.unserved_range.low_mw)} MW with backfeed to{" "}
            {formatNumber(flow.unserved_range.high_mw)} MW without (
            {formatNumber(flow.unserved_range.low_mwh)} to{" "}
            {formatNumber(flow.unserved_range.high_mwh)} MWh)
          </Fact>
        ) : null}
        {flow?.frequency ? (
          <Fact label="Frequency">
            Lowest {flow.frequency.nadir_hz.toFixed(3)} Hz after{" "}
            {formatNumber(flow.frequency.nadir_at_s)} s, initial change{" "}
            {flow.frequency.rocof_hz_s.toFixed(3)} Hz/s, for {formatNumber(flow.frequency.loss_mw)}{" "}
            MW lost ({flow.frequency.cause}).{" "}
            {flow.frequency.load_shedding
              ? "Automatic load shedding would start at 49.0 Hz."
              : "No automatic load shedding."}{" "}
            Back at {(flow.frequency.timeline.at(-1)?.hz ?? 50).toFixed(2)} Hz after 15 minutes.
          </Fact>
        ) : null}
        {(flow?.redispatch_by_tso ?? []).length > 0 ? (
          <Fact label="Redispatch by TSO">
            <List
              items={(flow?.redispatch_by_tso ?? []).map(
                (item) => `${item.tso}: ${formatNumber(item.mwh)} MWh, ${formatEur(item.eur)}`,
              )}
            />
          </Fact>
        ) : null}
      </dl>
      {lines != null && lines.length > 0 ? (
        <Part title="Newly overloaded lines">
          <LineTable
            rows={lines.map((line) => ({
              id: line.id,
              name: line.name,
              kv: line.kv,
              before: percent(line.base_loading_pct),
              after: percent(line.loading_pct),
            }))}
          />
        </Part>
      ) : null}
      {flow && takenOut ? (
        <Part title="Out of the grid in the scenario">
          <dl className={FACTS}>
            {flow.open_branches.length > 0 ? (
              <Fact label="Out of service">
                <List items={counted(flow.open_branches.map(lineName))} />
              </Fact>
            ) : null}
            {flow.derated_lines.length > 0 ? (
              <Fact label="Reduced rating">
                <List
                  items={counted(
                    flow.derated_lines.map(
                      (line) =>
                        `${lineName(line)}: ${percent(line.remaining_rating_pct)} of its rating`,
                    ),
                  )}
                />
              </Fact>
            ) : null}
            {flow.lost_substations.length > 0 ? (
              <Fact label="Substations lost">
                <List items={counted(flow.lost_substations.map(lineName))} />
              </Fact>
            ) : null}
            {flow.lost_plants.length > 0 ? (
              <Fact label="Plants lost">
                <List items={counted(flow.lost_plants)} />
              </Fact>
            ) : null}
          </dl>
        </Part>
      ) : null}
      {flow && flow.largest_flow_changes.length > 0 ? (
        <Part title="Largest changes of line loading">
          <LineTable
            rows={flow.largest_flow_changes.slice(0, 5).map((line) => ({
              id: line.id,
              name: line.name,
              kv: line.kv,
              before: percent(line.base_loading_pct),
              after: line.out_of_service ? "Out of service" : percent(line.risk_loading_pct),
            }))}
          />
        </Part>
      ) : null}
      {flow?.n1_watch ? (
        <Part title={`N-1 watch: lines at ${formatNumber(flow.n1_watch.threshold_pct)}% or more`}>
          <p className="mb-2 text-sm leading-6 text-pretty">
            {capital(lineCount(flow.n1_watch.lines_above))} at{" "}
            {formatNumber(flow.n1_watch.threshold_pct)}% or more of their rating in the scenario,{" "}
            {formatNumber(flow.n1_watch.baseline_lines_above)} before.
            {flow.n1_watch.new_lines.length > 0 ? " New in the scenario:" : " None is new."}
          </p>
          {flow.n1_watch.new_lines.length > 0 ? (
            <LineTable
              rows={flow.n1_watch.new_lines.slice(0, 5).map((line) => ({
                id: line.id,
                name: line.name,
                kv: line.kv,
                before: percent(line.base_loading_pct),
                after: percent(line.risk_loading_pct),
              }))}
            />
          ) : null}
        </Part>
      ) : null}
      {flow ? (
        <p className={NOTE}>
          Loading is the flow on a line in % of its typical rating. Before the scenario,{" "}
          {lineCount(flow.baseline_overloaded_lines)} of the model{" "}
          {flow.baseline_overloaded_lines === 1 ? "is" : "are"} already above their typical rating.
          The result counts only the lines that the scenario adds.
        </p>
      ) : null}
    </div>
  );
}

function Cost({ result }: { result: ScenarioRunResponse }) {
  const cost = result.outputs.elia_cost_eur;
  return (
    <div className="space-y-6">
      {cost.value !== null ? (
        <p className="text-sm leading-6 text-pretty">
          <span className="font-semibold tabular-nums">{formatEur(cost.value)}</span> of operating
          cost over {formatDuration(cost.period_hours)}.
          {cost.one_off_capex_eur ? (
            <>
              {" "}
              A one-off grid capex of{" "}
              <span className="font-semibold tabular-nums">
                {formatEur(cost.one_off_capex_eur)}
              </span>{" "}
              comes next to it. It is not added to the operating cost.
            </>
          ) : null}
        </p>
      ) : null}
      {cost.breakdown.length > 0 ? (
        <Part title="How the cost is made up">
          <CostItems items={cost.breakdown} />
        </Part>
      ) : null}
      {cost.value === null ? (
        <p className="text-sm leading-6 text-foreground-soft">
          No engine gives a cost for this scenario.
        </p>
      ) : null}
    </div>
  );
}

/** The meta text of the market section: the state of the PyPSA run, or its system cost change. */
/** The market model of the run in the panel: the stored answer, and a solve that this page started. */
interface ZonalView {
  answer: ZonalRunAnswer | undefined;
  /** The stored answer could not be read. */
  isError: boolean;
  /** A solve that this page started (POST) runs now. */
  solving: boolean;
  /** The text of the API when the solve that this page started failed. */
  solveError: string | null;
}

/**
 * Why the section has no model to show, in words, or null. "none": no solve started for the run (a run
 * made before engine-0.4.0, or one whose solve could not be stored).
 */
function zonalProblem({ answer, isError, solveError }: ZonalView): string | null {
  if (solveError) return `The market model did not finish. ${solveError}`;
  if (answer?.status === "failed") {
    return `The market model did not finish${answer.error ? `: ${answer.error}` : "."}`;
  }
  if (answer?.status === "none") return "The market model has not run for this scenario.";
  // A failed refetch keeps the answer that the browser has.
  if (isError && !answer) return "The market model is not available now.";
  return null;
}

function zonalMeta(view: ZonalView): string {
  const { answer, solving } = view;
  if (solving || answer?.status === "running") return "Solving";
  if (answer?.status === "none" && !view.solveError) return "Not run";
  if (zonalProblem(view)) return "Not available";
  if (!answer) return "Loading";
  const result = answer.result?.result;
  if (!result) return "No market effect";
  return `${formatSigned(result.system_cost_change_eur / 1e6)} M EUR`;
}

const WEEKDAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });
const CLOCK = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

/**
 * The forecast timeline of one country, which the person picks (weather-drive-v2): every 3 hours (6 hours past two days), the
 * forecast temperature, the modelled wind and solar output, and the price of the baseline and of the
 * risk case. The day shows once, on its first row. Without a forecast the model ran on typical shapes,
 * and the section says so.
 */
function Timeline({ response }: { response: NonNullable<ZonalRunAnswer["result"]> }) {
  const result = response.result;
  const [picked, setPicked] = useState<string | null>(null);
  if (!result) return null;
  // First the country whose price changes the most.
  const zones = result.changes.map((change) => change.zone);
  const top = [...result.changes].sort(
    (a, b) => Math.abs(b.avg_price_change_eur_mwh) - Math.abs(a.avg_price_change_eur_mwh),
  )[0]?.zone;
  const shown = picked ?? top;
  const base = result.baseline.zones.find((zone) => zone.zone === shown);
  const risk = result.risk.zones.find((zone) => zone.zone === shown);
  const weather = response.request?.weather?.zones.find((zone) => zone.zone === shown);
  const times = result.hourly_time ?? [];
  if (!base || !risk || times.length === 0) return null;
  const step = times.length <= 48 ? 3 : 6;
  const rows = times
    .map((time, hour) => ({ time, hour, day: WEEKDAY.format(new Date(time)) }))
    .filter(({ hour }) => hour % step === 0);
  return (
    <Part title={`${formatCountry(base.zone)}, hour by hour`}>
      <div role="group" aria-label="Country" className="mb-2 flex flex-wrap gap-1.5">
        {zones.map((zone) => (
          <Button
            key={zone}
            type="button"
            size="sm"
            variant={zone === shown ? "secondary" : "outline"}
            aria-pressed={zone === shown}
            onClick={() => setPicked(zone)}
          >
            {formatCountry(zone)}
          </Button>
        ))}
      </div>
      <p className={cn(NOTE, "mb-2")}>
        {result.weather
          ? "Load, wind and solar follow the weather forecast."
          : "Load, wind and solar follow typical shapes, because no weather forecast was available."}{" "}
        Prices in EUR/MWh. Wind and solar are the modelled output in the scenario.
      </p>
      <div className="overflow-x-auto">
        <table className={TABLE}>
          <thead>
            <tr className="border-b">
              <th scope="col" className={TH}>
                Day
              </th>
              <th scope="col" className={TH}>
                UTC
              </th>
              {weather ? (
                <th scope="col" className={TH_NUMBER}>
                  °C
                </th>
              ) : null}
              <th scope="col" className={TH_NUMBER}>
                Wind, MW
              </th>
              <th scope="col" className={TH_NUMBER}>
                Solar, MW
              </th>
              <th scope="col" className={TH_NUMBER}>
                Price, baseline
              </th>
              <th scope="col" className={TH_NUMBER}>
                Price, scenario
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ time, hour, day }, index) => (
              <tr key={time} className={ROW}>
                <td className={cn(TD, "font-medium")}>{rows[index - 1]?.day === day ? "" : day}</td>
                <td className={cn(TD, "whitespace-nowrap")}>{CLOCK.format(new Date(time))}</td>
                {weather ? (
                  <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                    {formatNumber(weather.temperature_c[hour] ?? 0)}
                  </td>
                ) : null}
                <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                  {formatNumber(risk.hourly_wind_mw?.[hour] ?? 0)}
                </td>
                <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                  {formatNumber(risk.hourly_solar_mw?.[hour] ?? 0)}
                </td>
                <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                  {formatNumber(base.hourly_price_eur_mwh[hour] ?? 0)}
                </td>
                <td className={cn(TD_NUMBER, "font-medium")}>
                  {formatNumber(risk.hourly_price_eur_mwh[hour] ?? 0)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Part>
  );
}

/** The PyPSA zonal market model of the run (zonal-pypsa-v1), solved by the engine after the run. */
function Market({ view, onSolve }: { view: ZonalView; onSolve: () => void }) {
  const { answer } = view;
  if (view.solving || answer?.status === "running") {
    return <Thinking label="PyPSA solves the baseline and the risk case" />;
  }
  const problem = zonalProblem(view);
  if (problem) {
    // A run made before the model, or a failed or stopped solve: the person can start a solve.
    return (
      <div className="space-y-3">
        <p className="text-sm leading-6 text-pretty text-foreground-soft">{problem}</p>
        <Button type="button" variant="outline" size="sm" onClick={onSolve}>
          <Play data-icon="inline-start" aria-hidden="true" />
          {answer?.status === "none" && !view.solveError ? "Run the market model" : "Run it again"}
        </Button>
      </div>
    );
  }
  if (!answer) return <Skeleton className="h-5 w-3/5" />;
  const response = answer.result;
  const result = response?.result;
  if (!result) {
    return (
      <p className="text-sm leading-6 text-foreground-soft">
        {response?.note ?? "This scenario changes no plant, load or border of the market model."}
      </p>
    );
  }
  const unserved = result.changes.filter((change) => change.unserved_mwh > 0);
  return (
    <div className="space-y-6">
      <p className="text-sm leading-6 text-pretty">{result.headline}</p>
      <Part title="Average price by country, EUR/MWh">
        <div className="overflow-x-auto">
          <table className={TABLE}>
            <thead>
              <tr className="border-b">
                <th scope="col" className={TH}>
                  Country
                </th>
                <th scope="col" className={TH_NUMBER}>
                  Baseline
                </th>
                <th scope="col" className={TH_NUMBER}>
                  Scenario
                </th>
                <th scope="col" className={TH_NUMBER}>
                  Change
                </th>
              </tr>
            </thead>
            <tbody>
              {result.changes.map((change) => {
                const base = result.baseline.zones.find((zone) => zone.zone === change.zone);
                const risk = result.risk.zones.find((zone) => zone.zone === change.zone);
                return (
                  <tr key={change.zone} className={ROW}>
                    <th scope="row" className={TD}>
                      {formatCountry(change.zone)}
                    </th>
                    <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                      {base ? formatNumber(base.avg_price_eur_mwh) : "–"}
                    </td>
                    <td className={cn(TD_NUMBER, "text-foreground-soft")}>
                      {risk ? formatNumber(risk.avg_price_eur_mwh) : "–"}
                    </td>
                    <td className={cn(TD_NUMBER, "font-medium")}>
                      {formatSigned(change.avg_price_change_eur_mwh)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Part>
      <dl className={FACTS}>
        <Fact label="System cost change">
          {formatEur(result.system_cost_change_eur)} over {result.hours} h
          <SourceLine>
            The generation cost of all countries: the sum that the model minimises.
          </SourceLine>
        </Fact>
        {unserved.length > 0 ? (
          <Fact label="Demand not served">
            <List
              items={unserved.map(
                (change) =>
                  `${formatCountry(change.zone)}: ${formatNumber(change.unserved_mwh)} MWh`,
              )}
            />
          </Fact>
        ) : null}
      </dl>
      <Timeline response={response} />
      <p className={NOTE}>
        {result.model_version}: PyPSA zonal model (one node per country), solved by HiGHS in{" "}
        {formatNumber(result.solve_seconds)} s. Prices are marginal prices of the model, not
        forecasts of market prices.
        {result.weather ? ` Weather: ${result.weather}.` : null}
      </p>
    </div>
  );
}

/** Words of an engine name that are codes or units. A unit at the end goes: the value shows it. */
const NAME_WORDS: Record<string, string> = {
  kv: "kV",
  be: "BE",
  de: "DE",
  fr: "FR",
  nl: "NL",
  gb: "GB",
  fcr: "FCR",
  co2: "CO2",
  voll: "VoLL",
  gis: "GIS",
  sop: "SOP",
  ics: "ICS",
  highs: "HiGHS",
};

/** `line_rating_380_kv`: "Line rating 380 kV"; `voll_eur_mwh`: "VoLL". */
function assumptionName(name: string): string {
  const words = name
    .replace(/_(m_eur|eur_mwh|pct|kmh)(?=_|$)/g, "")
    .split("_")
    .map((word) => NAME_WORDS[word] ?? word);
  return capital(words.join(" "));
}

const EXACT = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 4 });

function assumptionValue(item: Assumption): string {
  const value = typeof item.value === "number" ? EXACT.format(item.value) : String(item.value);
  return item.unit ? `${value} ${item.unit}` : value;
}

/** The source in words, or null when it only repeats the value. */
function assumptionSource(item: Assumption): string | null {
  if (item.source === String(item.value)) return null;
  if (item.source === "request") return "From the request";
  if (item.source === "illustrative_screening_default")
    return "Illustrative default, not data of a grid operator";
  // Names and versions in a citation keep their case: only the engine words change.
  return item.source
    .replaceAll("illustrative_screening_default", "illustrative default, not data of a grid operator")
    .replace(
      /^conditions: ([a-z_]+)$/,
      (_, conditions: string) => `Conditions: ${conditions.replaceAll("_", " ")}`,
    );
}

function Limits({ scenario }: { scenario: GeneratedScenario }) {
  const { result, inputs, finishedAt } = scenario.answer;
  const { outputs } = result;
  const limits = [...new Set([...result.notes, ...(result.load_flow?.limitations ?? [])])];
  const definitions = [
    ["Cost for the grid operator", outputs.elia_cost_eur.definition],
    ["Overloaded lines", outputs.overloaded_lines.definition],
    ["Unserved energy", outputs.unserved_mwh.definition],
    ["Price change", outputs.price_change_eur_mwh.definition],
    ["Tariff effect", outputs.tariff_eur_mwh.definition],
  ] as const;
  const count = result.assumptions.length;
  return (
    <div className="space-y-6">
      {limits.length > 0 ? (
        <Part title="Limits of the model">
          <ul className="list-disc space-y-1.5 pl-4 text-sm leading-6 text-pretty text-foreground-soft marker:text-border-strong">
            {limits.map((limit) => (
              <li key={limit}>{limit}</li>
            ))}
          </ul>
        </Part>
      ) : null}
      <Part title="What the numbers mean">
        <dl className={FACTS}>
          {definitions.map(([label, definition]) => (
            <Fact key={label} label={label}>
              <span className="text-foreground-soft">{definition}</span>
            </Fact>
          ))}
        </dl>
      </Part>
      {count > 0 ? (
        <Part
          title={`${capital(countWord(count))} ${count === 1 ? "assumption" : "assumptions"}, with their source`}
        >
          <dl className={FACTS}>
            {result.assumptions.map((item, index) => {
              const source = assumptionSource(item);
              return (
                <Fact key={`${item.name}-${index}`} label={assumptionName(item.name)}>
                  {assumptionValue(item)}
                  {source ? <SourceLine>{source}</SourceLine> : null}
                </Fact>
              );
            })}
          </dl>
        </Part>
      ) : null}
      <p className={NOTE}>
        {inputsSentence(inputs)} Made by {result.engines.join(", ")} on {result.engine_version},
        stored {new Date(finishedAt).toISOString().slice(0, 16).replace("T", " ")} UTC.
      </p>
    </div>
  );
}

// ─── The column ─────────────────────────────────────────────────────────────────────────────────

export function ScenarioPanel({
  scenario,
  number = null,
  calculating,
  working,
}: {
  scenario: GeneratedScenario | null;
  /** Its number in the chat, when the chat has two or more scenarios. */
  number?: number | null;
  /** A create or an update call runs in the engine now. */
  calculating: "create" | "update" | null;
  /** An answer comes in now. */
  working: boolean;
}) {
  const result = scenario?.answer.result ?? null;
  const lines = result?.outputs.overloaded_lines.value;
  const cost = result?.outputs.elia_cost_eur.value ?? null;
  const limitCount = result
    ? new Set([...result.notes, ...(result.load_flow?.limitations ?? [])]).size +
      result.assumptions.length
    : 0;
  const runId = scenario?.answer.runId ?? "";
  // The scenario of the details, under the title of each dialog.
  const scenarioName = result
    ? `${number === null ? "" : `Scenario ${number}: `}${result.title}${scenario && scenario.version > 1 ? ` · version ${scenario.version}` : ""}`
    : "";
  const zonal = useQuery({ ...scenarioQueries.zonal(runId), enabled: Boolean(runId) });
  // A solve that the person starts (POST): for a run made before the model, or after a failed one.
  // The answer comes when the solve is done, and it replaces the stored answer of that run.
  const queryClient = useQueryClient();
  const solveZonal = useMutation({
    mutationFn: (id: string) => scenarioApi.solveZonal(id),
    onSuccess: (answer, id) => {
      queryClient.setQueryData(scenarioQueries.zonal(id).queryKey, answer);
    },
  });
  const ownSolve = runId !== "" && solveZonal.variables === runId;
  const zonalView: ZonalView = {
    answer: zonal.data,
    isError: zonal.isError,
    solving: ownSolve && solveZonal.isPending,
    solveError: ownSolve && solveZonal.isError ? solveZonal.error.message : null,
  };

  return (
    <div className="space-y-5">
      <ScenarioCard
        scenario={scenario}
        number={number}
        calculating={calculating}
        working={working}
      />
      {scenario && result ? (
        <div className="border-t">
          <Section
            icon={SlidersHorizontal}
            title="Inputs"
            index={0}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={plural(scenario.inputs.length, "value", "values")}
          >
            <Inputs rows={scenario.inputs} />
          </Section>
          <Section
            icon={Zap}
            title="Grid impact"
            index={1}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={lines == null ? "Not calculated" : plural(lines.length, "overload", "overloads")}
          >
            <GridImpact result={result} />
          </Section>
          <Section
            icon={Coins}
            title="Cost for the grid operator"
            index={2}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={cost !== null ? formatEur(cost) : "Not calculated"}
          >
            <Cost result={result} />
          </Section>
          <Section
            icon={ChartLine}
            title="Market model (PyPSA)"
            wide
            index={3}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={zonalMeta(zonalView)}
          >
            <Market view={zonalView} onSolve={() => solveZonal.mutate(runId)} />
          </Section>
          <Section
            icon={ListChecks}
            title="Actions"
            index={4}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={plural(result.actions.actions.length, "action", "actions")}
          >
            <Actions result={result} />
          </Section>
          <Section
            icon={BookOpen}
            title="Assumptions and limits"
            wide
            index={5}
            version={scenario.answer.runId}
            scenarioName={scenarioName}
            meta={plural(limitCount, "item", "items")}
          >
            <Limits scenario={scenario} />
          </Section>
        </div>
      ) : null}
    </div>
  );
}
