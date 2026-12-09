"use client";

/**
 * Client for event-driven scenarios (chat + result cards).
 *
 * Talks to `/v1/scenarios/*` (the scenario engine). While that engine is not deployed, it falls back to the
 * Scenario lab endpoints already on main (`risk/exposure`, `risk/scenario/parse`, `risk/scenario/run`), which
 * cover outages only, and keeps the scenario history in this browser. Every number comes from an engine; the
 * client never computes a result, it only maps fields.
 */
import { api, ApiError } from "./api";

export type ScenarioType = "outage" | "large_load" | "price_policy" | "project_delay" | "winter_stress" | "solar_surplus" | "asset_economics";

export const SCENARIO_TYPES: Record<ScenarioType, { label: string; short: string; top3: boolean }> = {
  outage: { label: "Line or interconnector outage", short: "Outage", top3: true },
  large_load: { label: "New large load", short: "Large load", top3: true },
  price_policy: { label: "Price or policy shock", short: "Price shock", top3: true },
  project_delay: { label: "Project delay", short: "Delay", top3: false },
  winter_stress: { label: "Winter stress", short: "Winter", top3: false },
  solar_surplus: { label: "Solar surplus", short: "Solar", top3: false },
  asset_economics: { label: "Asset economics", short: "Economics", top3: false },
};

/** One parameter shown in plain words, with where its value came from. */
export type ScenarioParam = { key: string; label: string; value: string | number | null; unit?: string | null; source: string };

export type Proposal = {
  type: ScenarioType | string;
  title: string;
  summary?: string | null;
  params: ScenarioParam[];
  /** Opaque spec passed back to `run`. */
  spec: Record<string, unknown>;
};

export type ProposeResult = {
  drafted_by: "claude" | "rules" | string;
  event?: { id?: number; title: string; lat?: number | null; lon?: number | null } | null;
  proposals: Proposal[];
  note?: string | null;
};

/** Matches `scenarios/spec.py` BADGES (scenario-spec-v2). */
export type Badge = "estimate" | "precomputed" | "confirmed";

export const BADGES: Record<string, { label: string; help: string; tone: "accent" | "blue" | "ok" }> = {
  estimate: { label: "instant estimate", help: "Instant estimate: DC load flow on the GridKit grid (dcflow-gridkit-v1) and/or the surrogate model trained on PyPSA runs (surrogate-v1). An estimate until PyPSA confirms it.", tone: "accent" },
  precomputed: { label: "precomputed PyPSA", help: "Taken from a PyPSA run of the same scenario in the nightly scenario library (pypsa-zonal-v1).", tone: "blue" },
  confirmed: { label: "PyPSA confirmed", help: "Confirmed by a zonal PyPSA run of this exact scenario (pypsa-zonal-v1).", tone: "ok" },
};

export type Output<T = number> = { value: T | null; unit: string; definition: string; engine?: string | null } | null;
export type CostItem = { item: string; kind?: "operating" | "capex" | "tariff" | string; value: number | null; formula: string; source: string; url?: string | null };
export type LoadSiteResult = { name: string; substation?: string | null; kv?: number | null; lat: number; lon: number; mw: number; drawn_mw?: number | null;
  land?: { inside_natura2000?: boolean; flag?: string | null; note?: string | null; [k: string]: unknown } | string | null };
export type OverloadedLine = { id?: number; name: string; kv?: number | null; loading_pct: number; base_loading_pct?: number | null; delta_mw?: number | null; out_of_service?: boolean; coords?: number[][] };

export type RecommendedAction = {
  rank: number; action: string; owner: string; horizon: "now" | "24h" | "weeks" | "months" | string; horizon_label: string;
  why: string[]; kind: "operate" | "plan" | "verify" | "monitor" | string; conditional: boolean; eur_at_stake: number | null; eur_basis: string;
};
export type ScenarioActions = { version: string; definition: string; evidence_status?: string | null; gated: boolean; actions: RecommendedAction[]; eur_at_stake_total?: number | null };

