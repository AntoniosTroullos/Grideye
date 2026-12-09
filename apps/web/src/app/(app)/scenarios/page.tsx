"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Calculator, Play, Plus } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate, num } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { useShell } from "@/components/shell-context";
import { EngineeringScenario } from "@/components/engineering";
import { C } from "@/components/charts";
import { Badge, Button, Card, Field, Input, Modal, OriginBadge, Page, Q, StatusBadge } from "@/components/ui";
import { useToast } from "@/components/toast";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type CapexBreakdown = { baseline_capex_m_eur: number; equipment_shock_m_eur: number; delay_carrying_m_eur: number; mitigation_cost_m_eur: number; total_capex_m_eur: number; overrun_m_eur: number; overrun_pct: number };
type FinRes = { engine_version: string; inputs_hash: string; npv_m_eur: number; irr_pct: number | null; payback_years: number | null; total_capex_m_eur: number; capex_breakdown_m_eur?: CapexBreakdown; disruption_cost_m_eur?: number; baseline: { npv_m_eur: number; irr_pct: number | null; payback_years: number | null }; delta_vs_baseline: { npv_m_eur: number; capex_overrun_m_eur?: number }; cash_flows_m_eur: number[]; exclusions: string[]; sensitivity: { variable: string; change_pct?: number; change_pct_points?: number; npv_m_eur: number }[] };
type Scenario = { id: number; name: string; scenario_type: string; description: string; assumptions: Record<string, number | string>; uncertainties: string[]; alternatives: string[]; evidence: EventSummary[]; created_at: string; data_origin: string; results: { id: number; engine: string; engine_version: string; inputs_hash: string; results: FinRes; created_at: string }[] };

const FIELDS: [string, string, string][] = [
  ["capex_m_eur", "CAPEX", "EUR m"], ["annual_revenue_m_eur", "Annual revenue / allowed return", "EUR m/yr"], ["opex_m_eur_per_year", "OPEX", "EUR m/yr"], ["lifetime_years", "Asset lifetime", "years"],
  ["discount_rate_pct", "Discount rate (WACC)", "%"], ["construction_years", "Construction period", "years"], ["delay_months", "Delay", "months"], ["delay_cost_m_eur_per_month", "Delay cost", "EUR m/month"], ["revenue_escalation_pct", "Revenue escalation", "%/yr"],
  ["equipment_share_pct", "Equipment share", "%"], ["equipment_price_shock_pct", "Equipment price shock", "%"],
];

export default function ScenariosPage() {
  const { me } = useShell();
  const list = useApi<Scenario[]>("scenarios");
  const [sel, setSel] = useState<number | null>(null);
  const [create, setCreate] = useState(false);
  useEffect(() => { if (!sel && list.data?.length) setSel(list.data.find((s) => s.scenario_type !== "engineering")?.id ?? list.data[0].id); }, [list.data, sel]);
  const s = list.data?.find((x) => x.id === sel);
  return (
    <Page title="Strategic Scenarios" subtitle="What-if analysis. Financial metrics come from the deterministic finance-v1 engine; the language model never calculates NPV or IRR."
      actions={me.permissions.includes("scenarios:create") && <Button size="sm" onClick={() => setCreate(true)}><Plus className="h-3.5 w-3.5" />New financial scenario</Button>}>
      <NewScenario open={create} onClose={() => setCreate(false)} onCreated={setSel} />
      <div className="grid gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
        <Card title="Scenarios" bodyClass="p-0">
          <Q q={list} empty="No scenarios yet.">
            {(rows) => <ul>{rows.map((x) => (
              <li key={x.id}><button onClick={() => setSel(x.id)} className={cn("w-full border-l-2 px-3.5 py-2 text-left hover:bg-panel-2", sel === x.id ? "border-accent bg-panel-2" : "border-transparent")}>
                <div className="text-[12.5px] font-medium">{x.name}</div>
                <div className="mt-0.5 flex items-center gap-1 text-[11px] text-faint"><Badge>{x.scenario_type.replace("_", " ")}</Badge>{x.results.length} run(s) · {fmtDate(x.created_at)}</div>
              </button></li>))}</ul>}
          </Q>
        </Card>
        <div className="space-y-4">
          {s && s.scenario_type !== "engineering" && <FinanceScenario key={s.id} s={s} />}
          {s && s.scenario_type === "engineering" && <SavedEngineering s={s} />}
          <EngineeringScenario />
        </div>
      </div>
    </Page>
  );
}

