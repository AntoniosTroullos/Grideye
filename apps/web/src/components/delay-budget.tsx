"use client";

import { useState } from "react";
import { api, useAction, useApi } from "@/lib/api";
import { num } from "@/lib/format";
import { C } from "@/components/charts";
import { Badge, Button, Card, Field, Input, Kpi, OriginBadge, Q, Select } from "@/components/ui";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type CapexBreakdown = {
  baseline_capex_m_eur: number;
  equipment_shock_m_eur: number;
  delay_carrying_m_eur: number;
  mitigation_cost_m_eur: number;
  total_capex_m_eur: number;
  overrun_m_eur: number;
  overrun_pct: number;
};

type CaseCompact = {
  label: string;
  npv_m_eur: number;
  irr_pct: number | null;
  payback_years: number | null;
  total_capex_m_eur: number;
  delay_months: number;
  equipment_price_shock_pct: number;
  capex_breakdown_m_eur: CapexBreakdown;
};

type DelayImpact = {
  version: string;
  finance_version: string;
  data_origin: string;
  assumptions_origin: string;
  assumptions_note: string;
  project: {
    key: string;
    name: string;
    kind: string;
    stage: string;
    operator: string;
    risk_index: { value: number; level: string; reason: string };
    permit_stage: { value: string; label: string; status: string } | null;
    signal_count: number;
  };
  delay_estimate: {
    version: string;
    delay_months: { base: number; stressed: number; severe: number };
    equipment_price_shock_pct: { base: number; stressed: number; severe: number };
    equipment_shock_reason: string;
    drivers: { driver: string; label: string; months: { base: number; stressed: number; severe: number }; reason: string }[];
    note: string;
  };
  assumptions_used: Record<string, number>;
  financial_impact: {
    engine_version: string;
    inputs_hash: string;
    capex_breakdown_m_eur: CapexBreakdown;
    baseline: CaseCompact;
    risk: CaseCompact;
    mitigated: CaseCompact;
    delta_risk_vs_baseline: {
      npv_m_eur: number;
      npv_loss_m_eur: number;
      irr_pct_points: number | null;
      capex_overrun_m_eur: number;
      overrun_pct: number;
      delay_carrying_m_eur: number;
      equipment_shock_m_eur: number;
    };
    mitigation_analysis: {
      mitigation_cost_m_eur: number;
      delay_reduction_pct: number;
      equip_reduction_pct: number;
      avoided_npv_loss_m_eur: number;
      net_npv_gain_m_eur: number;
      benefit_cost_ratio: number | null;
      recommended: boolean;
      reason: string;
    };
    exclusions: string[];
  };
  weighted_exposure: {
    weight_origin: string;
    weight_note: string;
    baseline_npv_m_eur: number;
    expected_npv_m_eur: number;
    expected_delta_npv_m_eur: number;
    expected_capex_overrun_m_eur: number;
    worst_case: { name: string; delta_npv_m_eur: number; capex_overrun_m_eur: number };
    cases: {
      name: string;
      weight: number;
      delay_months: number;
      equipment_price_shock_pct: number;
      npv_m_eur: number;
      delta_npv_m_eur: number;
      capex_overrun_m_eur: number;
      reason: string;
    }[];
  };
};

const TRACKED_PROJECTS = [
  { value: "ventilus", label: "Ventilus (380 kV West Flanders)" },
  { value: "boucle-du-hainaut", label: "Boucle du Hainaut (380 kV Wallonia)" },
  { value: "princess-elisabeth-island", label: "Princess Elisabeth Island (Offshore Hub)" },
  { value: "nautilus", label: "Nautilus (BE-GB Interconnector)" },
  { value: "tritonlink", label: "TritonLink (BE-DK Interconnector)" },
  { value: "suedostlink", label: "SuedOstLink (50Hertz / TenneT HVDC)" },
];

const DELAY_FIELDS: [string, string, string][] = [
  ["capex_m_eur", "Baseline CAPEX", "EUR m"],
  ["annual_revenue_m_eur", "Annual revenue", "EUR m/yr"],
  ["delay_months", "Estimated delay", "months"],
  ["delay_cost_m_eur_per_month", "Monthly delay cost", "EUR m/mo"],
  ["equipment_share_pct", "Equipment share of CAPEX", "%"],
  ["equipment_price_shock_pct", "Equipment price shock", "%"],
  ["mitigation_cost_m_eur", "Mitigation spend", "EUR m"],
  ["mitigation_delay_reduction_pct", "Delay cut by mitigation", "%"],
];

