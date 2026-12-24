// Read DTOs of the web API. The route handler checks each response with
// these schemas, and the client components use the inferred types.
import { z } from "zod";
import {
  dataOriginSchema,
  eventKindSchema,
  eventStatusReasonSchema,
  eventStatusSchema,
  evidenceStatusSchema,
  permitStageSchema,
  sourceKindSchema,
} from "./enums";
import { riskCategorySchema } from "./taxonomy";

/** One article of an event. The UI shows only the title, the link and the outlet. */
export const eventSourceSchema = z.object({
  articleId: z.uuid(),
  title: z.string(),
  url: z.url(),
  outlet: z.string().nullable(),
  language: z.string().nullable(),
  publishedAt: z.iso.datetime({ offset: true }).nullable(),
  /** 1 official, 2 established media and trade press, 3 aggregator or unknown. */
  sourceTier: z.number().int().min(1).max(3),
  /** Name of the `source` row that gave the article, for example "GDELT: grid security". */
  sourceName: z.string(),
  /** true: the article came through GDELT. The page must then show the GDELT attribution. */
  viaGdelt: z.boolean(),
  /** A syndicated copy never corroborates. */
  isSyndicatedCopy: z.boolean(),
  isRepresentative: z.boolean(),
});
export type EventSource = z.infer<typeof eventSourceSchema>;

/** One scenario that a person made from an event in the scenario chat: a stored engine run. */
export const eventScenarioSchema = z.object({
  runId: z.uuid(),
  title: z.string(),
  finishedAt: z.iso.datetime({ offset: true }),
});
export type EventScenario = z.infer<typeof eventScenarioSchema>;

export const eventListItemSchema = z.object({
  id: z.uuid(),
  /** Title of the representative article, in its own language. */
  title: z.string(),
  /**
   * Our own headline in English. Null: the page shows the title of the representative article.
   * The page shows it in place of the article title.
   */
  headline: z.string().nullable(),
  /** The summary of the event from its source, in its own language. Null: the source gave none. */
  summary: z.string().nullable(),
  kind: eventKindSchema.nullable(),
  /** Only `active` events are in the default list. */
  status: eventStatusSchema,
  statusReason: eventStatusReasonSchema.nullable(),
  evidenceStatus: evidenceStatusSchema,
  /** 0–1, from code rules. Not a probability of the event. */
  confidence: z.number().min(0).max(1).nullable(),
  categories: z.array(riskCategorySchema),
  /** "rules": from the keyword patterns of the pre-filter. "llm": from a language model (`classifyVersion`). */
  categoriesOrigin: z.enum(["rules", "llm"]),
  classifyVersion: z.string().nullable(),
  /**
   * Must the grid operator act on the event? 3 act now, 2 prepare, 1 context, 0 not about the electricity
   * system. From the priority of the rules (scoring-v3). Null: no priority yet.
   */
  relevance: z.number().int().min(0).max(3).nullable(),
  /** One sentence from the rules: what the event means for the grid operator, or why it needs no action. */
  relevanceReason: z.string().nullable(),
  permitStage: permitStageSchema.nullable(),
  placeName: z.string().nullable(),
  /** ISO 3166-1 alpha-2. */
  country: z.string().nullable(),
  firstSeenAt: z.iso.datetime({ offset: true }),
  lastSeenAt: z.iso.datetime({ offset: true }),
  articleCount: z.number().int().min(0),
  /** Independent publishers: syndicated copies and social posts do not count. */
  sourceCount: z.number().int().min(0),
  dataOrigin: dataOriginSchema,
  /** The newest articles of the event, the representative one first. At most 5. */
  sources: z.array(eventSourceSchema),
  /**
   * The newest scenarios that a person made from the event, each a stored engine run.
   * At most 3. Each one is model output, not a forecast.
   */
  scenarios: z.array(eventScenarioSchema),
  /** All the stored scenario runs of the event; a new version of a scenario is one more run. */
  scenarioCount: z.number().int().min(0),
});
export type EventListItem = z.infer<typeof eventListItemSchema>;

