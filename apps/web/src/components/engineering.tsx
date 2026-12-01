"use client";

import { useState } from "react";
import { Play } from "lucide-react";
import { api } from "@/lib/api";
import { num } from "@/lib/format";
import { useShell } from "./shell-context";
import { C, hourFmt, SeriesChart } from "./charts";
import { Badge, Button, Card, Field, Input, Select } from "./ui";
import { useToast } from "./toast";

export const BUSES = ["BE-COAST", "BE-ANTW", "BE-BRUX", "BE-LIEGE", "BE-HAIN", "DE-ROST", "DE-BERL", "DE-LEIP", "DE-HAMB", "DE-MAGD"];
const KPI_LABEL: Record<string, string> = { peak_load_mw: "Peak load (MW)", energy_generated_mwh: "Energy generated (MWh/day)", losses_mwh: "Losses (MWh/day)", curtailment_mwh: "Curtailment (MWh/day)", max_line_loading_pct: "Max line loading (%)", avg_line_headroom_mw: "Avg line headroom (MW)" };

type Res = {
  engine: string; model: string; resolution: string; assumptions: Record<string, unknown>; limitations: string[];
  baseline_kpis: Record<string, number>; scenario_kpis: Record<string, number>; delta_kpis: Record<string, number>;
  changed_lines: { name: string; baseline_pct: number; scenario_pct: number; delta_pct: number }[]; series: Record<string, number>[]; scenario_id?: number;
};

export function EngineeringScenario({ eventId }: { eventId?: number }) {
  const { me } = useShell();
  const [bus, setBus] = useState("DE-ROST");
  const [mw, setMw] = useState("400");
  const [mode, setMode] = useState("charge");
  const [res, setRes] = useState<Res | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const allowed = me.permissions.includes("engineering:run");
  return (
    <Card title="Network impact scenario" subtitle="Preliminary DC power flow on a synthetic 10-bus model. Indicative only; not an operational study.">
      {!allowed ? <p className="text-[12.5px] text-faint">Running network scenarios requires the Grid Engineering role.</p> : (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Connection bus"><Select value={bus} onChange={setBus} options={BUSES.map((b) => ({ value: b, label: b }))} /></Field>
          <Field label="Added storage (MW)"><Input type="number" min={1} max={5000} value={mw} onChange={(e) => setMw(e.target.value)} className="w-28" /></Field>
          <Field label="Operating pattern"><Select value={mode} onChange={setMode} options={[{ value: "charge", label: "Charge midday, discharge evening" }, { value: "discharge", label: "Discharge evening only" }]} /></Field>
          <Button variant="primary" loading={busy} onClick={async () => { setBusy(true); try { setRes(await api<Res>("engineering/scenario", { body: { bus, added_mw: Number(mw), mode, event_id: eventId ?? null, save: true } })); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); } }}><Play className="h-3.5 w-3.5" />Run</Button>
        </div>
      )}
      {res && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap gap-1"><Badge tone="cyan">{res.engine}</Badge><Badge>{res.model}</Badge><Badge>{res.resolution}</Badge>{res.scenario_id && <Badge tone="ok">saved as scenario #{res.scenario_id}</Badge>}</div>
          <table className="w-full text-[12.5px]">
            <thead className="text-left text-[11px] text-faint"><tr><th className="pb-1 font-medium">KPI</th><th className="text-right font-medium">Baseline</th><th className="text-right font-medium">Scenario</th><th className="text-right font-medium">Change</th></tr></thead>
            <tbody className="tabular-nums">{Object.keys(res.baseline_kpis).map((k) => (
              <tr key={k} className="border-t border-line"><td className="py-1.5">{KPI_LABEL[k] ?? k}</td><td className="text-right">{num(res.baseline_kpis[k], 1)}</td><td className="text-right">{num(res.scenario_kpis[k], 1)}</td>
                <td className={`text-right ${res.delta_kpis[k] > 0 ? "text-warn" : res.delta_kpis[k] < 0 ? "text-ok" : "text-faint"}`}>{res.delta_kpis[k] > 0 ? "+" : ""}{num(res.delta_kpis[k], 1)}</td></tr>))}</tbody>
          </table>
          <SeriesChart data={res.series} xFmt={hourFmt} height={190} series={[{ key: "baseline_curtailment_mw", label: "Curtailment baseline (MW)", color: C.axis, dashed: true }, { key: "scenario_curtailment_mw", label: "Curtailment scenario (MW)", color: C.cyan }, { key: "baseline_losses_mw", label: "Losses baseline (MW)", color: C.warn, dashed: true }, { key: "scenario_losses_mw", label: "Losses scenario (MW)", color: C.accent }]} />
          {res.changed_lines.length > 0 && <div><div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-faint">Lines with changed peak loading</div>
            <ul className="space-y-0.5 text-[12px]">{res.changed_lines.map((l) => <li key={l.name} className="flex justify-between"><span>{l.name}</span><span className="tabular-nums">{l.baseline_pct}% → {l.scenario_pct}% <span className={l.delta_pct > 0 ? "text-warn" : "text-ok"}>({l.delta_pct > 0 ? "+" : ""}{l.delta_pct})</span></span></li>)}</ul></div>}
          <ul className="list-disc pl-4 text-[11px] text-faint">{res.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}
