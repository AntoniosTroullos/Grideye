"use client";

import { CheckCircle2, AlertTriangle, XCircle, HelpCircle } from "lucide-react";
import { useApi } from "@/lib/api";
import { Badge, Card, Q } from "./ui";

type Cross = { key: string; label: string; unit: string; status: string; sources: string[]; hours: number; relative_diff_pct?: number; mean_abs_diff?: number; bias?: number; reason?: string; note: string; excluded_implausible_hours?: number };
type Validation = {
  version: string; as_of: string; definition: string;
  summary: { verified: number; minor_difference: number; conflict: number; stale: number; out_of_range: number; duplicates: number; duplicates_resolved?: number };
  cross_source: Cross[];
  freshness: { key: string; label: string; status: string; age_hours?: number; max_age_hours: number }[];
  ranges: { pattern: string; unit: string; status: string; out_of_range: number; points: number; allowed: number[] }[];
  duplicates: { check: string; status: string; duplicates?: number; note?: string }[];
};

export const CHECK_TONE: Record<string, "ok" | "warn" | "crit" | "neutral"> = {
  verified: "ok", fresh: "ok", ok: "ok", minor_difference: "warn", stale: "warn", insufficient: "neutral", missing: "warn", conflict: "crit", out_of_range: "crit", duplicates: "warn", resolved: "ok",
};
const ICON = { ok: CheckCircle2, warn: AlertTriangle, crit: XCircle, neutral: HelpCircle };

/** Small status badge for one checked figure (used on dashboard tiles). */
export function CheckBadge({ check }: { check?: { status: string; label: string; reason?: string | null } | null }) {
  if (!check) return null;
  const tone = CHECK_TONE[check.status] ?? "neutral";
  const Icon = ICON[tone];
  return <Badge tone={tone === "neutral" ? "neutral" : tone} title={check.reason ?? undefined}><Icon className="mr-0.5 inline h-3 w-3" />{check.label}</Badge>;
}

/** validation-v1 results: which figures two sources confirm, which disagree, which feeds are late or implausible. */
export function DataValidation() {
  const q = useApi<Validation>("market/validation");
  return (
    <Q q={q} rows={3}>
      {(v) => !v.as_of ? <Card title="Data validation"><p className="text-[12px] text-muted">No validation run yet; it runs after the next data refresh.</p></Card> : (
        <Card title="Data validation" subtitle={`${v.version} · checked ${new Date(v.as_of).toLocaleString()} · labels data, never corrects it silently`}>
          <div className="mb-3 flex flex-wrap gap-1.5 text-[11.5px]" title={v.definition}>
            <Badge tone="ok">{v.summary.verified} verified</Badge>
            {v.summary.minor_difference > 0 && <Badge tone="warn">{v.summary.minor_difference} small differences</Badge>}
            {v.summary.conflict > 0 && <Badge tone="crit">{v.summary.conflict} in conflict</Badge>}
            <Badge tone={v.summary.stale ? "warn" : "ok"}>{v.summary.stale} stale feeds</Badge>
            <Badge tone={v.summary.out_of_range ? "crit" : "ok"}>{v.summary.out_of_range} range issues</Badge>
            <Badge tone={v.summary.duplicates ? "warn" : "ok"}>{v.summary.duplicates} duplicates</Badge>
            {!!v.summary.duplicates_resolved && <Badge tone="ok" title="Overlapping records counted once in every total.">{v.summary.duplicates_resolved} duplicates resolved</Badge>}
          </div>
          <div className="grid gap-2.5 md:grid-cols-3">
            {v.cross_source.map((c) => (
              <div key={c.key} className="rounded-md border border-line p-2.5" title={c.note}>
                <div className="flex items-center justify-between gap-2"><span className="text-[12.5px] font-medium">{c.label}</span><CheckBadge check={{ status: c.status, label: c.status.replace("_", " "), reason: c.reason }} /></div>
                <p className="mt-1 text-[11.5px] text-muted">{c.sources.join(" vs ")} · {c.hours} hours compared</p>
                {!!c.excluded_implausible_hours && <p className="text-[11.5px] text-warn">{c.excluded_implausible_hours} hours left out: implausible value in one source</p>}
                {c.relative_diff_pct != null && <p className="text-[11.5px] text-muted">Mean difference <b className="tabular-nums">{c.relative_diff_pct}%</b> ({c.mean_abs_diff} {c.unit}); bias {c.bias! > 0 ? "+" : ""}{c.bias} {c.unit}</p>}
              </div>
            ))}
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <table className="w-full text-[11.5px]">
              <thead><tr className="text-left text-faint"><th className="py-1">Feed</th><th>Newest value</th><th>Status</th></tr></thead>
              <tbody>{v.freshness.map((f) => (
                <tr key={f.key} className="border-t border-line/60"><td className="py-1">{f.label}</td><td className="tabular-nums text-muted">{f.age_hours != null ? `${f.age_hours} h old (max ${f.max_age_hours} h)` : "none"}</td><td><Badge tone={CHECK_TONE[f.status]}>{f.status}</Badge></td></tr>
              ))}</tbody>
            </table>
            <table className="w-full text-[11.5px]">
              <thead><tr className="text-left text-faint"><th className="py-1">Plausibility and duplicates</th><th>Result</th></tr></thead>
              <tbody>
                {v.ranges.filter((r) => r.status !== "ok").map((r) => <tr key={r.pattern} className="border-t border-line/60"><td className="py-1">{r.pattern}: {r.out_of_range} of {r.points} values outside {r.allowed.join(" to ")} {r.unit}</td><td><Badge tone="crit">out of range</Badge></td></tr>)}
                {v.ranges.every((r) => r.status === "ok") && <tr className="border-t border-line/60"><td className="py-1">{v.ranges.length} series groups within physical ranges</td><td><Badge tone="ok">ok</Badge></td></tr>}
                {v.duplicates.map((d) => <tr key={d.check} className="border-t border-line/60" title={d.note}><td className="py-1">{d.check}</td><td><Badge tone={CHECK_TONE[d.status] ?? "neutral"}>{d.duplicates ?? 0} {d.status === "resolved" ? "overlaps, counted once" : "duplicates"}</Badge></td></tr>)}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </Q>
  );
}