/** Query of GET /api/events. */
export const eventListQuerySchema = z.object({
  limit: z.coerce.number().int().min(1).max(100).default(50),
  /** The position of the last item of the page before: `<relevance>|<lastSeenAt>|<uuid>`. */
  cursor: z.string().min(1).optional(),
  category: riskCategorySchema.optional(),
  evidence: evidenceStatusSchema.optional(),
  /** The kind of news. */
  kind: eventKindSchema.optional(),
  /** ISO 3166-1 alpha-2 code of the place of the event. */
  country: z
    .string()
    .regex(/^[A-Z]{2}$/)
    .optional(),
  /** Percent, 0 to 100: only the events with this confidence or more (`event.confidence` × 100). */
  minConfidence: z.coerce.number().int().min(0).max(100).optional(),
  /**
   * important: only the active events (the default). all: also the candidates and the dismissed
   * events, so that a person can check what the gate removed. Merged events are never in the list.
   */
  view: z.enum(["important", "all"]).default("important"),
});
export type EventListQuery = z.infer<typeof eventListQuerySchema>;

export const eventListResponseSchema = z.object({
  items: z.array(eventListItemSchema),
  /** Null: no more pages. */
  nextCursor: z.string().nullable(),
  /** Totals for the header of the list. */
  totals: z.object({
    /** Events of the view, before the category, evidence and confidence filters. */
    events: z.number().int().min(0),
    /** The funnel: how many article clusters have each status. */
    activeEvents: z.number().int().min(0),
    dismissedEvents: z.number().int().min(0),
    candidateEvents: z.number().int().min(0),
    mergedEvents: z.number().int().min(0),
    articles: z.number().int().min(0),
    /** Articles that the pre-filter skipped. */
    skippedArticles: z.number().int().min(0),
    sources: z.number().int().min(0),
    /** Events that wait for their priority. */
    unclassifiedEvents: z.number().int().min(0),
    lastIngestAt: z.iso.datetime({ offset: true }).nullable(),
  }),
  /**
   * The values of the filters: the kinds of news and the countries that the events of the view have,
   * before the other filters. So a filter never offers a value with no event.
   */
  options: z.object({
    /** In the order of `EVENT_KINDS`. */
    kinds: z.array(eventKindSchema),
    /** ISO 3166-1 alpha-2 codes, in alphabetical order of the code. */
    countries: z.array(z.string()),
  }),
});
export type EventListResponse = z.infer<typeof eventListResponseSchema>;

/**
 * The point of an event on the map (the place that the reports name), and
 * code checks the range. The precision and the basis say what the point stands for, so that the map does
 * not show a centre as a known site.
 */
export const eventPointSchema = z.object({
  latitude: z.number().min(-90).max(90),
  longitude: z.number().min(-180).max(180),
  /** exact: a named site. city, region, country: the centre of that area. */
  precision: z.enum(["exact", "street", "city", "region", "country"]),
  /** The place of the point, in English. */
  name: z.string().nullable(),
  /**
   * event_place: where the event happens. actor_seat: the reports give no place, so the point is the seat
   * of the authority, court or company that acted. Null: the point has no basis (an older version).
   */
  basis: z.enum(["event_place", "actor_seat"]).nullable(),
});
export type EventPoint = z.infer<typeof eventPointSchema>;

/** An active event with its point: one pin on the map. */
export const mapEventSchema = eventListItemSchema.extend({ point: eventPointSchema });
export type MapEvent = z.infer<typeof mapEventSchema>;

/** Answer of GET /api/events/map. */
export const mapEventsResponseSchema = z.object({
  /** The active events that have a point, in the order of the event list. */
  items: z.array(mapEventSchema),
  /** Active events with no point: the map cannot show them, and it says how many there are. */
  unplacedEvents: z.number().int().min(0),
});
export type MapEventsResponse = z.infer<typeof mapEventsResponseSchema>;

/**
 * One Emergency alert of a news event (`alert-v1`, severity 3), for the toast of the live map
 * (user request, 2026-12-11). A staged demo event has `dataOrigin` synthetic.
 */
export const emergencyAlertSchema = z.object({
  alertId: z.uuid(),
  /** When the alert scan made the alert: the time of the toast. */
  createdAt: z.iso.datetime({ offset: true }),
  eventId: z.uuid(),
  headline: z.string(),
  placeName: z.string().nullable(),
  /** ISO 3166-1 alpha-2. */
  country: z.string().nullable(),
  dataOrigin: dataOriginSchema,
});
export type EmergencyAlert = z.infer<typeof emergencyAlertSchema>;

/** Answer of GET /api/alerts/emergency: the newest Emergency alerts of active events, newest first. */
export const emergencyAlertsResponseSchema = z.object({ items: z.array(emergencyAlertSchema) });
export type EmergencyAlertsResponse = z.infer<typeof emergencyAlertsResponseSchema>;

