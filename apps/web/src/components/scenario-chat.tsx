"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowUp, Bot, CornerDownRight, GitBranch, History, Info, MapPin, Play, Share2, Sparkles, User, Zap } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import {
  BADGES, SCENARIO_TYPES, eur, followUp, getScenario, history as loadHistory, paramsOf, propose, runScenario, usingFallback,
  type HistoryItem, type OverloadedLine, type Proposal, type ProposeResult, type ScenarioActions, type ScenarioResult,
} from "@/lib/scenarios";
import type { ImpactLine, ImpactPoint } from "./impact-map";
import { Badge, Button, Card, Empty, Kpi, OriginBadge, StatusBadge, Tabs } from "./ui";

const ImpactMap = dynamic(() => import("./impact-map").then((m) => m.ImpactMap), { ssr: false });
const DataAndForecasts = dynamic(() => import("./scenario-data").then((m) => m.DataAndForecasts), { ssr: false });

/** One starter per demo scenario type. They are prompts, not results. */
export const STARTERS: { type: keyof typeof SCENARIO_TYPES; text: string }[] = [
  { type: "outage", text: "Zeebrugge substation out of service for 3 days with low wind" },
  { type: "large_load", text: "Three 300 MW data centres connect near Antwerp in 2028" },
  { type: "price_policy", text: "CO2 price rises to €130/t and gas costs 1.5x today" },
];

type Msg =
  | { id: number; role: "user"; text: string; followOn?: string }
  | { id: number; role: "assistant"; kind: "proposals"; data: ProposeResult; parent?: ScenarioResult | null }
  | { id: number; role: "assistant"; kind: "result"; result: ScenarioResult }
  | { id: number; role: "assistant"; kind: "text"; text: string; tone?: "warn" | "muted" }
  | { id: number; role: "assistant"; kind: "pending"; text: string };

let seq = 0;
const nextId = () => ++seq;

/* ================================================================== the studio */

