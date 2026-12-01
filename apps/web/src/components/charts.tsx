"use client";

import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export const C = { cyan: "#22c3d6", blue: "#4f8cff", accent: "#8b7cf6", ok: "#3fb950", warn: "#e3a33b", crit: "#f05252", grid: "#1d2739", axis: "#5f6b80" };
const tip = { contentStyle: { background: "#0c1220", border: "1px solid #2a3650", borderRadius: 6, fontSize: 12 }, labelStyle: { color: "#8f9bb0" }, itemStyle: { color: "#e5eaf2" } };
const ax = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const;

export function TimelineChart({ data, height = 140 }: { data: { date: string; events: number }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 6, right: 4, left: -24, bottom: 0 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey="date" {...ax} tickFormatter={(d: string) => d.slice(5)} minTickGap={24} />
        <YAxis {...ax} allowDecimals={false} />
        <Tooltip {...tip} />
        <Area type="monotone" dataKey="events" name="Events / day" stroke={C.cyan} fill={C.cyan} fillOpacity={0.15} strokeWidth={1.5} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function HBar({ data, x, y, height, unit, color = C.blue }: { data: Record<string, unknown>[]; x: string; y: string; height?: number; unit?: string; color?: string }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(120, data.length * 26 + 20)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={C.grid} horizontal={false} />
        <XAxis type="number" {...ax} unit={unit ? ` ${unit}` : undefined} />
        <YAxis type="category" dataKey={y} {...ax} width={150} />
        <Tooltip {...tip} cursor={{ fill: "#ffffff08" }} />
        <Bar dataKey={x} fill={color} radius={[0, 3, 3, 0]} barSize={14} name={unit ?? x} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function SeriesChart({ data, series, height = 200, xKey = "t", xFmt }: { data: Record<string, number>[]; series: { key: string; label: string; color: string; dashed?: boolean }[]; height?: number; xKey?: string; xFmt?: (v: number) => string }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 8, left: -8, bottom: 0 }}>
        <CartesianGrid stroke={C.grid} vertical={false} />
        <XAxis dataKey={xKey} {...ax} tickFormatter={xFmt} minTickGap={30} />
        <YAxis {...ax} />
        <Tooltip {...tip} labelFormatter={(v) => (xFmt ? xFmt(Number(v)) : String(v))} />
        <Legend wrapperStyle={{ fontSize: 11, color: C.axis }} />
        {series.map((s) => <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={s.color} dot={false} strokeWidth={1.6} strokeDasharray={s.dashed ? "4 3" : undefined} />)}
      </LineChart>
    </ResponsiveContainer>
  );
}

export const hourFmt = (t: number) => { const h = Math.floor(t); const m = Math.round((t - h) * 60); return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`; };