/**
 * Answer of GET /api/status: the state that the top bar shows on each page. The browser calculates the
 * age of the data from `lastIngestAt`, because the age grows after the answer arrives.
 */
export const systemStatusSchema = z.object({
  /** Active events at action level 3 ("Act now"): the first section of the event list. */
  actNowEvents: z.number().int().min(0),
  /** The end of the newest ingest run that succeeded. Null: no run succeeded yet. */
  lastIngestAt: z.iso.datetime({ offset: true }).nullable(),
  /** An admin paused the pipeline: no source runs. */
  pipelinePaused: z.boolean(),
  /** Minutes with no ingest run that succeeded, after which the top bar says that the data is old. */
  staleAfterMinutes: z.number().int().min(1),
});
export type SystemStatus = z.infer<typeof systemStatusSchema>;

// ─── Scenario builder ────────────────────────────────────────────────────
// The engine owns the scenario contract (`scenario-spec-v3`, OpenAPI; types in @grideye/engine-client).
// These schemas are the web API around it: the request bodies, and the part of each answer that GRIDEYE
// adds. A scenario result is model output, never live data.

/** `sim_run.kind` of a stored scenario run. */
export const SCENARIO_RUN_KIND = "scenario_run";

/** A scenario spec as JSON. The engine checks it, and answers HTTP 422 when it is not valid. */
const scenarioSpecJsonSchema = z.record(z.string(), z.unknown());

/** Body of POST /api/scenarios/draft: a request in plain language, an event, or the two together. */
export const scenarioDraftBodySchema = z
  .object({
    text: z.string().trim().max(2000).optional(),
    eventId: z.uuid().optional(),
  })
  .refine((body) => Boolean(body.text) || Boolean(body.eventId), {
    message: "Give a request or an event.",
  });
export type ScenarioDraftBody = z.infer<typeof scenarioDraftBodySchema>;

/** Body of POST /api/scenarios/followup: one draft, and the change that the person asks for. */
export const scenarioFollowupBodySchema = z.object({
  spec: scenarioSpecJsonSchema,
  message: z.string().trim().min(2).max(2000),
});
export type ScenarioFollowupBody = z.infer<typeof scenarioFollowupBodySchema>;

/** Body of POST /api/scenarios/run. The event of the run is `spec.event_id`. */
export const scenarioRunBodySchema = z.object({ spec: scenarioSpecJsonSchema });
export type ScenarioRunBody = z.infer<typeof scenarioRunBodySchema>;

/** The GRIDEYE data that went into an engine request. The page says it in one sentence. */
export const scenarioInputsSchema = z.object({
  event: z
    .object({
      id: z.uuid(),
      heading: z.string(),
      /**
       * sent: the event has a point at its own place (city or better), so the engine looks for the grid
       * assets near it. not_precise: the point is the centre of a region or a country, or the seat of an
       * authority, so it was not sent. none: the event has no point.
       */
      point: z.enum(["sent", "not_precise", "none"]),
    })
    .nullable(),
  /** Countries with a stored total load. Empty: the model balances the load to its own generation. */
  loadCountries: z.array(z.string()),
  /** The time of the oldest stored load that was used (`grid-load-v1`). Absent in older runs. */
  loadAsOf: z.string().nullable().optional(),
});
export type ScenarioInputs = z.infer<typeof scenarioInputsSchema>;

/** Each engine answer says its version and that it is model output. */
const engineAnswerSchema = z.looseObject({
  engine_version: z.string(),
  data_origin: z.literal("model"),
});

/** Answer of POST /api/scenarios/draft. `draft` is the engine's ScenarioDraftResponse. */
export const scenarioDraftAnswerSchema = z.object({
  inputs: scenarioInputsSchema,
  draft: engineAnswerSchema,
  /** Who wrote the drafts: the engine rules (`scenario-drafter-v1`). */
  drafter: z.object({ by: z.enum(["rules"]), note: z.string().nullable() }),
});

/** Answer of POST /api/scenarios/followup. `proposal` is the engine's Proposal. */
export const scenarioFollowupAnswerSchema = z.object({
  proposal: z.looseObject({ spec: scenarioSpecJsonSchema, spec_hash: z.string() }),
});

