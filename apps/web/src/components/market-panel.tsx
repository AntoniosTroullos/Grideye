"use client";

import { useState } from "react";
import { Area, ComposedChart, CartesianGrid, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { RefreshCw } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { useToast } from "@/components/toast";
import { C } from "@/components/charts";
import { Badge, Button, Card, Empty, Kpi, OriginBadge, Q, Tabs } from "@/components/ui";

type K = { value: number | null; unit: string; definition: string };
type Overview = {
  country: string; available: boolean; data_origin: string; attribution: string; license_notes: string[]; last_observed_at: string | null; stale: boolean;
  last_run: { status: string; finished_at: string | null; error: string | null } | null;
  kpis: Record<"avg_price" | "min_price" | "max_price" | "avg_load" | "renewable_share" | "net_imports", K>;
  hourly: Record<string, number | string>[]; groups: string[];
};

const GROUP: Record<string, { label: string; color: string }> = {
  nuclear: { label: "Nuclear", color: "#a78bfa" }, gas: { label: "Gas", color: "#f59e0b" }, coal: { label: "Coal & lignite", color: "#78716c" }, oil: { label: "Oil", color: "#57534e" },
  biomass: { label: "Biomass", color: "#65a30d" }, hydro: { label: "Hydro", color: "#3b82f6" }, wind_onshore: { label: "Wind onshore", color: "#22d3ee" },
  wind_offshore: { label: "Wind offshore", color: "#0e7490" }, solar: { label: "Solar", color: "#facc15" }, geothermal: { label: "Geothermal", color: "#f97316" },
  other: { label: "Other", color: "#64748b" }, storage_discharge: { label: "Storage discharge", color: "#94a3b8" },
};
const tip = { contentStyle: { background: "#0c1220", border: "1px solid #2a3650", borderRadius: 6, fontSize: 12 }, labelStyle: { color: "#8f9bb0" }, itemStyle: { color: "#e5eaf2" } };
const ax = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const;
const tFmt = (t: string) => { const d = new Date(t); return `${d.toLocaleDateString(undefined, { day: "2-digit", month: "short" })} ${String(d.getHours()).padStart(2, "0")}h`; };

/** Real BE/DE market data (Energy-Charts, from ENTSO-E). Labelled live, with source licence and staleness. */
type Market = "BE" | "DE" | "NL" | "FR";
const NAMES: Record<Market, string> = { BE: "Belgium", DE: "Germany", NL: "Netherlands", FR: "France" };

export function MarketPanel({ defaultCountry = "BE" }: { defaultCountry?: Market }) {
  const [country, setCountry] = useState<Market>(defaultCountry);
  const q = useApi<Overview>(`market/overview?country=${country}&days=7`);
  const { me } = useShell();
  const toast = useToast();
  const refresh = useAction(() => api<{ status: string; points: number; error: string | null }>("market/ingest", { method: "POST" }), ["market/"]);
  const canRefresh = me.permissions.includes("ingestion:run");

  return (
    <Card
      title={<span className="flex items-center gap-2">Power market · {NAMES[country]} <OriginBadge o="live" /></span>}
      subtitle="Measured load, generation by fuel, net imports and day-ahead price. Public ENTSO-E data via Energy-Charts, stored hourly."
      actions={
        <div className="flex items-center gap-2">
          <Tabs value={country} onChange={setCountry} tabs={(Object.keys(NAMES) as Market[]).map((c) => ({ value: c, label: c }))} />
          {canRefresh && (
            <Button size="sm" variant="ghost" loading={refresh.isPending} title="Fetch the latest data now"
              onClick={() => refresh.mutate(undefined, { onSuccess: (r) => toast(`Market data ${r.status}: ${r.points} points${r.error ? ` (${r.error})` : ""}`), onError: (e) => toast(String(e), "error") })}>
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      }
    >
      <Q q={q} rows={4}>
        {(d) => !d.available ? (
          <Empty>No market data stored yet.{d.last_run?.error ? ` Last fetch: ${d.last_run.error}.` : " It is fetched daily; an administrator can fetch it now."}</Empty>
        ) : (
          <div className="space-y-3">
            {d.stale && <Badge tone="warn">Stale: newest observation {ago(d.last_observed_at)}</Badge>}
            <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
              <Kpi label="Day-ahead price" value={num(d.kpis.avg_price.value, 1)} unit={`${d.kpis.avg_price.unit} · 24 h mean`} definition={d.kpis.avg_price.definition} />
              <Kpi label="Price range" value={`${num(d.kpis.min_price.value, 0)} – ${num(d.kpis.max_price.value, 0)}`} unit={d.kpis.min_price.unit} definition={`${d.kpis.min_price.definition} ${d.kpis.max_price.definition}`} />
              <Kpi label="Load" value={num(d.kpis.avg_load.value, 2)} unit={`${d.kpis.avg_load.unit} · 24 h mean`} definition={d.kpis.avg_load.definition} />
              <Kpi label="Renewable share" value={num(d.kpis.renewable_share.value, 1)} unit={d.kpis.renewable_share.unit} definition={d.kpis.renewable_share.definition} />
              <Kpi label="Net imports" value={num(d.kpis.net_imports.value, 2)} unit={`${d.kpis.net_imports.unit} · 24 h mean`} definition={d.kpis.net_imports.definition} tone={(d.kpis.net_imports.value ?? 0) > 0 ? "warn" : null} />
              <Kpi label="Newest data" value={ago(d.last_observed_at)} unit="since last observation" definition="Age of the newest stored observation. Sources publish with a short delay." />
            </div>
            <ResponsiveContainer width="100%" height={260}>
              <ComposedChart data={d.hourly} margin={{ top: 6, right: 8, left: -8, bottom: 0 }}>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="t" {...ax} tickFormatter={tFmt} minTickGap={50} />
                <YAxis yAxisId="mw" {...ax} tickFormatter={(v: number) => `${Math.round(v / 1000)} GW`} />
                <YAxis yAxisId="eur" orientation="right" {...ax} tickFormatter={(v: number) => `€${v}`} />
                <Tooltip {...tip} labelFormatter={(v) => tFmt(String(v))} formatter={(v, n) => [String(n).includes("price") ? `${num(Number(v), 1)} EUR/MWh` : `${num(Number(v))} MW`, n]} />
                <Legend wrapperStyle={{ fontSize: 11, color: C.axis }} />
                {d.groups.map((g) => <Area key={g} yAxisId="mw" type="monotone" dataKey={g} name={GROUP[g]?.label ?? g} stackId="gen" stroke={GROUP[g]?.color} fill={GROUP[g]?.color} fillOpacity={0.55} strokeWidth={0} isAnimationActive={false} />)}
                <Line yAxisId="mw" type="monotone" dataKey="load" name="Load" stroke="#e5eaf2" dot={false} strokeWidth={1.4} isAnimationActive={false} />
                <Line yAxisId="eur" type="monotone" dataKey="price" name="Day-ahead price" stroke={C.crit} strokeDasharray="4 3" dot={false} strokeWidth={1.3} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
            <p className="text-[11px] text-faint">
              Source: {d.attribution}. Hourly means of stored observations; generation is stacked by fuel.
              {d.license_notes.map((l, i) => <span key={i} className="block">Licence as published by the source: “{l}”</span>)}
            </p>
          </div>
        )}
      </Q>
    </Card>
  );
}
