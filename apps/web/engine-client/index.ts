// TypeScript types of the engine contract (CLAUDE.md §7, TASKS.md T0.10).
// `schema.d.ts` is generated from apps/engine/openapi.json with openapi-typescript: run `pnpm gen:engine`
// after the engine contract changes, and do not edit the file by hand. The script `check` of this package
// fails when the file is old.
// This package has types only: the caller makes the HTTP request and checks the answer.
import type { components, paths } from "./schema";

export type { components, operations, paths } from "./schema";

type Schemas = components["schemas"];

/** The engine paths that have a typed caller. */
export const ENGINE_PATHS = {
  scenarioDraft: "/v1/scenario/draft",
  scenarioFollowup: "/v1/scenario/followup",
  scenarioCheck: "/v1/scenario/check",
  scenarioRun: "/v1/scenario/run",
  scenarioZonal: "/v1/scenario/zonal",
  scenarioFlows: "/v1/scenario/flows",
  gridZonal: "/v1/grid/zonal",
  scenarioReport: "/v1/report/scenario",
} as const satisfies Record<string, keyof paths>;

export type Assumption = Schemas["Assumption"];

// Scenario builder (TASKS.md T5.7): the facts that the caller sends.
export type EventContext = Schemas["EventContext"];
export type TrackedProject = Schemas["TrackedProject"];
export type GridContext = Schemas["GridContext"];
export type ProjectKind = NonNullable<TrackedProject["kind"]>;

// Scenario builder: drafts.
export type ScenarioSpec = Schemas["ScenarioRunRequest"]["spec"];
export type ScenarioType = ScenarioSpec["type"];
export type ScenarioDraftRequest = Schemas["ScenarioDraftRequest"];
export type ScenarioDraftResponse = Schemas["ScenarioDraftResponse"];
export type ScenarioFollowupRequest = Schemas["ScenarioFollowupRequest"];
export type ScenarioFollowupResponse = Schemas["ScenarioFollowupResponse"];
export type Proposal = Schemas["Proposal"];
export type ParamRow = Schemas["ParamRow"];
export type DraftContext = Schemas["DraftContext"];
export type ScenarioCheckRequest = Schemas["ScenarioCheckRequest"];
export type ScenarioCheckResponse = Schemas["ScenarioCheckResponse"];
export type RefusedDraft = Schemas["RefusedDraft"];

// Scenario builder: the result of a run.
export type ScenarioRunRequest = Schemas["ScenarioRunRequest"];
export type ScenarioRunResponse = Schemas["ScenarioRunResponse"];
export type ScenarioOutputs = Schemas["ScenarioOutputs"];
export type CostItem = Schemas["CostItem"];
export type OverloadedLine = Schemas["OverloadedLine"];
export type RecommendedAction = Schemas["RecommendedAction"];
export type ScenarioActions = Schemas["ScenarioActions"];
export type DelayFinance = Schemas["DelayFinance"];
export type SiteResult = Schemas["SiteResult"];
export type LoadFlowResult = Schemas["LoadFlowResult"];
export type LineFlow = Schemas["LineFlow"];
export type FrequencyResult = Schemas["FrequencyResult"];
export type UnservedRange = Schemas["UnservedRange"];
export type TsoRedispatch = Schemas["TsoRedispatch"];
export type N1Watch = Schemas["N1Watch"];
export type InterconnectorOutage = Schemas["InterconnectorOutage"];

// Every line of the grid model for one scenario (`flow-field-v2`, since engine-0.9.0): POST
// /v1/scenario/flows, with the body of /v1/scenario/run. The map plays a scenario with it. The columns
// of `FlowLines` have one position for each line. A line is its ID with its two buses (`from_bus`,
// `to_bus`): the line ID 5392 is two lines of the grid model.
export type ScenarioFlowsRequest = Schemas["ScenarioFlowsRequest"];
export type ScenarioFlowFieldResponse = Schemas["ScenarioFlowFieldResponse"];
export type FlowLines = Schemas["FlowLines"];
export type FlowLineState = FlowLines["state"][number];
export type CutOffSubstation = Schemas["CutOffSubstation"];
export type BackfeedSubstation = Schemas["BackfeedSubstation"];
export type PlantChange = Schemas["PlantChange"];
export type CountryDispatch = Schemas["CountryDispatch"];
export type LostLink = Schemas["LostLink"];
export type LinkEnd = Schemas["LinkEnd"];
export type FlowFieldSummary = Schemas["FlowFieldSummary"];

// Live PyPSA zonal market model (`zonal-pypsa-v1`): POST /v1/scenario/zonal and /v1/grid/zonal.
export type ZonalRequest = Schemas["ZonalRequest"];
export type ZonalResponse = Schemas["ZonalResponse"];
export type ZonalResult = Schemas["ZonalResult"];
export type ZonalCase = Schemas["ZonalCase"];
export type ZoneResult = Schemas["ZoneResult"];
export type ZoneChange = Schemas["ZoneChange"];
export type LinkResult = Schemas["LinkResult"];
export type WeatherForecast = Schemas["WeatherForecast"];
export type ZoneWeather = Schemas["ZoneWeather"];
export type ScenarioZonalRequest = Schemas["ScenarioZonalRequest"];

// The PDF report of a stored scenario run (scenario-report-v1).
export type ScenarioReportRequest = Schemas["ScenarioReportRequest"];
export type ScenarioReportResponse = Schemas["ScenarioReportResponse"];
export type ReportEvent = Schemas["ReportEvent"];
export type ReportSource = Schemas["ReportSource"];
export type ReportTexts = Schemas["ReportTexts"];