function FinanceScenario({ s }: { s: Scenario }) {
  const { me } = useShell();
  const toast = useToast();
  const [a, setA] = useState<Record<string, string>>(Object.fromEntries(FIELDS.map(([k]) => [k, String(s.assumptions[k] ?? "")])));
  const [live, setLive] = useState<FinRes | null>(s.results.find((r) => r.engine === "finance")?.results ?? null);
  const run = useAction(() => api(`scenarios/${s.id}/run`, { body: {} }), ["scenarios", "dashboards"]);
  const can = me.permissions.includes("finance:calculate");
  const calc = async () => {
    try { setLive(await api<FinRes>("finance/calculate", { body: Object.fromEntries(Object.entries(a).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])) })); }
    catch (e) { toast((e as Error).message, "error"); }
  };
  useEffect(() => { if (!live && can) calc(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const r = live;
  return (
    <>
      <Card title={s.name} subtitle={s.description} actions={<OriginBadge o={s.data_origin} />}>
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <div>
            <div className="grid grid-cols-2 gap-2">
              {FIELDS.map(([k, label, unit]) => <Field key={k} label={`${label} (${unit})`}><Input type="number" step="any" value={a[k]} onChange={(e) => setA({ ...a, [k]: e.target.value })} disabled={!can} /></Field>)}
            </div>
            {can ? (
              <div className="mt-3 flex gap-2">
                <Button size="sm" onClick={calc}><Calculator className="h-3.5 w-3.5" />Recalculate (what-if)</Button>
                <Button size="sm" variant="primary" loading={run.isPending} onClick={() => run.mutate(undefined, { onSuccess: () => toast("Run stored with inputs hash") })}><Play className="h-3.5 w-3.5" />Run & store saved assumptions</Button>
              </div>
            ) : <p className="mt-3 text-[11.5px] text-faint">Financial calculation requires the Strategy & Finance or Executive role.</p>}
            {s.uncertainties.length > 0 && <div className="mt-3"><div className="text-[11px] font-semibold uppercase tracking-wide text-faint">Uncertainties</div><ul className="list-disc pl-4 text-[12px] text-muted">{s.uncertainties.map((u, i) => <li key={i}>{u}</li>)}</ul></div>}
            {s.alternatives.length > 0 && <div className="mt-2"><div className="text-[11px] font-semibold uppercase tracking-wide text-faint">Alternatives</div><ul className="list-disc pl-4 text-[12px] text-muted">{s.alternatives.map((u, i) => <li key={i}>{u}</li>)}</ul></div>}
          </div>
          <div>
            {!r ? <p className="text-[12.5px] text-faint">No result yet. Run the calculation.</p> : (
              <>
                <div className="grid grid-cols-3 gap-2">
                  <Metric label="NPV" v={`${num(r.npv_m_eur, 1)}`} unit="EUR m" base={num(r.baseline.npv_m_eur, 1)} tone={r.npv_m_eur < 0 ? "crit" : "ok"} />
                  <Metric label="IRR" v={r.irr_pct === null ? "n/a" : num(r.irr_pct, 2)} unit="%" base={r.baseline.irr_pct === null ? "n/a" : num(r.baseline.irr_pct, 2)} />
                  <Metric label="Payback" v={r.payback_years === null ? "none" : num(r.payback_years, 1)} unit="years" base={r.baseline.payback_years === null ? "none" : num(r.baseline.payback_years, 1)} />
                </div>
                <p className="mt-2 text-[12px]">Change vs baseline (no delay/shock): <b className={r.delta_vs_baseline.npv_m_eur < 0 ? "text-crit" : "text-ok"}>{r.delta_vs_baseline.npv_m_eur > 0 ? "+" : ""}{num(r.delta_vs_baseline.npv_m_eur, 1)} EUR m NPV</b> · total CAPEX {num(r.total_capex_m_eur, 1)} EUR m</p>
                {r.capex_breakdown_m_eur && r.capex_breakdown_m_eur.overrun_m_eur !== 0 && (
                  <p className="mt-1 text-[11.5px] text-muted">
                    CAPEX breakdown: base {num(r.capex_breakdown_m_eur.baseline_capex_m_eur, 1)}
                    {r.capex_breakdown_m_eur.equipment_shock_m_eur !== 0 ? ` + equip. shock ${num(r.capex_breakdown_m_eur.equipment_shock_m_eur, 1)}` : ""}
                    {r.capex_breakdown_m_eur.delay_carrying_m_eur !== 0 ? ` + delay ${num(r.capex_breakdown_m_eur.delay_carrying_m_eur, 1)}` : ""}
                    {` = ${num(r.capex_breakdown_m_eur.total_capex_m_eur, 1)} EUR m (${r.capex_breakdown_m_eur.overrun_pct >= 0 ? "+" : ""}${num(r.capex_breakdown_m_eur.overrun_pct, 1)}%)`}
                  </p>
                )}
                <div className="mt-2 h-[150px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={r.cash_flows_m_eur.map((v, i) => ({ year: i, v }))} margin={{ top: 4, right: 4, left: -16, bottom: 0 }}>
                      <CartesianGrid stroke={C.grid} vertical={false} /><XAxis dataKey="year" stroke={C.axis} fontSize={10} tickLine={false} axisLine={false} /><YAxis stroke={C.axis} fontSize={10} tickLine={false} axisLine={false} />
                      <Tooltip contentStyle={{ background: "#0c1220", border: "1px solid #2a3650", fontSize: 12 }} formatter={(v) => [`${num(Number(v), 1)} EUR m`, "Cash flow"]} labelFormatter={(l) => `Year ${l}`} />
                      <ReferenceLine y={0} stroke={C.axis} /><Bar dataKey="v" fill={C.blue} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Sensitivity (NPV, EUR m)</div>
                <table className="mt-1 w-full text-[11.5px] tabular-nums"><tbody>{groupSens(r.sensitivity).map(([v, cells]) => <tr key={v} className="border-t border-line"><td className="py-1 text-muted">{v.replace(/_/g, " ")}</td>{cells.map((c, i) => { const d = c.change_pct ?? c.change_pct_points ?? 0; return <td key={i} className="text-right">{d > 0 ? "+" : ""}{d}{c.change_pct === undefined ? " pt" : "%"}: {num(c.npv_m_eur, 0)}</td>; })}</tr>)}</tbody></table>
                <p className="mt-2 text-[11px] text-faint">Engine {r.engine_version} · inputs {r.inputs_hash.slice(0, 12)}… · excludes {r.exclusions.join(", ")}.</p>
              </>
            )}
          </div>
        </div>
      </Card>
      {s.evidence.length > 0 && <Card title="Evidence behind this scenario"><ul className="space-y-1 text-[12.5px]">{s.evidence.map((e) => <li key={e.id} className="flex items-center gap-1.5"><StatusBadge s={e.status} /><Link className="hover:text-blue" href={`/events/${e.id}`}>{e.title}</Link></li>)}</ul></Card>}
      {s.results.length > 0 && <Card title="Stored runs"><ul className="space-y-1 text-[12px]">{s.results.map((x) => <li key={x.id} className="flex justify-between text-muted"><span>{fmtDate(x.created_at, true)} · {x.engine_version}</span><span className="tabular-nums">NPV {num(x.results.npv_m_eur, 1)} · hash {x.inputs_hash.slice(0, 10)}</span></li>)}</ul></Card>}
    </>
  );
}

function groupSens(rows: FinRes["sensitivity"]) {
  const m = new Map<string, FinRes["sensitivity"]>();
  rows.forEach((r) => m.set(r.variable, [...(m.get(r.variable) ?? []), r]));
  return [...m.entries()];
}

function Metric({ label, v, unit, base, tone }: { label: string; v: string; unit: string; base: string; tone?: "crit" | "ok" }) {
  return <div className="rounded-md border border-line p-2.5"><div className="text-[11px] text-faint">{label}</div><div className={cn("text-[20px] font-semibold tabular-nums", tone === "crit" && "text-crit")}>{v}</div><div className="text-[11px] text-faint">{unit} · baseline {base}</div></div>;
}

function SavedEngineering({ s }: { s: Scenario }) {
  const r = s.results[0]?.results as unknown as { delta_kpis: Record<string, number>; limitations: string[] } | undefined;
  return (
    <Card title={s.name} subtitle="Saved engineering scenario">
      {r ? <ul className="text-[12.5px]">{Object.entries(r.delta_kpis).map(([k, v]) => <li key={k} className="flex justify-between border-t border-line py-1"><span>{k.replace(/_/g, " ")}</span><span className="tabular-nums">{v > 0 ? "+" : ""}{num(v, 1)}</span></li>)}</ul> : <p className="text-faint">No result.</p>}
    </Card>
  );
}

function NewScenario({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: number) => void }) {
  const [name, setName] = useState("");
  const [a, setA] = useState<Record<string, string>>({ capex_m_eur: "500", annual_revenue_m_eur: "50", opex_m_eur_per_year: "8", lifetime_years: "30", discount_rate_pct: "6", construction_years: "3", delay_months: "0", delay_cost_m_eur_per_month: "0", revenue_escalation_pct: "0" });
  const toast = useToast();
  const create = useAction(() => api<{ id: number }>("scenarios", { body: { name, scenario_type: "investment", assumptions: Object.fromEntries(Object.entries(a).map(([k, v]) => [k, Number(v)])) } }), ["scenarios"]);
  return (
    <Modal open={open} onClose={onClose} title="New financial scenario" wide>
      <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="mt-3 grid grid-cols-3 gap-2">{FIELDS.map(([k, label, unit]) => <Field key={k} label={`${label} (${unit})`}><Input type="number" step="any" value={a[k]} onChange={(e) => setA({ ...a, [k]: e.target.value })} /></Field>)}</div>
      <div className="mt-4 flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={name.length < 3} loading={create.isPending} onClick={() => create.mutate(undefined, { onSuccess: (r) => { onCreated(r.id); onClose(); toast("Scenario created"); }, onError: (e) => toast((e as Error).message, "error") })}>Create</Button></div>
    </Modal>
  );
}