export function ScenarioStudio({ eventId, prompt, autoRun }: { eventId?: number; prompt?: string; autoRun?: boolean }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [selected, setSelected] = useState<ScenarioResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [hist, setHist] = useState<HistoryItem[] | null>(null);
  const [view, setView] = useState<"result" | "data">("result");
  const [histErr, setHistErr] = useState<string | null>(null);
  const started = useRef(false);
  /** One-click impact: time from the click (page open) to the result card, shown on the card. */
  const t0 = useRef<number | null>(null);
  const [elapsed, setElapsed] = useState<number | null>(null);

  const refreshHistory = useCallback(async () => {
    try { setHist(await loadHistory()); setHistErr(null); } catch (e) { setHistErr((e as Error).message); }
  }, []);
  useEffect(() => { void refreshHistory(); }, [refreshHistory]);

  const push = (m: Msg) => setMsgs((xs) => [...xs, m]);
  const replacePending = (pendingId: number, m: Msg | null) => setMsgs((xs) => (m ? xs.map((x) => (x.id === pendingId ? m : x)) : xs.filter((x) => x.id !== pendingId)));

  const ask = useCallback(async (input: { event_id?: number; text?: string; label?: string }): Promise<ProposeResult | null> => {
    setBusy(true);
    push({ id: nextId(), role: "user", text: input.label ?? input.text ?? "" });
    const pid = nextId();
    push({ id: pid, role: "assistant", kind: "pending", text: "Drafting three scenarios…" });
    try {
      const r = await propose({ event_id: input.event_id, text: input.text });
      replacePending(pid, r.proposals.length ? { id: pid, role: "assistant", kind: "proposals", data: r } : { id: pid, role: "assistant", kind: "text", tone: "warn", text: r.note || "I could not draft a scenario from that. Try naming an asset, a site or a price." });
      return r;
    } catch (e) {
      replacePending(pid, { id: pid, role: "assistant", kind: "text", tone: "warn", text: (e as Error).message });
      return null;
    } finally { setBusy(false); }
  }, []);

  // Below xl the result sits under the chat, so bring it into view when one arrives (phones and tablets).
  const resultRef = useRef<HTMLDivElement>(null);
  const reveal = useCallback(() => {
    if (typeof window === "undefined" || window.matchMedia("(min-width: 1280px)").matches) return;
    requestAnimationFrame(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }, []);
  const run = useCallback(async (p: Proposal, parent?: ScenarioResult | null, draftedBy?: string) => {
    setBusy(true);
    const pid = nextId();
    push({ id: pid, role: "assistant", kind: "pending", text: `Running “${p.title}”…` });
    try {
      const r = await runScenario(p, parent ?? null, undefined, draftedBy);
      replacePending(pid, { id: pid, role: "assistant", kind: "result", result: r });
      setSelected(r);
      reveal();
      if (t0.current != null) { setElapsed((performance.now() - t0.current) / 1000); t0.current = null; }
      void refreshHistory();
    } catch (e) {
      replacePending(pid, { id: pid, role: "assistant", kind: "text", tone: "warn", text: (e as Error).message });
    } finally { setBusy(false); }
  }, [refreshHistory, reveal]);

  const follow = useCallback(async (parent: ScenarioResult, text: string) => {
    setBusy(true);
    push({ id: nextId(), role: "user", text, followOn: parent.title });
    const pid = nextId();
    push({ id: pid, role: "assistant", kind: "pending", text: "Building the follow-up scenario…" });
    try {
      const r = await followUp(parent, text);
      replacePending(pid, { id: pid, role: "assistant", kind: "result", result: r });
      setSelected(r);
      reveal();
      void refreshHistory();
    } catch (e) {
      replacePending(pid, { id: pid, role: "assistant", kind: "text", tone: "warn", text: (e as Error).message });
    } finally { setBusy(false); }
  }, [refreshHistory, reveal]);

  // Arriving from an event ("Build scenario") or with a typed question: draft straight away.
  const eventQ = useApi<EventSummary>(eventId ? `events/${eventId}` : null);
  useEffect(() => {
    if (started.current) return;
    const fromEvent = async (label: string) => {
      if (autoRun) t0.current = performance.now();
      const r = await ask({ event_id: eventId, label });
      if (autoRun && r?.proposals.length) await run(r.proposals[0], null, r.drafted_by);
    };
    if (eventId && eventQ.data) { started.current = true; void fromEvent(`Build scenarios for: ${eventQ.data.title}`); }
    else if (eventId && eventQ.error) { started.current = true; void fromEvent(`Build scenarios for event #${eventId}`); }
    else if (!eventId && prompt) { started.current = true; void ask({ text: prompt }); }
  }, [eventId, eventQ.data, eventQ.error, prompt, ask, run, autoRun]);

  const openFromHistory = async (h: HistoryItem) => {
    const r = await getScenario(h.id).catch(() => null);
    if (r) setSelected(r);
  };

  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,0.95fr)_minmax(0,1.25fr)]">
      <ChatPanel msgs={msgs} busy={busy} selected={selected} onAsk={(t) => void ask({ text: t })} onFollow={(p, t) => void follow(p, t)}
        onRun={(p, parent, by) => void run(p, parent, by)} onSelect={setSelected} onEvent={(e) => void ask({ event_id: e.id, label: `Build scenarios for: ${e.title}` })} onClearSelection={() => setSelected(null)} />
      <div ref={resultRef} className="min-w-0 scroll-mt-14 space-y-3">
        <Tabs value={view} onChange={setView} tabs={[{ value: "result", label: "Result" }, { value: "data", label: "Data and forecasts" }]} />
        {view === "result" ? (<>
          {selected ? <ResultCard r={selected} elapsed={elapsed} onChanged={(r) => { setSelected(r); void refreshHistory(); }} onShowData={() => setView("data")} /> : <ResultPlaceholder />}
          <ScenarioMap r={selected} />
          <HistoryPanel items={hist} error={histErr} selectedId={selected?.id ?? null} onOpen={(h) => { setView("result"); void openFromHistory(h); }} />
        </>) : <DataAndForecasts />}
      </div>
    </div>
  );
}

/* ================================================================== chat */

function ChatPanel({ msgs, busy, selected, onAsk, onFollow, onRun, onSelect, onEvent, onClearSelection }: {
  msgs: Msg[]; busy: boolean; selected: ScenarioResult | null;
  onAsk: (t: string) => void; onFollow: (p: ScenarioResult, t: string) => void; onRun: (p: Proposal, parent?: ScenarioResult | null, draftedBy?: string) => void;
  onSelect: (r: ScenarioResult) => void; onEvent: (e: EventSummary) => void; onClearSelection: () => void;
}) {
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [msgs.length]);
  const submit = () => {
    const t = text.trim();
    if (t.length < 3 || busy) return;
    setText("");
    if (selected) onFollow(selected, t);
    else onAsk(t);
  };
  return (
    <Card title={<span className="flex items-center gap-1.5"><Sparkles className="h-4 w-4 text-accent" />Scenario chat</span>}
      subtitle="Describe a what-if or start from an event. Claude drafts the scenarios; the grid and market models compute every number."
      className="flex flex-col xl:sticky xl:top-3 xl:self-start xl:h-[calc(100vh-250px)] xl:min-h-[560px]" bodyClass="p-0 flex min-h-0 flex-1 flex-col">
      <div className="flex min-h-[420px] flex-1 flex-col gap-3 overflow-y-auto px-3.5 py-3 xl:min-h-0">
        {msgs.length === 0 ? <Welcome onAsk={onAsk} onEvent={onEvent} /> : msgs.map((m) => <Bubble key={m.id} m={m} selected={selected} busy={busy} onRun={onRun} onSelect={onSelect} />)}
        <div ref={end} />
      </div>
      <div className="border-t border-line px-3.5 py-2.5">
        {selected && (
          <div className="mb-1.5 flex items-center gap-1.5 text-[11px] text-muted">
            <CornerDownRight className="h-3.5 w-3.5 text-accent" />
            <span className="truncate">Follow-up on <b className="text-fg">{selected.title}</b>: the answer becomes a child scenario.</span>
            <button className="ml-auto shrink-0 text-faint hover:text-fg" onClick={onClearSelection}>New scenario instead</button>
          </div>
        )}
        <div className="flex items-end gap-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} aria-label="Ask a what-if"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
            placeholder={selected ? "e.g. what if it lasts 2 weeks? · in a cold spell · make it 5 data centres" : "e.g. Nemo Link trips for 72 h in low wind"}
            className="min-h-[44px] flex-1 resize-none rounded-md border border-line bg-panel-2 px-2.5 py-2 text-[13px] outline-none placeholder:text-faint focus:border-accent/60" />
          <Button variant="primary" onClick={submit} loading={busy} disabled={text.trim().length < 3} aria-label="Send"><ArrowUp className="h-4 w-4" /></Button>
        </div>
      </div>
    </Card>
  );
}

