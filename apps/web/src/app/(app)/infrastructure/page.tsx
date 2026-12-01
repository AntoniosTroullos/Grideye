"use client";

import { useApi } from "@/lib/api";
import { num } from "@/lib/format";
import { EventFeed } from "@/components/events";
import { EngineeringScenario } from "@/components/engineering";
import { MarketPanel } from "@/components/market-panel";
import { C, hourFmt, SeriesChart } from "@/components/charts";
import { Card, Kpi, Meter, OriginBadge, Page, Q } from "@/components/ui";

type Base = { engine: string; model: string; resolution: string; limitations: string[]; kpis: Record<string, number>; series: Record<string, number>[]; lines: { id: number; name: string; capacity_mw: number; max_loading_pct: number; mean_flow_mw: number }[] };
type Asset = { properties: { id: number; name: string; asset_type: string; capacity_mw: number | null; voltage_kv: number | null; status: string; data_origin: string; bus: string } };

export default function InfrastructurePage() {
  const base = useApi<Base>("engineering/baseline");
  const layers = useApi<{ assets: { features: Asset[] } }>("map/layers?layers=assets");
  return (
    <Page title="Infrastructure & Grid" subtitle="Live public market data for Belgium and Germany, plus a synthetic network model for scenario analysis (model outputs, not Elia or 50Hertz measurements).">
      <div className="mb-4"><MarketPanel /></div>
      <Q q={base} rows={4}>
        {(b) => (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
              <Kpi label="Peak load" value={num(b.kpis.peak_load_mw)} unit="MW · model" definition="Maximum total demand over the representative day" />
              <Kpi label="Energy generated" value={num(b.kpis.energy_generated_mwh)} unit="MWh/day · model" />
              <Kpi label="Losses" value={num(b.kpis.losses_mwh, 1)} unit="MWh/day · indicative" definition="Quadratic loss estimate on a lossless DC flow" />
              <Kpi label="Curtailment" value={num(b.kpis.curtailment_mwh, 1)} unit="MWh/day" />
              <Kpi label="Max line loading" value={num(b.kpis.max_line_loading_pct, 1)} unit="% of rating" tone={b.kpis.max_line_loading_pct > 90 ? "crit" : b.kpis.max_line_loading_pct > 75 ? "warn" : null} />
              <Kpi label="Avg headroom" value={num(b.kpis.avg_line_headroom_mw)} unit="MW per line" definition="Proxy for available transfer capacity" />
            </div>
            <div className="grid gap-4 xl:grid-cols-2">
              <Card title="Load, generation and losses" subtitle={`${b.model} · ${b.resolution} · ${b.engine}`}>
                <SeriesChart data={b.series} xFmt={hourFmt} height={230} series={[{ key: "load_mw", label: "Load (MW)", color: C.cyan }, { key: "generation_mw", label: "Generation (MW)", color: C.accent, dashed: true }, { key: "curtailment_mw", label: "Curtailment (MW)", color: C.warn }]} />
                <ul className="mt-2 list-disc pl-4 text-[11px] text-faint">{b.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
              </Card>
              <Card title="Line loading" subtitle="Peak loading over the day, % of thermal rating">
                <ul className="space-y-1.5">{[...b.lines].sort((x, y) => y.max_loading_pct - x.max_loading_pct).map((l) => (
                  <li key={l.id} className="grid grid-cols-[1fr_120px_56px] items-center gap-2 text-[12px]"><span className="truncate">{l.name}</span><Meter value={l.max_loading_pct} tone={l.max_loading_pct > 90 ? "crit" : l.max_loading_pct > 75 ? "warn" : "cyan"} /><span className="text-right tabular-nums">{num(l.max_loading_pct, 1)}%</span></li>))}</ul>
              </Card>
            </div>
          </div>
        )}
      </Q>
      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <EngineeringScenario />
        <Card title="Assets" subtitle="Synthetic substations, storage and generation" bodyClass="p-0">
          <Q q={layers}>
            {(d) => (
              <table className="w-full text-[12px]"><thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Asset</th><th className="font-medium">Type</th><th className="font-medium">Bus</th><th className="text-right font-medium">Capacity</th><th className="px-3.5 font-medium">Status</th></tr></thead>
                <tbody>{d.assets.features.map(({ properties: a }) => <tr key={a.id} className="border-b border-line last:border-0"><td className="px-3.5 py-1.5">{a.name} <OriginBadge o={a.data_origin} /></td><td className="text-muted">{a.asset_type.replace("_", " ")}</td><td className="font-mono text-[11px] text-muted">{a.bus}</td><td className="text-right tabular-nums">{a.capacity_mw ? `${num(a.capacity_mw)} MW` : a.voltage_kv ? `${num(a.voltage_kv)} kV` : "—"}</td><td className="px-3.5 text-muted">{a.status}</td></tr>)}</tbody></table>
            )}
          </Q>
        </Card>
      </div>
      <Card title="Supply-chain and grid incident signals" className="mt-4" bodyClass="p-0"><EventFeed fixed={{ event_type: "supply_disruption" }} limit={20} /></Card>
    </Page>
  );
}