/** Answer of POST /api/scenarios/run and GET /api/scenarios/runs/<id>: one stored run. */
export const scenarioRunAnswerSchema = z.object({
  runId: z.uuid(),
  finishedAt: z.iso.datetime({ offset: true }),
  inputs: scenarioInputsSchema,
  /** The engine's ScenarioRunResponse. */
  result: engineAnswerSchema,
});

/** One line of the list of earlier runs. */
export const scenarioRunSummarySchema = z.object({
  runId: z.uuid(),
  finishedAt: z.iso.datetime({ offset: true }),
  title: z.string(),
  typeLabel: z.string(),
  headline: z.string(),
  /** Our headline of the event that the scenario started from. Null: it started from a text. */
  eventHeading: z.string().nullable(),
});
export type ScenarioRunSummary = z.infer<typeof scenarioRunSummarySchema>;

/** Query of GET /api/scenarios/runs. */
export const scenarioRunListQuerySchema = z.object({
  /** Search text: each word must occur in the title, the kind, the result or the event headline. */
  q: z.string().trim().max(200).default(""),
  limit: z.coerce.number().int().min(1).max(100).default(12),
});
export type ScenarioRunListQuery = z.infer<typeof scenarioRunListQuerySchema>;

/** Answer of GET /api/scenarios/runs: the newest runs first. */
export const scenarioRunListResponseSchema = z.object({
  items: z.array(scenarioRunSummarySchema),
  /** True: more runs match than the limit. */
  hasMore: z.boolean(),
});
export type ScenarioRunListResponse = z.infer<typeof scenarioRunListResponseSchema>;

// ─── Scenario chat ─────────────────────────────────────────────────────────────
// The page /operations/scenarios: a conversation with the chat, which uses the scenario builder as its tools.
// The browser keeps the conversation (the messages, with their tool calls and thinking blocks)
// and sends it back unchanged with each new message. The answer is a stream of JSON lines.

/** One input of a scenario spec, as the engine writes it (its `ParamRow`): the value and its source. */
export const scenarioInputRowSchema = z.object({
  key: z.string(),
  label: z.string(),
  value: z.union([z.string(), z.number(), z.null()]),
  unit: z.string().nullable(),
  source: z.string(),
});
export type ScenarioInputRow = z.infer<typeof scenarioInputRowSchema>;

/** One message of the conversation, in the form of tool messages. The API checks the rest. */
export const scenarioChatMessageSchema = z.object({
  role: z.enum(["user", "assistant"]),
  content: z.union([z.string(), z.array(z.looseObject({ type: z.string() }))]),
});
export type ScenarioChatMessage = z.infer<typeof scenarioChatMessageSchema>;

/** A number that the person types when they choose an option, for example the MW that a plant loses. */
export const scenarioQuestionInputSchema = z.object({
  unit: z.string().trim().min(1).max(40),
  min: z.number().finite().optional(),
  max: z.number().finite().optional(),
});

/** One option of a question of the chat (`ask_person`, `scenario-chat-v4`). */
export const scenarioQuestionOptionSchema = z.object({
  label: z.string().trim().min(1).max(80),
  /** A short note under the label, for example the voltage of a line or the capacity of a plant. */
  detail: z.string().trim().max(140).optional(),
  input: scenarioQuestionInputSchema.optional(),
});

/**
 * One question of the chat: the page shows it as one step of the form that takes the place of the box.
 * The person chooses an option or writes an answer of their own ("Something else"). A question with
 * `showIf` is a step only when the person chose one of those options of an earlier question: "How much
 * of line 3073" only after "Line 3073" in "Which asset".
 */
export const scenarioQuestionSchema = z
  .object({
    id: z.string().trim().min(1).max(40),
    /** A short name of the step, for example "Which asset". */
    header: z.string().trim().min(1).max(30),
    question: z.string().trim().min(1).max(200),
    options: z.array(scenarioQuestionOptionSchema).min(1).max(8),
    /** The index of the option that is selected at the start. */
    default: z.number().int().min(0),
    showIf: z
      .object({
        questionId: z.string().min(1).max(40),
        options: z.array(z.number().int().min(0)).min(1).max(8),
      })
      .optional(),
  })
  .refine((question) => question.default < question.options.length, {
    message: "The default must be the index of an option.",
    path: ["default"],
  });
export type ScenarioQuestion = z.infer<typeof scenarioQuestionSchema>;