export function DelayBudgetView({ projectKey, onSelectProject, days }: { projectKey: string; onSelectProject: (k: string) => void; days: string }) {
  const initial = useApi<DelayImpact>(`risk/delay-impact/${projectKey}?days=${days}`);
  const [custom, setCustom] = useState<DelayImpact | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [weightEdits, setWeightEdits] = useState<[string, string, string] | null>(null);
  const recalc = useAction((body: Record<string, unknown>) => api<DelayImpact>("risk/delay-impact", { body }), []);

  const d = custom ?? initial.data;
  const baseAssumptions = initial.data?.assumptions_used ?? {};
  const form: Record<string, string> = Object.fromEntries(
    DELAY_FIELDS.map(([k]) => [k, edits[k] ?? (baseAssumptions[k] !== undefined ? String(baseAssumptions[k]) : "")]),
  );
  const defaultWeights: [string, string, string] =
    initial.data && initial.data.weighted_exposure.cases.length === 3
      ? [
          String(Math.round(initial.data.weighted_exposure.cases[0].weight * 100)),
          String(Math.round(initial.data.weighted_exposure.cases[1].weight * 100)),
          String(Math.round(initial.data.weighted_exposure.cases[2].weight * 100)),
        ]
      : ["50", "35", "15"];
  const weights = weightEdits ?? defaultWeights;
  const wNums = weights.map((w) => Number(w) || 0);
  const wSum = wNums[0] + wNums[1] + wNums[2];

  const runWhatIf = async () => {
    if (wSum <= 0) return;
    const body: Record<string, unknown> = { project_key: projectKey, days: Number(days), weight_origin: "user_assumption" };
    for (const [k] of DELAY_FIELDS) {
      if (form[k] !== undefined && form[k] !== "") body[k] = Number(form[k]);
    }
    body.case_weights = [wNums[0] / wSum, wNums[1] / wSum, wNums[2] / wSum];
    try {
      setCustom(await recalc.mutateAsync(body));
    } catch {
      // Displayed inline via recalc.error
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <Select label="Tracked project" value={projectKey} onChange={onSelectProject} options={TRACKED_PROJECTS} />
        <div className="flex items-center gap-2 text-[11.5px] text-faint">
          <OriginBadge o="model" />
          <span>Deterministic engines: delay-v1 + delay-cost-v1 (no LLM arithmetic)</span>
        </div>
      </div>

      <Q q={initial} rows={6}>
        {() => {
          if (!d) return null;
          const fin = d.financial_impact;
          const bd = fin.capex_breakdown_m_eur;
          const mit = fin.mitigation_analysis;
          const exp = d.weighted_exposure;
          const waterfall = [
            { name: "Baseline CAPEX", value: bd.baseline_capex_m_eur, color: C.blue },
            { name: "Equipment shock", value: bd.equipment_shock_m_eur, color: bd.equipment_shock_m_eur < 0 ? C.ok : C.accent },
            { name: "Delay carrying", value: bd.delay_carrying_m_eur, color: C.warn },
            { name: "Total risk CAPEX", value: bd.total_capex_m_eur, color: bd.overrun_m_eur > 0 ? C.crit : C.ok },
          ];
          return (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Kpi
                  label="Total risk CAPEX"
                  value={`€${num(bd.total_capex_m_eur, 1)}M`}
                  unit={`${bd.overrun_m_eur >= 0 ? "+" : ""}€${num(bd.overrun_m_eur, 1)}M (${bd.overrun_pct >= 0 ? "+" : ""}${num(bd.overrun_pct, 1)}%)`}
                  tone={bd.overrun_m_eur > 0 ? "warn" : null}
                  definition="Baseline CAPEX plus equipment price escalation and monthly schedule-delay carrying cost (delay-cost-v1)."
                />
                <Kpi
                  label="Unmitigated NPV impact"
                  value={`${fin.delta_risk_vs_baseline.npv_m_eur >= 0 ? "+" : ""}€${num(fin.delta_risk_vs_baseline.npv_m_eur, 1)}M`}
                  unit={`NPV €${num(fin.risk.npv_m_eur, 1)}M vs €${num(fin.baseline.npv_m_eur, 1)}M base`}
                  tone={fin.delta_risk_vs_baseline.npv_m_eur < 0 ? "crit" : "ok"}
                  definition="Unlevered pre-tax NPV difference between the risk-delayed/escalated case and the on-schedule baseline."
                />
                <Kpi
                  label="Mitigation BCR"
                  value={mit.benefit_cost_ratio === null ? "n/a" : `${num(mit.benefit_cost_ratio, 2)}x`}
                  unit={`${mit.net_npv_gain_m_eur >= 0 ? "+" : ""}€${num(mit.net_npv_gain_m_eur, 1)}M net NPV`}
                  tone={mit.recommended ? "ok" : "warn"}
                  definition="Gross avoided NPV loss divided by mitigation spend. Recommended when net NPV gain > 0."
                />
                <Kpi
                  label="Expected ΔNPV (weighted)"
                  value={`${exp.expected_delta_npv_m_eur >= 0 ? "+" : ""}€${num(exp.expected_delta_npv_m_eur, 1)}M`}
                  unit={`worst case €${num(exp.worst_case.delta_npv_m_eur, 1)}M (${exp.worst_case.name})`}
                  tone={exp.expected_delta_npv_m_eur < 0 ? "warn" : null}
                  definition={`${exp.weight_note} Sum of explicit user weights times each case's ΔNPV.`}
                />
              </div>

              <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
                <div className="space-y-4">
                  <Card
                    title={`delay-v1 drivers · ${d.project.name}`}
                    subtitle={`Risk index ${d.project.risk_index.value} (${d.project.risk_index.level}) · ${d.project.signal_count} signals · Delay range ${d.delay_estimate.delay_months.base} / ${d.delay_estimate.delay_months.stressed} / ${d.delay_estimate.delay_months.severe} mo`}
                  >
                    <div className="space-y-2 text-[12px]">
                      {d.delay_estimate.drivers.map((dr) => (
                        <div key={dr.driver} className="rounded border border-line p-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium">{dr.label}</span>
                            <Badge tone="warn">+{dr.months.base} / {dr.months.stressed} / {dr.months.severe} mo</Badge>
                          </div>
                          <p className="mt-0.5 text-[11px] text-faint">{dr.reason}</p>
                        </div>
                      ))}
                      <p className="text-[11px] text-faint">{d.delay_estimate.equipment_shock_reason}</p>
                      <p className="text-[11px] text-faint">{d.assumptions_note}</p>
                    </div>
                  </Card>

                  <Card title="What-if assumptions & explicit scenario weights" subtitle="Override illustrative screening defaults with project-specific figures.">
                    <div className="grid grid-cols-2 gap-2">
                      {DELAY_FIELDS.map(([k, label, unit]) => (
                        <Field key={k} label={`${label} (${unit})`}>
                          <Input type="number" step="any" value={form[k] ?? ""} onChange={(e) => setEdits({ ...edits, [k]: e.target.value })} />
                        </Field>
                      ))}
                    </div>
                    <div className="mt-3 border-t border-line pt-2.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wide text-faint">Explicit case weights (%) · Calm / Stressed / Severe (sum {wSum}%)</div>
                      <div className="mt-1.5 grid grid-cols-3 gap-2">
                        {(["Calm %", "Stressed %", "Severe %"] as const).map((lbl, idx) => (
                          <Field key={lbl} label={lbl}>
                            <Input
                              type="number"
                              min={0}
                              max={100}
                              value={weights[idx]}
                              onChange={(e) => {
                                const next: [string, string, string] = [...weights] as [string, string, string];
                                next[idx] = e.target.value;
                                setWeightEdits(next);
                              }}
                            />
                          </Field>
                        ))}
                      </div>
                      <p className="mt-1 text-[10.5px] text-faint">
                        {wSum <= 0 ? "Enter positive weights to calculate weighted exposure." : wSum !== 100 ? `Weights sum to ${wSum}% and will normalize to 100% on recalculate.` : "User assumptions only; GRIDEYE never invents probabilities."}
                      </p>
                    </div>
                    {recalc.error ? <p className="mt-2 text-[11.5px] text-crit">{(recalc.error as Error).message}</p> : null}
                    <div className="mt-3 flex gap-2">
                      <Button size="sm" variant="primary" disabled={wSum <= 0} loading={recalc.isPending} onClick={() => void runWhatIf()}>Recalculate budget &amp; exposure</Button>
                    </div>
                  </Card>
                </div>

                <div className="space-y-4">
                  <Card title="CAPEX overrun breakdown (EUR m)" subtitle="Baseline CAPEX + equipment price escalation + delay carrying cost">
                    <div className="h-[200px]">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={waterfall} margin={{ top: 8, right: 8, left: -10, bottom: 0 }}>
                          <CartesianGrid stroke={C.grid} vertical={false} />
                          <XAxis dataKey="name" stroke={C.axis} fontSize={11} tickLine={false} axisLine={false} />
                          <YAxis stroke={C.axis} fontSize={11} tickLine={false} axisLine={false} />
                          <ReferenceLine y={0} stroke={C.axis} />
                          <Tooltip contentStyle={{ background: "#0c1220", border: "1px solid #2a3650", fontSize: 12 }} formatter={(v) => [`€${num(Number(v), 1)}M`, "Amount"]} />
                          <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                            {waterfall.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </Card>

                  <Card
                    title="Baseline vs Unmitigated Risk vs Mitigated Case"
                    actions={<Badge tone={mit.recommended ? "ok" : "warn"}>{mit.recommended ? "Mitigation recommended" : "Review mitigation cost"}</Badge>}
                    bodyClass="p-0"
                  >
                    <div className="overflow-x-auto">
                      <table className="w-full text-[12px] tabular-nums">
                        <thead className="text-left text-[11px] text-faint">
                          <tr>
                            <th className="px-3.5 py-2">Scenario</th>
                            <th className="text-right">Delay</th>
                            <th className="text-right">Equip. shock</th>
                            <th className="text-right">Total CAPEX</th>
                            <th className="text-right">NPV</th>
                            <th className="px-3.5 text-right">IRR</th>
                          </tr>
                        </thead>
                        <tbody>
                          {[fin.baseline, fin.risk, fin.mitigated].map((c) => (
                            <tr key={c.label} className="border-t border-line">
                              <td className="px-3.5 py-2 font-medium">{c.label}</td>
                              <td className="text-right">{num(c.delay_months, 1)} mo</td>
                              <td className="text-right">{c.equipment_price_shock_pct > 0 ? "+" : ""}{num(c.equipment_price_shock_pct, 1)}%</td>
                              <td className="text-right">€{num(c.total_capex_m_eur, 1)}M</td>
                              <td className={`text-right font-medium ${c.npv_m_eur < 0 ? "text-crit" : ""}`}>€{num(c.npv_m_eur, 1)}M</td>
                              <td className="px-3.5 text-right">{c.irr_pct === null ? "n/a" : `${num(c.irr_pct, 2)}%`}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="border-t border-line px-3.5 py-2 text-[11.5px] text-muted">{mit.reason}</p>
                  </Card>

                  <Card title="Explicit-weight financial exposure" subtitle={`Weight origin: ${exp.weight_origin} · ${exp.weight_note}`} bodyClass="p-0">
                    <div className="overflow-x-auto">
                      <table className="w-full text-[12px] tabular-nums">
                        <thead className="text-left text-[11px] text-faint">
                          <tr>
                            <th className="px-3.5 py-1.5">Case</th>
                            <th className="text-right">Weight</th>
                            <th className="text-right">Delay</th>
                            <th className="text-right">CAPEX overrun</th>
                            <th className="px-3.5 text-right">ΔNPV vs base</th>
                          </tr>
                        </thead>
                        <tbody>
                          {exp.cases.map((c) => (
                            <tr key={c.name} className="border-t border-line">
                              <td className="px-3.5 py-1.5 capitalize font-medium">{c.name}</td>
                              <td className="text-right">{Math.round(c.weight * 100)}%</td>
                              <td className="text-right">{num(c.delay_months, 1)} mo</td>
                              <td className="text-right">{c.capex_overrun_m_eur >= 0 ? "+" : ""}€{num(c.capex_overrun_m_eur, 1)}M</td>
                              <td className={`px-3.5 text-right ${c.delta_npv_m_eur < 0 ? "text-crit" : ""}`}>{c.delta_npv_m_eur >= 0 ? "+" : ""}€{num(c.delta_npv_m_eur, 1)}M</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="border-t border-line px-3.5 py-2 text-[10.5px] text-faint">
                      Engine {d.version} + {fin.engine_version} · hash {fin.inputs_hash.slice(0, 12)}… · excludes {fin.exclusions.join(", ")}.
                    </p>
                  </Card>
                </div>
              </div>
            </div>
          );
        }}
      </Q>
    </div>
  );
}