export type ScenarioResult = {
  id: string | number;
  parent_id: string | number | null;
  type: ScenarioType | string;
  title: string;
  message?: string | null;
  /** Parameter rows; the engine returns the spec only, so the UI derives rows with `paramsOf`. */
  params?: ScenarioParam[];
  spec: Record<string, unknown>;
  drafted_by?: string | null;
  badge: Badge | string;
  badge_text?: string | null;
  engines: string[];
  headline: string;
  explanation?: string | null;
  outputs: {
    elia_cost_eur: (NonNullable<Output> & { breakdown?: CostItem[] | null; reinforcement_capex_eur?: number | null; period_hours?: number | null }) | null;
    overloaded_lines: { value: OverloadedLine[] | null; unit?: string; baseline_count?: number | null; definition: string; engine?: string | null } | null;
    curtailment_mwh: Output;
    price_change_eur_mwh: { value: Record<string, number> | null; unit: string; definition: string; engine?: string | null; formula?: string | null } | null;
    unserved_mwh: Output;
    co2_t: Output;
    tariff_eur_mwh?: Output;
  };
  /** Engine extras, e.g. the large-load sites with their substation and land check. */
  extra?: { sites?: LoadSiteResult[] | null; [k: string]: unknown } | null;
  /** Extra KPI tiles from the Scenario lab fallback (value of lost load). */
  extra_kpis?: { label: string; value: string; unit: string; definition: string }[];
  zonal?: { changes: unknown; note: string | null; confirmable: boolean } | null;
  load_flow?: { headline: string; assumptions: string[]; limitations: string[] } | null;
  notes?: string[] | null;
  pypsa_status?: string | null;
  pypsa_error?: string | null;
  surrogate?: { holdout_error?: unknown } | null;
  /** Lines with the largest flow change (for the map), when the engine returns them. */
  flow_changes?: OverloadedLine[];
  lost_points?: { lon: number; lat: number; label: string }[];
  assumptions?: string[];
  limitations?: string[];
  pypsa_request_id?: number | null;
  /** Ranked recommended actions (actions-v1): rules on the engine outputs; euros copied from elia-cost. */
  actions?: ScenarioActions | null;
  /** Reference inputs the run used (layer or series keys from `/v1/reference/*`, e.g. natura2000, era5_wind_100m). */
  inputs_used?: string[] | null;
  created_at: string;
  shared?: boolean;
  data_origin: "model";
};

export type HistoryItem = Pick<ScenarioResult, "id" | "parent_id" | "type" | "title" | "badge" | "created_at" | "shared" | "message"> & { mine?: boolean; headline?: string | null };

const FIELD_LABELS: Record<string, string> = {
  disruption: "What fails", line_id: "Line", bus_id: "Substation", plant_name: "Plant", capacity_reduction_pct: "Capacity cut", country: "Country", mw: "MW",
  kind: "Kind", sites: "Sites", load_factor: "Load factor", online_year: "Online from", co2_eur_t: "CO2 price", gas_price_factor: "Gas price", demand_growth_pct: "Demand change",
  tyndp_scenario: "TYNDP scenario", target_year: "Year", legal_stage: "Legal stage", project_key: "Project", delay_years: "Delay", plants_out: "Plants out",
  demand_factor: "Demand", wind_factor: "Wind", solar_factor: "Solar", export_limit_factor: "Export limit", asset_kind: "Asset", asset_ref: "Asset ref",
  duration_hours: "Duration", conditions: "Conditions",
};
const FIELD_UNITS: Record<string, string> = { capacity_reduction_pct: "%", mw: "MW", co2_eur_t: "€/t", gas_price_factor: "× today", delay_years: "years", duration_hours: "h" };