/**
 * The questions of one `ask_person` call, at most eight. The ids are different, and a `showIf` names an
 * earlier question and options that it has.
 */
export const scenarioQuestionsSchema = z
  .array(scenarioQuestionSchema)
  .min(1)
  .max(8)
  .refine((items) => new Set(items.map((item) => item.id)).size === items.length, {
    message: "Each question needs its own id.",
  })
  .refine(
    (items) =>
      items.every((item, index) => {
        if (!item.showIf) return true;
        const { questionId, options } = item.showIf;
        const earlier = items.slice(0, index).find((other) => other.id === questionId);
        return earlier !== undefined && options.every((option) => option < earlier.options.length);
      }),
    { message: "A showIf must name an earlier question and options that it has." },
  );

/**
 * The questions that are steps of the form for these choices: a question with `showIf` only when its
 * earlier question is a step and has one of those options. `chosen` gives the option index of each
 * question (null: "Something else").
 */
export function visibleQuestions<Q extends ScenarioQuestion>(
  questions: readonly Q[],
  chosen: (questionId: string) => number | null | undefined,
): Q[] {
  const shown = new Set<string>();
  return questions.filter((question) => {
    const rule = question.showIf;
    const visible =
      !rule ||
      (shown.has(rule.questionId) &&
        rule.options.some((option) => option === chosen(rule.questionId)));
    if (visible) shown.add(question.id);
    return visible;
  });
}

/** The answer of the person to one question. */
export const scenarioAnswerSchema = z.object({
  questionId: z.string().min(1).max(40),
  /** The index of the chosen option. Null: the person wrote an answer of their own. */
  option: z.number().int().min(0).nullable(),
  /** The number of an option with an input. */
  value: z.number().finite().nullable(),
  /** The answer of their own ("Something else"). */
  text: z.string().trim().max(500).nullable(),
});
export type ScenarioAnswer = z.infer<typeof scenarioAnswerSchema>;

/**
 * The reply to an `ask_person` call: the answers of the form. No answers: the person closed the form and
 * wrote a message in the box. The server reads the questions from the conversation.
 */
export const scenarioReplySchema = z.object({
  /** The id of the `ask_person` call, from the `questions` line of the answer stream. */
  toolUseId: z.string().min(1).max(100),
  answers: z.array(scenarioAnswerSchema).max(4),
});
export type ScenarioReply = z.infer<typeof scenarioReplySchema>;

/** Body of POST /api/scenario-chat: a message, or the reply to the questions of the chat. */
export const scenarioChatBodySchema = z
  .object({
    message: z.string().trim().max(2000).default(""),
    /** The reply to the questions of the last answer (`ask_person`). */
    reply: scenarioReplySchema.optional(),
    /** The event that the person selected to start from. */
    eventId: z.uuid().optional(),
    /**
     * The stored run of the current scenario of the page, if any (`scenario-chat-v3`: a chat can have
     * many scenarios, and the person chooses the current one). The server reads its spec from the API:
     * `update_scenario` changes that spec.
     */
    currentRunId: z.uuid().optional(),
    /** The version of the current scenario: 1 after `create_scenario`, +1 for each update. */
    currentVersion: z.number().int().min(1).max(1000).optional(),
    /** The conversation so far, as the earlier answers gave it. */
    history: z.array(scenarioChatMessageSchema).max(300),
  })
  .refine((body) => body.message.length > 0 || (body.reply?.answers.length ?? 0) > 0, {
    message: "Write a message, or answer the questions.",
  });
export type ScenarioChatBody = z.infer<typeof scenarioChatBodySchema>;

/** How a turn ended. */
export const scenarioChatStatusSchema = z.enum([
  "done",
  /** The chat asked the person (`ask_person`): the next message is the reply. */
  "asked",
  "refused",
  "truncated",
  "rounds",
  "budget",
]);
export type ScenarioChatStatus = z.infer<typeof scenarioChatStatusSchema>;

