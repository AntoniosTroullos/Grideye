"use client";

import Link from "next/link";
import { ArrowRight, FileText, FolderOpen, Newspaper, Send, Siren, Zap } from "lucide-react";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { Badge, Card, Empty, Kpi, Q } from "@/components/ui";

type AlertRow = {
  id: string; title: string; date: string; time: string; horizon: string; place: string; data_origin: string;
  likelihood: { value: number; band: string }; severity: { value: number }; confirmation: string; routing: { tier: string; channels: string[] }; hazard: { label: string } | null;
  substation: { name: string; kv: number; km: number } | null;
};
type Board = { threshold: number; alerts: AlertRow[]; counts: { total: number; above_threshold: number; within_24h: number }; calibration: { status: string; note: string }; routing_rule: string };
type Brief = { status: { value: string; label: string; reason: string }; bottom_line: string; counts: { attention: number } };
type Cases = { cases: { id: number; title: string; status: string; severity: number; updated_at: string }[] };
type Outbox = { deliveries: { at: string; title: string; party_name: string; channel: string }[] };

const SEV = ["neutral", "cyan", "warn", "crit"] as const;
const LABEL_TONE: Record<string, "ok" | "blue" | "warn"> = { confirmed: "ok", reported: "blue", unconfirmed: "warn" };

/** The workflow, in order: what each step does and where it lives. */
const STEPS = [
  { n: 1, href: "/threat-brief", icon: Newspaper, title: "Signals", text: "News, police lists, activist announcements, and weather hazards such as icing, storms, wildfire and heat, each labelled." },
  { n: 2, href: "/event-alerts", icon: Siren, title: "Likelihood", text: "Each upcoming event gets a likelihood score from 0 to 100 with its factors, plus severity and relevance for Elia." },
  { n: 3, href: "/event-alerts", icon: Zap, title: "Grid impact", text: "The nearest substation goes out in the grid model: load, affected substations and lines, and next-day wind and solar." },
  { n: 4, href: "/event-alerts", icon: FileText, title: "Report", text: "One incident report with a view per team: security, grid operations, finance and management." },
  { n: 5, href: "/event-alerts", icon: Send, title: "Routing", text: "By likelihood, severity and time left: phone call, WhatsApp or email. Simulated, nothing is sent." },
  { n: 6, href: "/cases", icon: FolderOpen, title: "Case", text: "Follow the event as a case until it is closed, with the Alert Bot for analysts." },
];

