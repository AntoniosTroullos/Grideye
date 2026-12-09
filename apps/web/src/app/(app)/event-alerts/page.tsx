"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Download, Printer, Send } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago } from "@/lib/format";
import { Badge, Button, Card, Empty, Kpi, Page, Q, Tabs } from "@/components/ui";
import { EventAlertMap, type AlertLine, type AlertPoint } from "@/components/event-alert-map";

type Factor = { factor: string; points: number | null; reason: string };
type Likelihood = { value: number; band: string; credibility: string; factors: Factor[]; calibrated: boolean };
type Delivery = { key: string; name: string; group: string; channel: "whatsapp" | "call" | "email"; contact: string; why: string };
type Action = { team: string; do: string; by: string };
type Alert = {
  id: string; title: string; date: string; time: string; hours_to_event: number; horizon: string; place: string; country: string; source: string;
  source_url: string | null; event_id: number | null; data_origin: string; likelihood: Likelihood; credibility: string; confirmation: string;
  relevance: { value: number; why: string[] }; severity: { value: number; why: string };
  substation: { name: string; kv: number; km: number } | null; substation_note: string | null;
  routing: { tier: string; channels: string[]; deliveries: Delivery[]; note: string }; actions: Action[];
  hazard: { kind: string; label: string; pct: number; line: { name: string; kv: number } | null; active_hours: number; peak_at: string } | null;
};
type Hazards = {
  tables: { warn_at_pct: number; icing: { temperature: { band: string; base_pct: number }[]; humidity: { band: string; factor: number | string }[];
    wind: { band: string; factor: number }[]; precipitation: string; switch_on: string };
    coverage: { cause: string; rule: string; data: string; simulated: string; status: string }[] };
  forecast_error: string | null;
};
type Board = {
  version: string; generated_at: string; threshold: number; alerts: Alert[];
  counts: { total: number; above_threshold: number; within_24h: number; synthetic: number };
  calibration: { status: string; note: string }; definitions: Record<string, string>; routing_rule: string; hazards: Hazards;
};
type Line = { name: string; kv: number | null; status: string; base_mw: number | null; risk_mw: number; delta_mw: number | null; risk_loading_pct: number };
type Grid = {
  available: boolean; reason?: string; scenario: string; label: string; duration_hours: number;
  load: { country: string; demand_mw: number | null; substation_load_mw: number; unserved_mw: number; unserved_mwh: number; served_after_mw: number | null; definition: string };
  affected_substations: { name: string; kv: number; role: string }[]; affected_lines: Line[]; redispatch_mw: number;
  renewable_outlook: { case: string; at: string; wind_ms: number; ghi_wm2: number; new_overloads: number; unserved_mw: number }[];
  weather_note: string; mitigation: { what: string; detail: string }[]; result: { headline: string };
};
type CostRow = { item: string; eur: number; basis: string; when: string };
type Report = {
  alert_id: string; title: string; when: string; place: string; data_origin: string; paper: string;
  map: { points: AlertPoint[]; lines: AlertLine[] };
  teams: {
    security?: { headline: string; actions: Action[]; parties: Delivery[]; staffing: { guards: number; patrol_vehicles: number; technicians: number; hours: number } };
    grid_ops?: { headline: string; grid: Grid; actions: Action[] };
    finance?: { headline: string; costs: { company: CostRow[]; societal: CostRow[]; note: string; assumptions: { key: string; value: number; definition: string }[] } };
    management?: { headline: string; summary: string[]; decisions: string[] };
  };
};

type Team = "paper" | "security" | "grid_ops" | "finance" | "management";
const SEV = ["neutral", "cyan", "warn", "crit"] as const;
const LABEL_TONE: Record<string, "ok" | "blue" | "warn"> = { confirmed: "ok", reported: "blue", unconfirmed: "warn" };
const CH: Record<string, string> = { whatsapp: "WhatsApp", call: "Phone call", email: "Email" };
const tierLabel = (chs: string[]) => chs.map((c) => CH[c] ?? c).join(" + ");
const eur = (v: number) => `EUR ${v.toLocaleString("en-GB")}`;