/** One line of the answer stream of POST /api/scenario-chat. */
export const scenarioChatEventSchema = z.discriminatedUnion("type", [
  /** A new request to the chat starts. */
  z.object({ type: z.literal("round"), index: z.number().int().min(0) }),
  /** A piece of the chat's answer. */
  z.object({ type: z.literal("text"), text: z.string() }),
  /** A piece of a short note that the chat writes between two tool calls. */
  z.object({ type: z.literal("note"), text: z.string() }),
  /** The text and the notes since the last `round` are not valid: remove them. */
  z.object({ type: z.literal("withdraw") }),
  /** A tool call starts or ends. `label` says what it does, for the person; `name` is the tool. */
  z.object({
    type: z.literal("tool"),
    id: z.string(),
    name: z.string(),
    phase: z.enum(["start", "end"]),
    label: z.string(),
    ok: z.boolean().optional(),
  }),
  /**
   * The generated scenario after a `create_scenario` or `update_scenario` call: the engine checked the
   * spec, calculated it at once and stored the run. `inputs` are the engine's rows of the spec.
   */
  z.object({
    type: z.literal("scenario"),
    id: z.string(),
    action: z.enum(["created", "updated"]),
    version: z.number().int().min(1),
    answer: scenarioRunAnswerSchema,
    inputs: z.array(scenarioInputRowSchema),
  }),
  /**
   * The chat asks the person for the numbers (`ask_person`). The page shows the questions as a form in
   * place of the box. The turn then ends with the status `asked`.
   */
  z.object({
    type: z.literal("questions"),
    id: z.string(),
    /** One or two sentences of the chat above the form: the assets near the place. */
    intro: z.string().optional(),
    questions: scenarioQuestionsSchema,
  }),
  /** The turn ended. `messages` go at the end of the conversation, unchanged. */
  z.object({
    type: z.literal("done"),
    status: scenarioChatStatusSchema,
    messages: z.array(scenarioChatMessageSchema),
  }),
  /** The turn stopped with an error. The conversation does not change. */
  z.object({ type: z.literal("error"), message: z.string() }),
]);
export type ScenarioChatEvent = z.infer<typeof scenarioChatEventSchema>;

// ─── Map scenarios ──────────────────────────────────────────────────────────────
// The live map plays a stored engine scenario. The engine gives every number. The three demo stories
// with their made-up posts and timeline are removed (user request, 2026-12-10).

/** One line of the scenario picker of the map: a stored engine run that the map can draw. */
export const mapScenarioItemSchema = z.object({
  runId: z.uuid(),
  title: z.string(),
  typeLabel: z.string(),
  finishedAt: z.iso.datetime({ offset: true }).nullable(),
});
export type MapScenarioItem = z.infer<typeof mapScenarioItemSchema>;

/** Answer of GET /api/map/scenarios: the newest runs with something to draw on the map. */
export const mapScenarioListSchema = z.object({ items: z.array(mapScenarioItemSchema) });
export type MapScenarioList = z.infer<typeof mapScenarioListSchema>;

/** Answer of GET /api/map/scenarios/<runId>: the run. */
export const mapScenarioDetailSchema = z.object({ run: scenarioRunAnswerSchema });
export type MapScenarioDetail = z.infer<typeof mapScenarioDetailSchema>;

/** The state of one line in the risk case, from the engine (`flow-field-v2`). */
export const flowLineStateSchema = z.enum(["none", "out", "derated", "overload", "watch"]);
export type FlowLineState = z.infer<typeof flowLineStateSchema>;

const flowSubstationSchema = z.looseObject({
  bus_id: z.number().int(),
  name: z.string(),
  country: z.string().nullable(),
  kv: z.number(),
  lat: z.number(),
  lon: z.number(),
});

const flowLinkEndSchema = z.looseObject({
  lat: z.number(),
  lon: z.number(),
  country: z.string(),
  substation: z.string().nullable(),
});

/**
 * The flow of every line of the grid model for one scenario: the engine's `ScenarioFlowFieldResponse`
 * (`POST /v1/scenario/flows`, `flow-field-v2`, since engine-0.9.0). The line lists are columns: the
 * index of a line is the same in each list. Model output, never a measurement.
 */