function Welcome({ onAsk, onEvent }: { onAsk: (t: string) => void; onEvent: (e: EventSummary) => void }) {
  const ev = useApi<{ items: EventSummary[] }>("events?days=90&limit=60&sort=priority");
  const located = (ev.data?.items ?? []).filter((e) => e.lat != null && e.lon != null).slice(0, 6);
  return (
    <div className="space-y-4 py-1">
      <div className="flex gap-2.5">
        <Avatar bot />
        <div className="space-y-1 text-[13px]">
          <p>Tell me what might happen and I will draft three scenarios, run them on the grid and market models, and show what it costs Elia.</p>
          <p className="text-[12px] text-muted">Pick a scenario, then ask follow-ups such as “what if it lasts 3 weeks?”. Every follow-up is saved as a child scenario.</p>
        </div>
      </div>
      <div>
        <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-faint">Try one of the three demo situations</p>
        <div className="grid gap-1.5">
          {STARTERS.map((s) => (
            <button key={s.text} onClick={() => onAsk(s.text)} className="flex items-center gap-2 rounded-md border border-line bg-panel-2/50 px-2.5 py-2 text-left text-[12.5px] hover:border-accent/50 hover:bg-panel-2">
              <TypeChip type={s.type} /><span>{s.text}</span>
            </button>
          ))}
        </div>
      </div>
      <div>
        <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-faint">Or start from a recent event with a location</p>
        {ev.isLoading ? <p className="text-[12px] text-faint">Loading events…</p> : ev.error ? <p className="text-[12px] text-warn">{(ev.error as Error).message}</p> : located.length ? (
          <div className="space-y-1">
            {located.map((e) => (
              <button key={e.id} onClick={() => onEvent(e)} className="flex w-full items-center gap-2 rounded px-1.5 py-1.5 text-left text-[12px] hover:bg-panel-2">
                <StatusBadge s={e.status} /><span className="min-w-0 flex-1 truncate">{e.title}</span>
                <span className="shrink-0 text-[10.5px] text-faint"><MapPin className="mr-0.5 inline h-3 w-3" />{e.country ?? ""} · {ago(e.first_published_at)}</span>
              </button>
            ))}
          </div>
        ) : <p className="text-[12px] text-faint">No located events in the last 90 days. Type a what-if above instead.</p>}
      </div>
    </div>
  );
}

function Avatar({ bot }: { bot?: boolean }) {
  return (
    <span className={cn("mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full", bot ? "bg-accent/20 text-accent" : "bg-blue/20 text-blue")}>
      {bot ? <Bot className="h-3.5 w-3.5" /> : <User className="h-3.5 w-3.5" />}
    </span>
  );
}

function Bubble({ m, selected, busy, onRun, onSelect }: { m: Msg; selected: ScenarioResult | null; busy: boolean; onRun: (p: Proposal, parent?: ScenarioResult | null, draftedBy?: string) => void; onSelect: (r: ScenarioResult) => void }) {
  if (m.role === "user") {
    return (
      <div className="flex justify-end gap-2.5">
        <div className="max-w-[85%] rounded-lg bg-blue/15 px-3 py-2 text-[13px]">
          {m.followOn && <p className="mb-0.5 text-[10.5px] text-muted"><CornerDownRight className="mr-0.5 inline h-3 w-3" />on {m.followOn}</p>}
          {m.text}
        </div>
        <Avatar />
      </div>
    );
  }
  return (
    <div className="flex gap-2.5">
      <Avatar bot />
      <div className="min-w-0 flex-1">
        {m.kind === "pending" && <p className="animate-pulse text-[12.5px] text-muted">{m.text}</p>}
        {m.kind === "text" && <p className={cn("text-[12.5px]", m.tone === "warn" ? "text-warn" : "text-muted")}>{m.text}</p>}
        {m.kind === "proposals" && <Proposals data={m.data} busy={busy} onRun={(p) => onRun(p, m.parent, m.data.drafted_by)} />}
        {m.kind === "result" && <ResultBubble r={m.result} active={selected?.id === m.result.id} onSelect={() => onSelect(m.result)} />}
      </div>
    </div>
  );
}