export default function Home() {
  const { me } = useShell();
  const board = useApi<Board>("risk/event-alerts?days=7&demo=true", { refetchInterval: 10 * 60_000 });
  const brief = useApi<Brief>("risk/threat-brief?hours=48");
  const cases = useApi<Cases>("cases");
  const box = useApi<Outbox>("risk/event-alerts/outbox");
  return (
    <div className="mx-auto w-full max-w-[1600px] space-y-4 px-5 py-5">
      <div>
        <h1 className="text-[18px] font-semibold tracking-tight">From signal to action</h1>
        <p className="text-[12.5px] text-muted">Hello {me.name.split(" ")[0]}. One event, one evidence base, a report for every team.</p>
      </div>

      <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
        {STEPS.map((s) => (
          <Link key={s.n} href={s.href} className="group rounded-xl border border-line bg-panel p-3 hover:border-line-strong">
            <div className="flex items-center gap-2 text-[12px] text-muted"><span className="grid h-5 w-5 place-items-center rounded-full bg-panel-2 text-[11px] text-fg">{s.n}</span><s.icon className="h-3.5 w-3.5" />{s.title}</div>
            <p className="mt-1.5 text-[12px] leading-snug text-muted group-hover:text-fg">{s.text}</p>
          </Link>
        ))}
      </div>

      <Q q={brief}>{(b) => (
        <Card>
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone={b.status.value === "stay_alert" ? "warn" : "ok"} title={b.status.reason}>{b.status.label}</Badge>
            <p className="min-w-0 flex-1 text-sm">{b.bottom_line}</p>
            <Link href="/threat-brief" className="text-[12px] text-blue hover:underline">Daily Threat Brief</Link>
          </div>
        </Card>
      )}</Q>

      <Q q={board}>{(d) => (
        <>
          <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
            <Kpi label="Upcoming events" value={d.counts.total} unit="events" definition="Events relevant for Elia in the next 7 days." href="/event-alerts" />
            <Kpi label={`Likelihood ${d.threshold}+`} value={d.counts.above_threshold} unit="events" definition={d.routing_rule} href="/event-alerts" />
            <Kpi label="Within 24 h" value={d.counts.within_24h} unit="events" definition="Events starting in the next 24 hours: deploy-level actions." href="/event-alerts" />
            <Kpi label="Likelihood calibration" value={d.calibration.status} definition={d.calibration.note} />
          </div>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <Card title="Upcoming events" subtitle="Highest likelihood first. Open one for its grid impact, team reports and routing."
              actions={<Link href="/event-alerts" className="inline-flex items-center gap-1 text-[11.5px] text-blue hover:underline">All event alerts <ArrowRight className="h-3 w-3" /></Link>} bodyClass="p-0">
              {d.alerts.length === 0 ? <Empty>No upcoming events relevant for Elia.</Empty> : (
                <ul className="divide-y divide-line">
                  {d.alerts.slice(0, 8).map((a) => (
                    <li key={a.id}>
                      <Link href="/event-alerts" className="flex items-start gap-3 px-4 py-2.5 text-sm hover:bg-panel-2">
                        <div className={`w-12 shrink-0 rounded-lg border px-1.5 py-1 text-center ${a.likelihood.value >= d.threshold ? "border-warn text-warn" : "border-line text-muted"}`}>
                          <div className="font-semibold leading-none">{a.likelihood.value}</div><div className="text-[10px]">/100</div>
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="line-clamp-1">{a.title}</div>
                          <div className="mt-0.5 text-xs text-muted">{a.date}{a.time ? ` ${a.time}` : ""} · {a.horizon} · {a.place}{a.substation ? ` · substation ${a.substation.name}` : ""}</div>
                          <div className="mt-1 flex flex-wrap gap-1.5">
                            {a.data_origin === "synthetic" && <Badge tone="warn">SYNTHETIC</Badge>}
                            <Badge tone={LABEL_TONE[a.confirmation] ?? "warn"}>{a.confirmation.toUpperCase()}</Badge>
                            <Badge tone={SEV[a.severity.value]}>Severity {a.severity.value}</Badge>
                            {a.hazard && <Badge tone="cyan">{a.hazard.label}</Badge>}
                            <Badge tone={a.routing.tier === "email" ? "neutral" : "accent"}>{a.routing.channels.map((c) => ({ whatsapp: "WhatsApp", call: "Phone call", email: "Email" } as Record<string, string>)[c] ?? c).join(" + ")}</Badge>
                          </div>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <div className="space-y-4">
              <Card title="Open cases" actions={<Link href="/cases" className="text-[11.5px] text-blue hover:underline">Case Tracking</Link>}>
                <Q q={cases}>{(c) => c.cases.length === 0 ? <Empty>No open cases.</Empty> : (
                  <ul className="space-y-1.5 text-sm">{c.cases.slice(0, 6).map((x) => (
                    <li key={x.id} className="flex items-center gap-2"><Badge tone={SEV[x.severity] ?? "neutral"}>{x.severity}</Badge><Link href="/cases" className="min-w-0 flex-1 truncate hover:text-blue">{x.title}</Link><span className="text-[11px] text-faint">{x.status}</span></li>
                  ))}</ul>
                )}</Q>
              </Card>
              <Card title="Routing outbox (sandbox)" subtitle="Simulated deliveries. Nothing leaves GridEye.">
                <Q q={box}>{(o) => o.deliveries.length === 0 ? <Empty>Nothing routed yet.</Empty> : (
                  <ul className="space-y-1 text-[12px]">{o.deliveries.slice(0, 6).map((x, i) => (
                    <li key={i} className="flex gap-2"><span className="w-14 shrink-0 text-faint">{x.channel}</span><span className="min-w-0 flex-1 truncate">{x.party_name}</span><span className="text-faint">{ago(x.at)}</span></li>
                  ))}</ul>
                )}</Q>
              </Card>
            </div>
          </div>
        </>
      )}</Q>
    </div>
  );
}