export const mapFlowFieldSchema = z
  .looseObject({
    engine_version: z.string(),
    data_origin: z.literal("model"),
    model_version: z.string(),
    load_flow_version: z.string(),
    /** The weather forecast that the load flow used (weather-flow-v1), or null. */
    weather: z.string().nullable().optional(),
    watch_pct: z.number(),
    overload_pct: z.number(),
    lines: z.object({
      /** The id of a line is not unique in the grid file: a line is its id and its two buses. */
      id: z.array(z.number().int()),
      from_bus: z.array(z.number().int()),
      to_bus: z.array(z.number().int()),
      /** MW in the baseline. Positive: from the first bus of the line to its second bus. */
      base_mw: z.array(z.number()),
      /** MW in the risk case. 0 for a line out of service. */
      risk_mw: z.array(z.number()),
      base_loading_pct: z.array(z.number()),
      risk_loading_pct: z.array(z.number()),
      state: z.array(flowLineStateSchema),
    }),
    cut_off: z.array(
      flowSubstationSchema.extend({
        lost: z.boolean(),
        cut_mw: z.number(),
        backfed_mw: z.number(),
        unserved_mw: z.number(),
      }),
    ),
    backfeed: z.array(flowSubstationSchema.extend({ mw: z.number() })),
    plants: z.array(
      z.looseObject({
        name: z.string(),
        fuel: z.string(),
        country: z.string(),
        lat: z.number(),
        lon: z.number(),
        capacity_mw: z.number(),
        base_mw: z.number(),
        risk_mw: z.number(),
        delta_mw: z.number(),
        lost: z.boolean(),
        // flow-field-v2 (engine-0.10.0): the nominal power of the plant, which is the upper limit
        // of its output. `listed: false` is the part of the 2026 fleet that the plant list does
        // not name: it has no place (lat and lon are 0), so it has no mark on the map.
        nominal_mw: z.number().optional(),
        listed: z.boolean().optional(),
      }),
    ),
    countries: z.array(
      z.looseObject({
        country: z.string(),
        up_mw: z.number(),
        down_mw: z.number(),
        lost_mw: z.number(),
        extra_import_mw: z.number(),
      }),
    ),
    lost_link: z
      .looseObject({
        key: z.string(),
        name: z.string(),
        kind: z.enum(["HVDC", "AC"]),
        landing: flowLinkEndSchema.nullable(),
        far: flowLinkEndSchema.nullable(),
      })
      .nullable(),
    summary: z.looseObject({
      lines: z.number().int(),
      lines_out: z.number().int(),
      new_overloads: z.number().int(),
      new_watch: z.number().int(),
      cut_off_mw: z.number(),
      backfed_mw: z.number(),
      unserved_mw: z.number(),
    }),
  })
  .refine(
    ({ lines }) =>
      [
        lines.from_bus,
        lines.to_bus,
        lines.base_mw,
        lines.risk_mw,
        lines.base_loading_pct,
        lines.risk_loading_pct,
        lines.state,
      ].every((column) => column.length === lines.id.length),
    "The line columns of the flow field do not have the same length.",
  );
export type MapFlowField = z.infer<typeof mapFlowFieldSchema>;

/**
 * Answer of GET /api/map/scenarios/<runId>/flows. `field` is null when the engine cannot give it (an
 * older engine, a scenario type with no load flow, the engine is down): the map then draws the lines of
 * the stored run only, and `reason` says why.
 */
export const mapFlowFieldAnswerSchema = z.object({
  field: mapFlowFieldSchema.nullable(),
  reason: z.string().nullable(),
});
export type MapFlowFieldAnswer = z.infer<typeof mapFlowFieldAnswerSchema>;

/** One line of the grid model for the map: its path goes from its first bus to its second bus. */
export const modelGridLineSchema = z.object({
  /** Not unique in the grid file: a line is its id and its two buses. */
  id: z.number().int(),
  /** The ids of the first bus and of the second bus. */
  from: z.number().int(),
  to: z.number().int(),
  name: z.string(),
  kv: z.number(),
  circuits: z.number(),
  km: z.number(),
  /** True: one end is in Belgium or in the control area of 50Hertz (the blue of the map). */
  group: z.boolean(),
  countries: z.array(z.string()),
  /** [lon, lat] points. */
  coords: z.array(z.tuple([z.number(), z.number()])),
});
export type ModelGridLine = z.infer<typeof modelGridLineSchema>;

/**
 * Answer of GET /api/grid/model: the lines of the engine's grid model (`ptdf-gridkit-v1`, the GridKit
 * extract, CC BY 4.0) that a simulation draws. Reference data.
 */
export const modelGridSchema = z.object({
  dataset: z.string(),
  attribution: z.string(),
  asOf: z.string(),
  lines: z.array(modelGridLineSchema),
});
export type ModelGrid = z.infer<typeof modelGridSchema>;

// ─── Fetched items (the page /monitoring/signals) ───────────────────────────────────────────────