function Proposals({ data, busy, onRun }: { data: ProposeResult; busy: boolean; onRun: (p: Proposal) => void }) {
  return (
    <div className="space-y-2">
      <p className="text-[12.5px]">
        {data.event ? <>From <b>{data.event.title}</b>, </> : null}I drafted {data.proposals.length === 1 ? "one scenario" : `${data.proposals.length} scenarios`}. Pick one to run.
      </p>
      <div className="grid gap-2">
        {data.proposals.map((p, i) => (
          <div key={`${p.title}-${i}`} className="rounded-lg border border-line bg-panel-2/40 p-2.5">
            <div className="flex items-start gap-2">
              <TypeChip type={p.type} />
              <div className="min-w-0 flex-1">
                <p className="text-[12.5px] font-medium leading-snug">{p.title}</p>
                {p.summary && <p className="mt-0.5 text-[11.5px] text-muted">{p.summary}</p>}
              </div>
              <Button size="sm" variant="primary" disabled={busy} onClick={() => onRun(p)}><Play className="h-3 w-3" />Run</Button>
            </div>
            <ParamList params={p.params} />
          </div>
        ))}
      </div>
      <p className="text-[10.5px] text-faint">
        Drafted by {data.drafted_by === "claude" ? "Claude, checked against the scenario spec before anything runs" : "the rule-based parser (Claude is used once the scenario engine and API key are live)"}.
        {data.note ? ` ${data.note}` : ""}
      </p>
    </div>
  );
}

function ParamList({ params }: { params: Proposal["params"] }) {
  if (!params.length) return null;
  return (
    <dl className="mt-1.5 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-0.5 border-t border-line/70 pt-1.5 text-[11px]">
      {params.map((x, i) => (
        <div key={`${x.key}-${i}`} className="contents">
          <dt className="text-faint">{x.label}</dt>
          <dd className="min-w-0"><b className="text-fg">{x.value ?? "—"}{x.unit ? ` ${x.unit}` : ""}</b> {x.source ? <span className="text-faint">· {x.source}</span> : null}</dd>
        </div>
      ))}
    </dl>
  );
}

export function TypeChip({ type }: { type: string }) {
  const t = SCENARIO_TYPES[type as keyof typeof SCENARIO_TYPES];
  const tone = type === "outage" ? "warn" : type === "large_load" ? "cyan" : type === "price_policy" ? "accent" : "neutral";
  return <Badge tone={tone} className="shrink-0">{t?.short ?? type.replace(/_/g, " ")}</Badge>;
}

export function ScenarioBadge({ badge, text }: { badge: string; text?: string | null }) {
  const b = BADGES[badge];
  return <Badge tone={b?.tone ?? "neutral"} title={text ?? b?.help}>{b?.label ?? badge}</Badge>;
}

function ResultBubble({ r, active, onSelect }: { r: ScenarioResult; active: boolean; onSelect: () => void }) {
  const o = r.outputs;
  const over = o.overloaded_lines?.value;
  return (
    <button onClick={onSelect} className={cn("block w-full rounded-lg border p-2.5 text-left", active ? "border-accent/60 bg-accent/5" : "border-line bg-panel-2/40 hover:border-line-strong")}>
      <div className="flex flex-wrap items-center gap-1.5">
        <TypeChip type={r.type} /><ScenarioBadge badge={r.badge} />
        {r.parent_id != null && <Badge><GitBranch className="mr-0.5 inline h-3 w-3" />follow-up</Badge>}
      </div>
      <p className="mt-1 text-[12.5px] font-medium">{r.title}</p>
      <p className="mt-0.5 text-[12px] text-muted">{r.explanation || r.headline}</p>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-faint">
        {o.elia_cost_eur?.value != null && <span>Cost for Elia <b className="text-fg">{eur(o.elia_cost_eur.value)}</b></span>}
        {over != null && <span>New overloads <b className="text-fg">{over.length}</b></span>}
        {o.unserved_mwh?.value != null && <span>Unserved <b className="text-fg">{num(o.unserved_mwh.value)} MWh</b></span>}
        <span className="ml-auto text-accent">{active ? <><span className="xl:hidden">Shown below</span><span className="max-xl:hidden">Shown on the right</span></> : "Open →"}</span>
      </div>
    </button>
  );
}

/* ================================================================== result card */

function ResultPlaceholder() {
  return (
    <Card title="Result">
      <Empty icon={<Zap className="h-5 w-5" />}>Run a scenario from the chat. The result card shows the cost for Elia, overloaded lines, curtailment, price change per zone, unserved energy and CO2, each with its unit, definition and engine.</Empty>
    </Card>
  );
}