function LikelihoodBadge({ l, threshold }: { l: Likelihood; threshold: number }) {
  return (
    <div title={l.factors.map((f) => `${f.points == null ? "" : `${f.points >= 0 ? "+" : ""}${f.points} `}${f.factor}: ${f.reason}`).join("\n")}
      className={cn("w-14 shrink-0 rounded-lg border px-2 py-1 text-center", l.value >= threshold ? "border-warn text-warn" : "border-line text-muted")}>
      <div className="text-lg font-semibold leading-none">{l.value}</div>
      <div className="text-[10px]">/100</div>
    </div>
  );
}

function Table({ head, rows }: { head: string[]; rows: React.ReactNode[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead><tr className="text-left text-muted">{head.map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="py-1.5 pr-3 align-top">{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function ActionList({ actions }: { actions: Action[] }) {
  return actions.length === 0 ? <Empty>No actions for this team.</Empty> : (
    <Table head={["Team", "Action", "By"]} rows={actions.map((a) => [a.team.replace("_", " "), a.do, a.by])} />
  );
}

function HazardTables({ h }: { h: Hazards }) {
  const t = h.tables;
  return (
    <Card title="Weather and grid hazards (grid-hazards-v1)" subtitle={`Rule-based from the 3-day forecast per Elia Group region. A hazard at or above ${t.warn_at_pct} % becomes an event above and is simulated as the nearest line out.${h.forecast_error ? ` ${h.forecast_error}.` : ""}`} className="print:hidden">
      <div className="grid gap-4 lg:grid-cols-3">
        <div><div className="text-xs font-medium text-muted">Icing: base chance by temperature</div><Table head={["Temperature", "Base %"]} rows={t.icing.temperature.map((r) => [r.band, r.base_pct])} /></div>
        <div><div className="text-xs font-medium text-muted">x humidity</div><Table head={["Humidity", "Factor"]} rows={t.icing.humidity.map((r) => [r.band, r.factor])} /></div>
        <div><div className="text-xs font-medium text-muted">x wind</div><Table head={["Wind", "Factor"]} rows={t.icing.wind.map((r) => [r.band, r.factor])} />
          <p className="mt-1 text-[11px] text-faint">{t.icing.precipitation}. Switches on when {t.icing.switch_on}.</p></div>
      </div>
      <div className="mt-4 text-xs font-medium text-muted">Causes of line failure: what is covered and simulated</div>
      <Table head={["Cause", "Rule", "Data", "Simulated as", "Status"]} rows={t.coverage.map((c) => [c.cause, c.rule, c.data, c.simulated,
        <Badge key="s" tone={c.status.startsWith("covered") ? "ok" : c.status === "proposed" ? "warn" : "neutral"}>{c.status}</Badge>])} />
    </Card>
  );
}

function ReportView({ id, demo }: { id: string; demo: boolean }) {
  const [team, setTeam] = useState<Team>("paper");
  const q = useApi<Report>(`risk/event-alerts/${encodeURIComponent(id)}/report?team=all&demo=${demo}`);
  const send = useAction(() => api<{ deliveries: unknown[] }>(`risk/event-alerts/${encodeURIComponent(id)}/dispatch?demo=${demo}`, { method: "POST" }), ["risk/event-alerts/outbox"]);
  return (
    <Q q={q}>{(r) => {
      const g = r.teams.grid_ops?.grid;
      const download = () => {
        const url = URL.createObjectURL(new Blob([r.paper], { type: "text/markdown" }));
        const a = document.createElement("a");
        a.href = url; a.download = `incident-report-${r.alert_id}.md`; a.click(); URL.revokeObjectURL(url);
      };
      return (
        <div className="space-y-4">
          <Card title={r.title} subtitle={`${r.when} · ${r.place}`}
            actions={<div className="flex gap-2 print:hidden">
              <Button size="sm" onClick={() => send.mutate(undefined)} loading={send.isPending} title="Sandbox: logged as simulated, nothing is sent"><Send size={14} /> Run routing (sandbox)</Button>
              <Button size="sm" variant="ghost" onClick={download}><Download size={14} /> .md</Button>
              <Button size="sm" variant="ghost" onClick={() => window.print()}><Printer size={14} /> Print</Button>
            </div>}>
            {r.data_origin === "synthetic" && <div className="mb-3"><Badge tone="warn">SCENARIO DEMONSTRATION · SYNTHETIC</Badge></div>}
            {send.data && <div className="mb-3 text-xs text-muted">{send.data.deliveries.length} deliveries logged as <b>simulated</b> in the outbox. Nothing was sent.</div>}
            <div className="h-80 overflow-hidden rounded-lg border border-line print:hidden"><EventAlertMap points={r.map.points} lines={r.map.lines} /></div>
            <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-faint print:hidden">
              <span>● event (colour = severity)</span><span className="text-[#a78bfa]">● substation to send the team to</span><span>● office</span>
              <span className="text-crit">- - line out</span><span className="text-warn">— overloaded</span><span className="text-cyan">— more flow</span>
            </div>
          </Card>
          <div className="print:hidden">
            <Tabs value={team} onChange={setTeam} tabs={[{ value: "paper", label: "Report paper" }, { value: "security", label: "Security" }, { value: "grid_ops", label: "Grid operations" },
              { value: "finance", label: "Finance" }, { value: "management", label: "Management" }]} />
          </div>
          {team === "paper" && (
            <Card><article className="prose-sm max-w-none space-y-2 text-sm [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:mt-4 [&_h2]:font-semibold [&_h3]:mt-3 [&_h3]:text-sm [&_h3]:font-medium [&_table]:w-full [&_table]:text-xs [&_td]:border-b [&_td]:border-line [&_td]:py-1 [&_td]:pr-2 [&_th]:pr-2 [&_th]:text-left [&_th]:text-muted [&_ul]:list-disc [&_ul]:pl-5 [&_blockquote]:text-warn">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{r.paper}</ReactMarkdown>
            </article></Card>
          )}
          {team === "security" && r.teams.security && (
            <Card title={r.teams.security.headline} subtitle={`Staffing: ${r.teams.security.staffing.guards} guards, ${r.teams.security.staffing.patrol_vehicles} patrol vehicle(s), ${r.teams.security.staffing.technicians} technician(s) for ${r.teams.security.staffing.hours} h (planning assumption)`}>
              <ActionList actions={r.teams.security.actions} />
              <div className="mt-4 text-xs font-medium text-muted">Parties</div>
              <Table head={["Party", "Channel", "Why"]} rows={r.teams.security.parties.map((d) => [d.name, CH[d.channel], d.why])} />
            </Card>
          )}
          {team === "grid_ops" && g && (g.available ? (
            <Card title={g.scenario} subtitle={g.label}>
              <p className="text-sm">{g.result.headline}</p>
              <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
                <Kpi label={`${g.load.country} demand`} value={g.load.demand_mw?.toLocaleString("en-GB") ?? "-"} unit="MW" definition={g.load.definition} />
                <Kpi label="Load at the substation" value={g.load.substation_load_mw.toLocaleString("en-GB")} unit="MW" definition="Net load allocated to the lost substation (load-allocation-v1, model estimate)." />
                <Kpi label="Unserved" value={g.load.unserved_mw.toLocaleString("en-GB")} unit="MW" definition={`Load on substations cut off from the grid; ${g.load.unserved_mwh.toLocaleString("en-GB")} MWh over ${g.duration_hours} h.`} />
                <Kpi label="Above typical ratings" value={g.redispatch_mw.toLocaleString("en-GB")} unit="MW" definition="Sum of flow above the typical rating on newly overloaded lines: a screening estimate of redispatch need." />
              </div>
              <div className="mt-4 text-xs font-medium text-muted">Substations affected</div>
              <Table head={["Substation", "kV", "Effect"]} rows={g.affected_substations.map((s) => [s.name, s.kv, s.role])} />
              <div className="mt-4 text-xs font-medium text-muted">Transmission lines affected</div>
              <Table head={["Line", "kV", "Status", "Before MW", "After MW", "Loading after"]}
                rows={g.affected_lines.map((l) => [l.name, l.kv ?? "", <Badge key="s" tone={l.status === "out of service" ? "crit" : l.status === "overloaded" ? "warn" : "neutral"}>{l.status}</Badge>,
                  l.base_mw ?? "", l.risk_mw, `${l.risk_loading_pct.toFixed(0)}%`])} />
              <div className="mt-4 text-xs font-medium text-muted">Next hour and next day with forecast wind and solar</div>
              {g.renewable_outlook.length ? <Table head={["Case", "Time (UTC)", "Wind m/s", "Solar W/m²", "New overloads", "Unserved MW"]}
                rows={g.renewable_outlook.map((o) => [o.case, o.at.slice(0, 16).replace("T", " "), o.wind_ms, o.ghi_wm2, o.new_overloads, o.unserved_mw])} /> : null}
              <p className="mt-1 text-xs text-faint">{g.weather_note}</p>
              <div className="mt-4 text-xs font-medium text-muted">Mitigation</div>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{g.mitigation.map((m) => <li key={m.what}><b>{m.what}:</b> {m.detail}</li>)}</ul>
              <div className="mt-4 text-xs font-medium text-muted">Actions</div>
              <ActionList actions={r.teams.grid_ops!.actions} />
            </Card>
          ) : <Card><Empty>{g.reason}</Empty></Card>)}
          {team === "finance" && r.teams.finance && (
            <Card title={r.teams.finance.headline} subtitle={r.teams.finance.costs.note}>
              <Table head={["View", "Cost", "EUR", "Basis", "When"]} rows={[
                ...r.teams.finance.costs.company.map((c) => ["Company", c.item, eur(c.eur), c.basis, c.when]),
                ...r.teams.finance.costs.societal.map((c) => ["Societal", c.item, eur(c.eur), c.basis, c.when])]} />
              <div className="mt-4 text-xs font-medium text-muted">Assumptions</div>
              <ul className="mt-1 space-y-0.5 text-xs text-muted">{r.teams.finance.costs.assumptions.map((a) => <li key={a.key}>{a.definition}: <b className="text-fg">{a.value}</b></li>)}</ul>
            </Card>
          )}
          {team === "management" && r.teams.management && (
            <Card title={r.teams.management.headline}>
              <ul className="list-disc space-y-1 pl-5 text-sm">{r.teams.management.summary.map((s) => <li key={s}>{s}</li>)}</ul>
              <div className="mt-4 text-xs font-medium text-muted">Decisions</div>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{r.teams.management.decisions.map((s) => <li key={s}>{s}</li>)}</ul>
            </Card>
          )}
        </div>
      );
    }}</Q>
  );
}

export default function EventAlertsPage() {
  const [demo, setDemo] = useState(true);
  const [pick, setPick] = useState<string | null>(null);
  // Deep link from the pop-up: /event-alerts?pick=<id>
  useEffect(() => { const id = new URLSearchParams(window.location.search).get("pick"); if (id) setPick(id); }, []);
  const q = useApi<Board>(`risk/event-alerts?days=7&demo=${demo}`, { refetchInterval: 10 * 60_000 });
  const box = useApi<{ deliveries: { at: string; title: string; party_name: string; channel: string; status: string }[] }>("risk/event-alerts/outbox");
  return (
    <Page title="Event Alerts" subtitle="Upcoming events with their likelihood, who gets told and how, the grid impact and a report per team."
      actions={<label className="flex items-center gap-2 text-xs text-muted print:hidden"><input type="checkbox" checked={demo} onChange={(e) => { setDemo(e.target.checked); setPick(null); }} /> Show scenario demonstrations</label>}>
      <Q q={q}>{(b) => (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 print:hidden">
            <Kpi label="Upcoming events" value={b.counts.total} unit="events" definition="Events relevant for Elia in the next 7 days: official assembly lists, activist announcements, news." />
            <Kpi label={`Likelihood ${b.threshold}+`} value={b.counts.above_threshold} unit="events" definition={b.routing_rule} />
            <Kpi label="Within 24 h" value={b.counts.within_24h} unit="events" definition="Events starting in the next 24 hours: deploy-level actions." />
            <Kpi label="Calibration" value={b.calibration.status} definition={b.calibration.note} />
          </div>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Card title="Events" subtitle="Likelihood 0-100 (hover for the factors), kept apart from confirmation, relevance and severity." className="print:hidden">
              {b.alerts.length === 0 ? <Empty>No upcoming events relevant for Elia.</Empty> : (
                <ul className="divide-y divide-line">
                  {b.alerts.map((a) => (
                    <li key={a.id}>
                      <button onClick={() => setPick(a.id)} className={cn("flex w-full items-start gap-3 py-2.5 text-left text-sm", pick === a.id && "bg-panel-2")}>
                        <LikelihoodBadge l={a.likelihood} threshold={b.threshold} />
                        <div className="min-w-0 flex-1">
                          <div className="line-clamp-2">{a.title}</div>
                          <div className="mt-0.5 text-xs text-muted">{a.date}{a.time ? ` ${a.time}` : ""} · {a.horizon} · {a.place}</div>
                          <div className="mt-1 flex flex-wrap gap-1.5">
                            {a.data_origin === "synthetic" && <Badge tone="warn">SYNTHETIC</Badge>}
                            <Badge tone={LABEL_TONE[a.confirmation] ?? "warn"}>{a.confirmation.toUpperCase()}</Badge>
                            <Badge tone={SEV[a.severity.value]} title={a.severity.why}>Severity {a.severity.value}</Badge>
                            <Badge tone={SEV[a.relevance.value]} title={a.relevance.why.join("; ")}>Relevance {a.relevance.value}</Badge>
                            {a.hazard && <Badge tone="cyan">{a.hazard.label}</Badge>}
                            <Badge tone={a.routing.tier === "email" ? "neutral" : "accent"} title={a.routing.note}>{tierLabel(a.routing.channels)}</Badge>
                          </div>
                          {a.substation && <div className="mt-1 text-[11px] text-faint">Substation {a.substation.name} ({a.substation.kv} kV), {a.substation.km} km{a.substation_note ? ` · ${a.substation_note}` : ""}</div>}
                          {a.event_id && <Link href={`/events/${a.event_id}`} className="text-[11px] underline decoration-dotted" onClick={(e) => e.stopPropagation()}>Source event</Link>}
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <div>{pick ? <ReportView key={`${pick}-${demo}`} id={pick} demo={demo} /> : <Card><Empty>Pick an event to see its grid impact and team reports.</Empty></Card>}</div>
          </div>
          <Card title="Outbox (sandbox)" subtitle="What the routing would have sent. Simulated only: no message, call or email leaves GridEye." className="print:hidden">
            <Q q={box}>{(o) => o.deliveries.length === 0 ? <Empty>Nothing routed yet.</Empty> : (
              <Table head={["When", "Event", "Party", "Channel", "Status"]} rows={o.deliveries.slice(0, 20).map((d) => [ago(d.at), d.title, d.party_name, CH[d.channel] ?? d.channel, d.status])} />
            )}</Q>
          </Card>
          <HazardTables h={b.hazards} />
          <Card title="Definitions" className="print:hidden">
            <ul className="space-y-1 text-xs text-muted">{Object.entries(b.definitions).map(([k, v]) => <li key={k}><b className="text-fg">{k}:</b> {v}</li>)}</ul>
          </Card>
        </div>
      )}</Q>
    </Page>
  );
}