/** The enrich step of an article: the values of the database enum `enrich_status`. */
export const articleStageSchema = z.enum([
  "pending",
  "skipped",
  "embedded",
  "clustered",
  "classified",
  "failed",
]);
export type ArticleStage = z.infer<typeof articleStageSchema>;

/**
 * One item that a source gave, as the ingest stored it. The UI shows only the title, the link and the
 * outlet: the article text stays internal.
 */
export const articleListItemSchema = z.object({
  id: z.uuid(),
  title: z.string(),
  url: z.url(),
  outlet: z.string().nullable(),
  language: z.string().nullable(),
  publishedAt: z.iso.datetime({ offset: true }).nullable(),
  fetchedAt: z.iso.datetime({ offset: true }),
  /** Name of the `source` row that gave the item, for example "GDELT files: English news". */
  sourceName: z.string(),
  sourceKind: sourceKindSchema,
  /** 1 official, 2 established media and trade press, 3 aggregator or unknown. */
  sourceTier: z.number().int().min(1).max(3),
  stage: articleStageSchema,
  /**
   * The rule of the pre-filter that let the item pass or skipped it (`article.signals.rule`), for
   * example `tracked_name` or `no_grid_context`. Null before the pre-filter.
   */
  prefilterRule: z.string().nullable(),
  dataOrigin: dataOriginSchema,
});
export type ArticleListItem = z.infer<typeof articleListItemSchema>;

export const ARTICLE_PAGE_SIZES = [25, 50, 100] as const;

/**
 * The rules of the noise filter of the API (apps/api/app/intel): the rule that let an item pass, or the
 * reason of a skip. `apps/api/app/ui/events.py` gives these keys.
 */
export const PREFILTER_PASS_RULES = [
  "high_priority",
  "tracked_company",
  "marked_relevant",
  "model_relevant",
] as const;
export const PREFILTER_SKIP_RULES = [
  "off_topic",
  "section_page",
  "model_noise",
  "marked_noise",
  "synthetic_item",
] as const;
export const prefilterRuleSchema = z.enum([...PREFILTER_PASS_RULES, ...PREFILTER_SKIP_RULES]);
export type PrefilterRule = z.infer<typeof prefilterRuleSchema>;

/** The result of the pre-filter: `passed` is the stages after it (embedded, clustered, classified). */
export const articleResultSchema = z.enum(["passed", "skipped"]);
export type ArticleResult = z.infer<typeof articleResultSchema>;

/** Query of GET /api/articles. The pages count from 1. Each filter is optional; filters add up (AND). */
export const articleListQuerySchema = z.object({
  page: z.coerce.number().int().min(1).default(1),
  pageSize: z.coerce
    .number()
    .int()
    .refine((size) => (ARTICLE_PAGE_SIZES as readonly number[]).includes(size), {
      message: `the page size must be one of ${ARTICLE_PAGE_SIZES.join(", ")}`,
    })
    .default(ARTICLE_PAGE_SIZES[0]),
  result: articleResultSchema.optional(),
  rule: prefilterRuleSchema.optional(),
  /** ISO 639-1 code, as `article.language` stores it. */
  language: z
    .string()
    .regex(/^[a-z]{2,3}$/)
    .optional(),
  sourceId: z.uuid().optional(),
  /** The reliability tier of the source: 1 official, 2 media, 3 not rated. */
  tier: z.coerce.number().int().min(1).max(3).optional(),
});
export type ArticleListQuery = z.infer<typeof articleListQuerySchema>;

/** Answer of GET /api/articles: one page of the items that match the filters, newest first. */
export const articleListResponseSchema = z.object({
  items: z.array(articleListItemSchema),
  page: z.number().int().min(1),
  pageSize: z.number().int().min(1),
  /** The items that match the filters. With no filter, all items. */
  total: z.number().int().min(0),
  /** All items in the database, with no filter. */
  all: z.number().int().min(0),
  /** Items with `data_origin = live`, of all items. When it equals `all`, the view says one time that all are live. */
  live: z.number().int().min(0),
  /** The values of the filters: the sources and the languages that gave at least one item. */
  options: z.object({
    /** Ordered by tier, then by name. */
    sources: z.array(
      z.object({
        id: z.uuid(),
        name: z.string(),
        tier: z.number().int().min(1).max(3),
      }),
    ),
    /** ISO 639-1 codes, in alphabetical order of the code. */
    languages: z.array(z.string()),
  }),
});
export type ArticleListResponse = z.infer<typeof articleListResponseSchema>;