function show(v: unknown): string | number | null {
  if (v == null) return null;
  if (typeof v === "number" || typeof v === "string") return typeof v === "string" ? v.replace(/_/g, " ") : v;
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (Array.isArray(v)) return v.map((x) => (x && typeof x === "object" && "name" in x ? `${(x as { name: string }).name}${"mw" in x ? ` (${(x as { mw: number }).mw} MW)` : ""}` : String(x))).join(", ") || null;
  if (typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k} ${typeof x === "number" && x > 0 ? "+" : ""}${x}`).join(", ") || null;
  return String(v);
}

/** Parameter rows of a scenario-spec-v2 spec, each with where it came from (`spec.why`). Display only. */
export function paramsOf(r: { params?: ScenarioParam[]; spec: Record<string, unknown> }): ScenarioParam[] {
  if (r.params?.length) return r.params;
  const spec = r.spec as { params?: Record<string, unknown>; why?: Record<string, string>; duration_hours?: number; conditions?: string };
  const why = spec.why ?? {};
  const rows: ScenarioParam[] = [];
  for (const [k, v] of Object.entries({ ...(spec.params ?? {}), duration_hours: spec.duration_hours, conditions: spec.conditions })) {
    const val = show(v);
    if (val == null) continue;
    rows.push({ key: k, label: FIELD_LABELS[k] ?? k.replace(/_/g, " "), value: val, unit: FIELD_UNITS[k] ?? null, source: why[k] ?? why[`params.${k}`] ?? "" });
  }
  return rows;
}

/* ------------------------------------------------------------------ engine availability */

let engineMissing: boolean | null = null;

/** True once `/v1/scenarios` answered 404/405 once: from then on the fallback is used without retrying. */
export function usingFallback() { return engineMissing === true; }

async function viaEngine<T>(path: string, body?: unknown): Promise<T | undefined> {
  if (engineMissing) return undefined;
  try {
    const r = await api<T>(`scenarios/${path}`, body !== undefined ? { body } : undefined);
    engineMissing = false;
    return r;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 405) && engineMissing !== false) {
      engineMissing = true;
      return undefined;
    }
    throw e;
  }
}

/* ------------------------------------------------------------------ public API */

export async function propose(input: { event_id?: number; text?: string }): Promise<ProposeResult> {
  return (await viaEngine<ProposeResult>("propose", input)) ?? fallback.propose(input);
}

export async function runScenario(p: Proposal, parent?: ScenarioResult | null, message?: string, draftedBy?: string): Promise<ScenarioResult> {
  const by = draftedBy === "claude" || draftedBy === "rules" ? draftedBy : "user";
  const r = await viaEngine<ScenarioResult>("run", { spec: p.spec, parent_id: parent?.id ?? null, message: message ?? null, drafted_by: by });
  return r ?? fallback.run(p, parent ?? null, message);
}

export async function followUp(parent: ScenarioResult, message: string): Promise<ScenarioResult> {
  const r = await viaEngine<ScenarioResult>(`${encodeURIComponent(String(parent.id))}/followup`, { message });
  return r ?? fallback.followUp(parent, message);
}

export async function history(): Promise<HistoryItem[]> {
  if (!engineMissing) {
    try {
      const r = await api<HistoryItem[] | { items: HistoryItem[] }>("scenarios/history");
      engineMissing = false;
      return Array.isArray(r) ? r : r.items;
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) throw e;
      engineMissing = true;
    }
  }
  return fallback.history();
}

export async function getScenario(id: string | number): Promise<ScenarioResult | null> {
  if (!engineMissing) {
    try {
      return await api<ScenarioResult>(`scenarios/${encodeURIComponent(String(id))}`);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) throw e;
    }
  }
  return fallback.get(id);
}

/* ------------------------------------------------------------------ fallback on the Scenario lab endpoints */

type LabParams = { disruption: string; line_id?: number; bus_id?: number; plant_name?: string; capacity_reduction_pct?: number; duration_hours: number; conditions: string; country?: string; mw?: number };
type Exposure = { center: { lat: number; lon: number }; event: { id?: number; title: string }; proposals: (LabParams & { label: string })[] };
type Parsed = { params: LabParams; why: Record<string, string>; missing: string[] };
type LabLine = { id: number; name: string; kv: number; coords: number[][]; delta_mw: number; base_loading_pct: number; risk_loading_pct: number; out_of_service: boolean };
type LabResult = {
  engine: string; params: LabParams; definition: string; assumptions: string[]; limitations: string[];
  disruption: { lost_substations: { name: string; lat: number; lon: number }[] };
  baseline: { overloaded_lines: number };
  risk: { overloaded_lines: number; unserved_mw: number; unserved_mwh: number; value_of_lost_load: { country: string; eur: number; unserved_mwh: number; voll_eur_mwh: number; source: string }[]; value_of_lost_load_note: string };
  impact: { headline: string; new_overloads: LabLine[]; largest_flow_changes: LabLine[] };
};

const CONDITION_LABEL: Record<string, string> = { normal: "average hour", low_wind: "low wind", high_wind: "high wind", high_solar: "high solar", high_demand: "high demand", low_demand: "low demand" };
const LAB_KINDS = new Set(["line_outage", "line_derate", "substation_outage", "plant_outage", "generation_trip"]);

function labParams(p: LabParams, why: Record<string, string> = {}, label?: string): ScenarioParam[] {
  const out: ScenarioParam[] = [{ key: "disruption", label: "What fails", value: label ?? p.disruption.replace(/_/g, " "), source: why.disruption ?? "event picker: assets near the event" }];
  if (p.capacity_reduction_pct != null) out.push({ key: "capacity_reduction_pct", label: "Capacity cut", value: p.capacity_reduction_pct, unit: "%", source: why.capacity_reduction_pct ?? "default" });
  if (p.mw != null) out.push({ key: "mw", label: "Generation lost", value: p.mw, unit: "MW", source: why.mw ?? "text" });
  out.push({ key: "duration_hours", label: "Duration", value: p.duration_hours, unit: "h", source: why.duration_hours ?? "default 24 h" });
  out.push({ key: "conditions", label: "Conditions", value: CONDITION_LABEL[p.conditions] ?? p.conditions, source: why.conditions ?? "default: average conditions" });
  return out;
}

/** Builds a scenario-spec-v2 outage spec, so the same proposal also runs on the scenario engine once it is deployed. */
function proposalFromLab(p: LabParams, title: string, why: Record<string, string> = {}, label?: string): Proposal {
  const { duration_hours, conditions, ...params } = p;
  return { type: "outage", title, params: labParams(p, why, label), spec: { type: "outage", title: title.slice(0, 300), duration_hours, conditions, params, why } };
}

function labFromSpec(spec: Record<string, unknown>): LabParams | null {
  if (spec.type !== "outage" || !spec.params) return null;
  return { ...(spec.params as Omit<LabParams, "duration_hours" | "conditions">), duration_hours: Number(spec.duration_hours ?? 24), conditions: String(spec.conditions ?? "normal") } as LabParams;
}

/** Three ways to stress the same disruption: as drafted, longer, and in low wind. Pure parameter variants, no results. */
function variants(p: LabParams, base: string, why: Record<string, string>, label?: string): Proposal[] {
  const longer = Math.max(p.duration_hours * 7, 168);
  const out = [proposalFromLab(p, base, why, label)];
  out.push(proposalFromLab({ ...p, duration_hours: longer }, `${base}, ${longer >= 168 ? `${Math.round(longer / 168)} week${longer >= 336 ? "s" : ""}` : `${longer} h`}`, { ...why, duration_hours: "variant: a longer outage" }, label));
  const cond = p.conditions === "low_wind" ? "high_demand" : "low_wind";
  out.push(proposalFromLab({ ...p, conditions: cond }, `${base}, ${CONDITION_LABEL[cond]}`, { ...why, conditions: `variant: ${CONDITION_LABEL[cond]}` }, label));
  return out;
}

const STORE = "gx.scenarios.v1";

function load(): ScenarioResult[] {
  if (typeof window === "undefined") return [];
  try { return JSON.parse(localStorage.getItem(STORE) || "[]"); } catch { return []; }
}
function save(r: ScenarioResult) {
  const all = load().filter((x) => x.id !== r.id);
  all.unshift(r);
  localStorage.setItem(STORE, JSON.stringify(all.slice(0, 60)));
}

function resultFromLab(r: LabResult, p: Proposal, parent: ScenarioResult | null, message?: string): ScenarioResult {
  const voll = r.risk.value_of_lost_load;
  const overloads = r.impact.new_overloads.map((l) => ({ id: l.id, name: l.name, kv: l.kv, loading_pct: l.risk_loading_pct, base_loading_pct: l.base_loading_pct, delta_mw: l.delta_mw, out_of_service: l.out_of_service, coords: l.coords }));
  return {
    id: `local-${Date.now().toString(36)}`, parent_id: parent?.id ?? null, type: p.type, title: p.title, message: message ?? null,
    params: p.params, spec: p.spec, badge: "estimate", engines: [r.engine], headline: r.impact.headline, explanation: null,
    outputs: {
      elia_cost_eur: null,
      overloaded_lines: { value: overloads, baseline_count: r.baseline.overloaded_lines, definition: "Lines above 100% of their typical thermal rating in the scenario that were not overloaded in the baseline (DC load flow).", engine: r.engine },
      curtailment_mwh: null,
      price_change_eur_mwh: null,
      unserved_mwh: { value: r.risk.unserved_mwh, unit: "MWh", definition: "Demand that cannot be supplied over the scenario duration: load at substations cut off from the main modelled grid, times the duration.", engine: r.engine },
      co2_t: null,
    },
    extra_kpis: voll.map((v) => ({ label: `Value of lost load (${v.country})`, value: eur(v.eur), unit: `${v.unserved_mwh.toLocaleString()} MWh × €${v.voll_eur_mwh.toLocaleString()}/MWh`, definition: `${r.risk.value_of_lost_load_note} Source: ${v.source}.` })),
    flow_changes: r.impact.largest_flow_changes.map((l) => ({ id: l.id, name: l.name, kv: l.kv, loading_pct: l.risk_loading_pct, base_loading_pct: l.base_loading_pct, delta_mw: l.delta_mw, out_of_service: l.out_of_service, coords: l.coords })),
    lost_points: r.disruption.lost_substations.map((s) => ({ lon: s.lon, lat: s.lat, label: `${s.name} out` })),
    assumptions: r.assumptions, limitations: r.limitations, created_at: new Date().toISOString(), data_origin: "model",
  };
}

/** Euro amount for display (formatting only). */
export function eur(v: number) {
  const a = Math.abs(v);
  const f = (x: number, d: number) => x.toLocaleString(undefined, { maximumFractionDigits: d });
  if (a >= 1e9) return `€${f(v / 1e9, 2)}bn`;
  if (a >= 1e6) return `€${f(v / 1e6, 1)}M`;
  if (a >= 1e3) return `€${f(v / 1e3, 0)}k`;
  return `€${f(v, 0)}`;
}

const NON_OUTAGE = /data ?cent|datacent|electroly|\bload\b|\bmw\b.*(connect|site)|co2|carbon|ets\b|gas (price|cost)|tariff|policy|price/i;

const NEEDS_ENGINE = "Large loads and price or policy shocks run on the new scenario engine, which is not deployed yet. Outages already run on the grid model.";

const fallback = {
  async propose(input: { event_id?: number; text?: string }): Promise<ProposeResult> {
    if (input.event_id != null) {
      const e = await api<Exposure>(`risk/exposure?event_id=${input.event_id}&radius_km=25`);
      const first = e.proposals[0];
      if (!first) return { drafted_by: "rules", event: { ...e.event, lat: e.center.lat, lon: e.center.lon }, proposals: [], note: "No modelled line, substation or plant within 25 km of this event." };
      const props = e.proposals.length >= 3 ? e.proposals.slice(0, 3).map((x) => proposalFromLab(x, x.label, {}, x.label)) : [
        ...e.proposals.map((x) => proposalFromLab(x, x.label, {}, x.label)),
        ...variants(first, first.label, {}, first.label).slice(1),
      ].slice(0, 3);
      return { drafted_by: "rules", event: { ...e.event, lat: e.center.lat, lon: e.center.lon }, proposals: props, note: "Drafted from the assets near the event (proximity, not failure)." };
    }
    const text = (input.text ?? "").trim();
    const r = await api<Parsed>("risk/scenario/parse", { body: { text } });
    if (r.missing.length && NON_OUTAGE.test(text)) return { drafted_by: "rules", proposals: [], note: `${NEEDS_ENGINE} Try an outage, e.g. “Zeebrugge substation out for 3 days with low wind”.` };
    if (r.missing.length) return { drafted_by: "rules", proposals: [], note: `Could not tell which asset: ${r.missing.join(", ")}. Name a substation, line or plant as it appears on the map, or start from an event.` };
    return { drafted_by: "rules", proposals: variants(r.params, text.slice(0, 120), r.why), note: null };
  },

  async run(p: Proposal, parent: ScenarioResult | null, message?: string): Promise<ScenarioResult> {
    const params = labFromSpec(p.spec);
    if (!params || !LAB_KINDS.has(params.disruption)) throw new Error(NEEDS_ENGINE);
    const r = await api<LabResult>("risk/scenario/run", { body: params });
    const out = resultFromLab(r, p, parent, message);
    save(out);
    return out;
  },

  async followUp(parent: ScenarioResult, message: string): Promise<ScenarioResult> {
    const base = labFromSpec(parent.spec);
    if (!base) throw new Error(NEEDS_ENGINE);
    const r = await api<Parsed>("risk/scenario/parse", { body: { text: message } });
    // Keep the parent's scenario and change only what the follow-up names (fields not taken from a default).
    const merged: LabParams = { ...base };
    const why: Record<string, string> = {};
    for (const [k, v] of Object.entries(r.params)) {
      const reason = r.why[k] ?? "";
      if (k === "disruption" || reason.startsWith("default")) continue;
      (merged as Record<string, unknown>)[k] = v;
      why[k] = `follow-up: ${reason}`;
    }
    if (!Object.keys(why).length) throw new Error("I could not find a change to make in that follow-up. Try a duration (\"for 2 weeks\"), conditions (\"in low wind\", \"cold spell\") or a percentage.");
    const label = String(paramsOf(parent).find((x) => x.key === "disruption")?.value ?? "");
    const p = proposalFromLab(merged, `${parent.title} · ${message.slice(0, 60)}`, why, label);
    return this.run(p, parent, message);
  },

  history(): HistoryItem[] { return load(); },
  get(id: string | number): ScenarioResult | null { return load().find((x) => String(x.id) === String(id)) ?? null; },
};