function ResultCard({ r, elapsed, onChanged, onShowData }: { r: ScenarioResult; elapsed?: number | null; onChanged: (r: ScenarioResult) => void; onShowData: () => void }) {
  const inputs = r.inputs_used ?? ((r.spec as { inputs_used?: string[] }).inputs_used ?? []);
  const sites = r.extra?.sites ?? [];
  const assumptions = r.assumptions ?? r.load_flow?.assumptions ?? [];
  const limitations = r.limitations ?? r.load_flow?.limitations ?? [];
  const o = r.outputs;
  const cost = o.elia_cost_eur;
  const over = o.overloaded_lines;
  const prices = o.price_change_eur_mwh?.value;
  const [showBreakdown, setShowBreakdown] = useState(false);
  const missing = "Not produced for this scenario: the engine that computes it is not part of this run.";
  const canConfirm = r.badge !== "confirmed" && r.zonal?.confirmable !== false;
  const pending = r.pypsa_status && r.pypsa_status !== "done" && r.pypsa_status !== "failed";
  const zonalHint = pending ? "PyPSA run in progress" : canConfirm ? "Confirm with PyPSA to get this" : "not in the zonal model for this scenario";
  return (
    <Card
      title="Result"
      subtitle={<span className="flex flex-wrap items-center gap-1.5"><TypeChip type={r.type} /><ScenarioBadge badge={r.badge} text={r.badge_text} /><OriginBadge o="model" />{r.pypsa_status && r.badge !== "confirmed" && <Badge tone="blue" title={r.pypsa_error ?? "Zonal PyPSA confirmation run"}>PyPSA {r.pypsa_status}</Badge>}{r.parent_id != null && <Badge><GitBranch className="mr-0.5 inline h-3 w-3" />follow-up</Badge>}<span className="text-faint">{r.engines.join(" · ")}</span></span>}
      actions={<ResultActions r={r} onChanged={onChanged} />}>
      {elapsed != null && (
        <p className="mb-1.5 inline-flex items-center gap-1 rounded-full bg-accent/10 px-2 py-0.5 text-[11px] font-medium text-accent" title="Time from opening the event to this result: scenario drafted, grid load flow run, costs and actions computed.">
          <Zap className="h-3 w-3" />Event to impact in {elapsed.toFixed(1)} s
        </p>
      )}
      <h3 className="text-[15px] font-semibold leading-snug">{r.title}</h3>
      <p className="mt-1 text-[13px] leading-snug">{r.headline}</p>
      {r.explanation && r.explanation !== r.headline && (
        <p className="mt-1 text-[12px] text-muted"><Sparkles className="mr-1 inline h-3.5 w-3.5 text-accent" />{r.explanation}</p>
      )}
      {r.actions?.actions?.length ? <ActionList a={r.actions} /> : null}
      <div className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-3">
        <Kpi label="Cost for Elia" value={cost?.value != null ? eur(cost.value) : "—"} unit={cost?.value != null ? (cost.value === 0 ? `no operating cost over ${hours(r)}` : `${cost.unit} over ${hours(r)}`) : "needs a grid load flow (outages, large loads)"}
          definition={cost?.definition ?? "Redispatch + unserved energy at VoLL + reinforcement annuity over the scenario duration (elia-cost). " + missing} tone={cost?.value ? "warn" : null} />
        <Kpi label="Overloaded lines" value={over?.value != null ? over.value.length : "—"} unit={over?.baseline_count != null ? `new, on top of ${over.baseline_count} in the baseline` : "new vs the baseline"}
          definition={over?.definition ?? missing} tone={over?.value?.length ? "warn" : null} />
        <Kpi label="Curtailment" value={fmtOut(o.curtailment_mwh)} unit={o.curtailment_mwh?.value != null ? (o.curtailment_mwh.value === 0 ? `${o.curtailment_mwh.unit}: winter base week, no renewable surplus` : o.curtailment_mwh.unit) : zonalHint} definition={o.curtailment_mwh?.definition ?? `Renewable energy that could not be used. ${missing}`} />
        <Kpi label="Price change" value={prices ? signed(prices.BE ?? Object.values(prices)[0]) : "—"}
          unit={prices ? `${o.price_change_eur_mwh?.unit ?? "EUR/MWh"} in ${prices.BE != null ? "BE" : Object.keys(prices)[0]}` : zonalHint}
          definition={o.price_change_eur_mwh?.definition ?? `Change in the average zonal day-ahead price vs the base case. ${missing}`} />
        <Kpi label="Unserved energy" value={fmtOut(o.unserved_mwh)} unit={o.unserved_mwh?.value != null ? o.unserved_mwh.unit : "MWh"} definition={o.unserved_mwh?.definition ?? missing}
          tone={o.unserved_mwh?.value ? "crit" : null} />
        <Kpi label="CO2" value={o.co2_t?.value != null ? signed(o.co2_t.value) : "—"} unit={o.co2_t?.value != null ? `${o.co2_t.unit} vs base` : zonalHint} definition={o.co2_t?.definition ?? `Change in power-sector CO2 vs the base case. ${missing}`} />
        {o.tariff_eur_mwh?.value != null && <Kpi label="Tariff effect" value={signed(o.tariff_eur_mwh.value, 2)} unit={o.tariff_eur_mwh.unit} definition={o.tariff_eur_mwh.definition} />}
        {o.elia_cost_eur?.reinforcement_capex_eur ? <Kpi label="One-off grid capex" value={eur(o.elia_cost_eur.reinforcement_capex_eur)} unit="EUR, one-off investment" definition="Capital cost of grid works this scenario triggers: new connection substations for large loads and upgrades of overloaded lines (ACER unit costs). It is not in the operating cost for Elia; it reaches customers through the tariff effect." /> : null}
        {r.extra_kpis?.map((x) => <Kpi key={x.label} label={x.label} value={x.value} unit={x.unit} definition={x.definition} />)}
      </div>

      {o.price_change_eur_mwh?.formula && <p className="mt-1.5 text-[11px] text-faint">Price change: {o.price_change_eur_mwh.formula}</p>}
      {sites.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-faint">New load sites</p>
          <table className="w-full text-[12px]">
            <thead className="text-left text-[10.5px] text-faint"><tr><th className="py-0.5">Site</th><th>Connected to</th><th className="text-right">MW</th><th className="text-right">Drawn MW</th><th className="pl-3">Land check</th></tr></thead>
            <tbody>
              {sites.map((x, i) => {
                const land = typeof x.land === "string" ? x.land : x.land?.flag ?? x.land?.note ?? (x.land?.inside_natura2000 ? "inside Natura 2000" : null);
                const bad = typeof x.land === "object" && !!x.land?.inside_natura2000;
                return (
                  <tr key={`${x.name}-${i}`} className="border-t border-line/60 align-top">
                    <td className="py-0.5 pr-2">{x.name}</td><td className="pr-2 text-muted">{x.substation ?? "—"}{x.kv ? ` (${x.kv} kV)` : ""}</td>
                    <td className="text-right tabular-nums">{num(x.mw)}</td><td className="text-right tabular-nums">{x.drawn_mw != null ? num(x.drawn_mw) : "—"}</td>
                    <td className={cn("pl-3", bad ? "text-warn" : "text-faint")}>{land ?? "not checked"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {prices && Object.keys(prices).length > 1 && (
        <div className="mt-2 flex flex-wrap gap-1.5 text-[11.5px]">
          <span className="text-faint">Price change per zone ({o.price_change_eur_mwh?.unit}):</span>
          {Object.entries(prices).map(([z, v]) => <Badge key={z}>{z} {signed(v)}</Badge>)}
        </div>
      )}

      {cost?.breakdown?.length ? (
        <div className="mt-3 rounded-md border border-line">
          <button className="flex w-full items-center justify-between px-2.5 py-1.5 text-[12px] font-medium" onClick={() => setShowBreakdown((x) => !x)}>
            How the cost for Elia is built ({r.engines.find((e) => e.startsWith("elia-cost")) ?? "elia-cost"})<span className="text-faint">{showBreakdown ? "Hide" : "Show"}</span>
          </button>
          {showBreakdown && (
            <table className="w-full border-t border-line text-[11.5px]">
              <tbody>
                {cost.breakdown.map((b, i) => (
                  <tr key={`${b.item}-${i}`} className="border-b border-line/60 last:border-0 align-top">
                    <td className="px-2.5 py-1 font-medium">{b.item}</td>
                    <td className="py-1 text-right tabular-nums">{b.value != null ? eur(b.value) : "—"}</td>
                    <td className="px-2.5 py-1 text-muted">{b.formula}<span className="block text-[10.5px] text-faint">{b.source}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      {over?.value?.length ? (
        <div className="mt-3">
          <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-faint">Lines pushed over their rating</p>
          <table className="w-full text-[12px]">
            <thead className="text-left text-[10.5px] text-faint"><tr><th className="py-0.5">Line</th><th>kV</th><th className="text-right">Baseline %</th><th className="text-right">Scenario %</th></tr></thead>
            <tbody>
              {over.value.slice(0, 8).map((l, i) => (
                <tr key={`${l.name}-${i}`} className="border-t border-line/60">
                  <td className="py-0.5 pr-2">{l.name}</td><td>{l.kv ?? "—"}</td>
                  <td className="text-right tabular-nums">{l.base_loading_pct != null ? Math.round(l.base_loading_pct) : "—"}</td>
                  <td className="text-right font-medium tabular-nums text-crit">{Math.round(l.loading_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {inputs.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1 text-[11px]">
          <span className="text-faint">Reference data used:</span>
          {inputs.map((k) => <Badge key={k}>{k.replace(/_/g, " ")}</Badge>)}
          <button className="ml-1 text-accent hover:underline" onClick={onShowData}>See the data →</button>
        </div>
      )}
      <details className="mt-3 text-[11.5px]">
        <summary className="cursor-pointer text-muted">Scenario inputs and where they came from</summary>
        <ParamList params={paramsOf(r)} />
      </details>
      {r.notes?.length ? <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-muted">{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul> : null}
      {(assumptions.length || limitations.length) ? (
        <details className="mt-1.5 text-[11px] text-faint">
          <summary className="cursor-pointer text-muted">Assumptions and limitations</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">{[...assumptions, ...limitations].map((a, i) => <li key={i}>{a}</li>)}</ul>
        </details>
      ) : null}
      <p className="mt-2 flex items-start gap-1 text-[10.5px] text-faint"><Info className="mt-px h-3 w-3 shrink-0" />Model output for screening, not an Elia measurement. Claude drafts and explains; every number comes from the engines named above.</p>
    </Card>
  );
}

function ActionList({ a }: { a: ScenarioActions }) {
  return (
    <div className="mt-3 rounded-md border border-line">
      <div className="flex items-center justify-between border-b border-line px-2.5 py-1.5">
        <p className="text-[12px] font-semibold">What to do</p>
        <span className="text-[10.5px] text-faint" title={a.definition}>{a.version}{a.gated ? " · evidence gate on" : ""}</span>
      </div>
      <ol className="divide-y divide-line/60">
        {a.actions.map((x) => (
          <li key={x.rank} className="flex items-start gap-2 px-2.5 py-1.5 text-[12px]">
            <span className={cn("mt-px w-4 shrink-0 text-right font-semibold tabular-nums", x.kind === "verify" ? "text-warn" : "text-accent")}>{x.rank}</span>
            <div className="min-w-0 flex-1">
              <p className="leading-snug">{x.action}</p>
              <p className="mt-0.5 text-[10.5px] text-faint">{x.owner} · {x.horizon_label}{x.why.length ? ` · ${x.why.join("; ")}` : ""}</p>
            </div>
            <span className="shrink-0 text-right tabular-nums" title={x.eur_basis}>
              {x.eur_at_stake != null ? <span className="font-medium">{eur(x.eur_at_stake)}</span> : <span className="text-faint">—</span>}
              <span className="block text-[10px] text-faint">at stake</span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function ResultActions({ r, onChanged }: { r: ScenarioResult; onChanged: (r: ScenarioResult) => void }) {
  const [state, setState] = useState<string | null>(null);
  const local = String(r.id).startsWith("local-");
  const confirm = async () => {
    setState("Queuing PyPSA…");
    try {
      if (!local) {
        const x = await api<ScenarioResult | { status: string; dispatch?: string }>(`scenarios/${encodeURIComponent(String(r.id))}/confirm`, { body: {} });
        if ("outputs" in x) onChanged(x);
        setState("status" in x ? `PyPSA run ${x.status}${x.dispatch ? ` (${x.dispatch})` : ""}` : "PyPSA run queued");
      } else {
        const spec = r.spec as { params?: Record<string, unknown>; duration_hours?: number; conditions?: string };
        const q = await api<{ status: string; dispatch?: string }>("risk/scenario/pypsa", { body: { ...spec.params, duration_hours: spec.duration_hours, conditions: spec.conditions, title: r.title.slice(0, 300) } });
        setState(`PyPSA run ${q.status}${q.dispatch ? `: ${q.dispatch}` : ""}. Results appear in Project Risk Radar → Scenario lab.`);
      }
    } catch (e) { setState((e as Error).message); }
  };
  const share = async () => {
    try { await api(`scenarios/${encodeURIComponent(String(r.id))}/share`, { body: {} }); setState("Shared with your department."); onChanged({ ...r, shared: true }); }
    catch (e) { setState((e as Error).message); }
  };
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-1.5">
        {r.badge !== "confirmed" && r.zonal?.confirmable !== false && !r.pypsa_status && <Button size="sm" onClick={() => void confirm()} title="Run this exact scenario through the zonal PyPSA model (a few minutes on GitHub Actions)">Confirm with PyPSA</Button>}
        {!local && <Button size="sm" onClick={() => void share()} disabled={r.shared}><Share2 className="h-3.5 w-3.5" />{r.shared ? "Shared" : "Share"}</Button>}
      </div>
      {state && <span className="max-w-[260px] text-right text-[10.5px] text-muted">{state}</span>}
    </div>
  );
}

/* ================================================================== map */

function ScenarioMap({ r }: { r: ScenarioResult | null }) {
  const grid = useApi<{ lines?: GeoJSON.FeatureCollection }>("infra/grid", { staleTime: Infinity });
  const { lines, points } = useMemo(() => {
    if (!r) return { lines: [] as ImpactLine[], points: [] as ImpactPoint[] };
    const toImpact = (l: OverloadedLine, i: number): ImpactLine | null => l.coords?.length ? {
      id: l.id ?? -1 - i, name: l.name, coords: l.coords, delta_mw: l.delta_mw ?? 0, risk_loading_pct: l.loading_pct, out_of_service: !!l.out_of_service,
    } : null;
    const seen = new Set<string>();
    const ls = [...(r.flow_changes ?? []), ...(r.outputs.overloaded_lines?.value ?? [])].map(toImpact).filter((x): x is ImpactLine => {
      if (!x) return false;
      const k = `${x.id}-${x.name}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    const sites = (r.extra?.sites ?? []).map((x) => ({ lon: x.lon, lat: x.lat, label: `${x.name}: ${x.mw} MW`, kind: "event" as const }));
    return { lines: ls, points: [...(r.lost_points ?? []).map((p) => ({ ...p, kind: "lost" as const })), ...sites] };
  }, [r]);
  // Price and policy shocks are zonal: no line flows or sites to draw, so the map gives way to the result card.
  if (r && !lines.length && !points.length) return null;
  return (
    <Card title="Grid impact" subtitle="Red = over its typical rating · amber = more flow · cyan = less flow · dashed = out of service. Click a line." bodyClass="p-0">
      <div className="relative h-[420px]">
        <ImpactMap grid={grid.data?.lines} lines={lines} points={points} />
        {r && !lines.length && (
          <div className="pointer-events-none absolute inset-x-0 top-3 mx-auto w-fit rounded-md bg-panel/90 px-3 py-1.5 text-[11.5px] text-muted">No modelled line flow changes enough to draw for this scenario.</div>
        )}
      </div>
    </Card>
  );
}

/* ================================================================== history */

function HistoryPanel({ items, error, selectedId, onOpen }: { items: HistoryItem[] | null; error: string | null; selectedId: string | number | null; onOpen: (h: HistoryItem) => void }) {
  const tree = useMemo(() => {
    const list = items ?? [];
    const ids = new Set(list.map((x) => String(x.id)));
    const kids = new Map<string, HistoryItem[]>();
    for (const x of list) {
      const p = x.parent_id != null && ids.has(String(x.parent_id)) ? String(x.parent_id) : "root";
      kids.set(p, [...(kids.get(p) ?? []), x]);
    }
    return kids;
  }, [items]);
  const render = (parent: string, depth: number): React.ReactNode => (tree.get(parent) ?? []).map((h) => (
    <div key={String(h.id)}>
      <button onClick={() => onOpen(h)} style={{ paddingLeft: 8 + depth * 16 }} title={h.headline ?? undefined}
        className={cn("flex w-full items-center gap-1.5 rounded py-1 pr-2 text-left text-[12px] hover:bg-panel-2", String(selectedId) === String(h.id) && "bg-accent/10")}>
        {depth > 0 && <CornerDownRight className="h-3 w-3 shrink-0 text-faint" />}
        <TypeChip type={h.type} />
        <span className="min-w-0 flex-1 truncate">{h.message && depth > 0 ? h.message : h.title}</span>
        {h.shared && <Badge tone="blue">shared</Badge>}
        <span className="shrink-0 text-[10.5px] text-faint">{ago(h.created_at)}</span>
      </button>
      {render(String(h.id), depth + 1)}
    </div>
  ));
  return (
    <Card title={<span className="flex items-center gap-1.5"><History className="h-4 w-4 text-muted" />Your scenarios</span>}
      subtitle={usingFallback() ? "Saved in this browser until the scenario engine is live; then saved to your account and shareable with your department." : "Saved to your account. Follow-ups are nested under the scenario they came from."}>
      {error ? <p className="text-[12px] text-warn">{error}</p> : items == null ? <p className="text-[12px] text-faint">Loading…</p> : items.length ? (
        <div className="max-h-72 overflow-y-auto">{render("root", 0)}</div>
      ) : <p className="text-[12px] text-faint">No scenarios yet. Run one from the chat and it appears here.</p>}
    </Card>
  );
}

/* ================================================================== formatting (display only) */

function num(v: number) { return v.toLocaleString(undefined, { maximumFractionDigits: 0 }); }
function signed(v: number | undefined | null, digits = 1) {
  if (v == null) return "—";
  return `${v > 0 ? "+" : ""}${v.toLocaleString(undefined, { maximumFractionDigits: digits })}`;
}
function fmtOut(o: { value: number | null } | null | undefined) { return o?.value != null ? num(o.value) : "—"; }
function hours(r: ScenarioResult) {
  const ph = r.outputs.elia_cost_eur?.period_hours;
  if (ph === 8760) return "a year";
  const h = Number(ph ?? (r.spec as { duration_hours?: number }).duration_hours ?? 0);
  if (!h) return "the scenario";
  return h % 168 === 0 ? `${h / 168} week${h === 168 ? "" : "s"}` : h % 24 === 0 ? `${h / 24} day${h === 24 ? "" : "s"}` : `${h} h`;
}

