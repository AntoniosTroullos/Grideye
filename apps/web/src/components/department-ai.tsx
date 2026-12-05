"use client";

import Link from "next/link";
import { ArrowDownRight, ArrowRight, ArrowUpRight, Globe2, Landmark, Lightbulb, Minus, Radar, Sparkles, Building2, Zap } from "lucide-react";
import { Badge, OriginBadge, PriorityBadge, StatusBadge } from "./ui";
import { useShell } from "./shell-context";
import { CheckBadge } from "./data-validation";

export type DeptAI = {
  version: string; role: string; department: string; headline: string; generated_by: string; definition: string;
  insights: { event_id: number; title: string; type: string; priority: string; status: string; data_origin: string; so_what: string | null; next_step: string | null; why: string[] }[];
  themes: { type: string; label: string; events: number; previous: number; trend: "up" | "down" | "flat" }[];
  questions: string[];
  signals?: { key: string; label: string; value: number; unit: string; detail: string; source: string; link: string; definition: string; forecast?: boolean; check?: { status: string; label: string; reason?: string | null } | null }[];
};

/** The department's AI market-intelligence view: what changed for this team, why it matters, what to do next. */
export function DepartmentAI({ ai }: { ai: DeptAI }) {
  const { openAssistant } = useShell();
  return (
    <section className="overflow-hidden rounded-xl border border-accent/35 bg-gradient-to-br from-accent/[0.09] via-panel to-panel">
      <div className="flex flex-wrap items-start gap-3 px-4 pb-3 pt-4">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-accent/20"><Sparkles className="h-4.5 w-4.5 text-accent" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[14px] font-semibold">AI market intelligence for {ai.department}</h2>
            <Badge tone="accent" title={ai.definition}>{ai.generated_by}</Badge>
          </div>
          <p className="mt-1 max-w-4xl text-[13px] leading-relaxed text-muted">{ai.headline}</p>
        </div>
        {ai.themes.length > 0 && (
          <div className="flex flex-wrap gap-1.5" aria-label="Focus themes against the previous period">
            {ai.themes.map((t) => {
              const Icon = t.trend === "up" ? ArrowUpRight : t.trend === "down" ? ArrowDownRight : Minus;
              return (
                <span key={t.type} title={`${t.events} events now, ${t.previous} in the previous period`} className="flex items-center gap-1 rounded-full border border-line bg-bg/40 px-2.5 py-1 text-[11.5px]">
                  {t.label} <b className="tabular-nums">{t.events}</b>
                  <Icon className={t.trend === "up" ? "h-3 w-3 text-cyan" : "h-3 w-3 text-faint"} />
                </span>
              );
            })}
          </div>
        )}
      </div>

      {!!ai.signals?.length && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-2 px-4 pb-3" aria-label="Live data for this team">
          {ai.signals.map((g) => (
            <Link key={g.key} href={g.link} title={g.definition} className="rounded-lg border border-line bg-bg/50 px-3 py-2 hover:border-accent/50">
              <p className="flex items-center justify-between gap-2 text-[11px] text-faint"><span>{g.label}</span>{g.forecast ? <Badge tone="blue" title="A weather forecast, not a measurement.">forecast</Badge> : <OriginBadge o="live" />}</p>
              <p className="text-[18px] font-semibold tabular-nums">{g.value.toLocaleString()} <span className="text-[11px] font-normal text-faint">{g.unit}</span></p>
              <p className="truncate text-[10.5px] text-muted" title={g.detail}>{g.detail} · {g.source}</p>
              {g.check && <div className="mt-1"><CheckBadge check={g.check} /></div>}
            </Link>
          ))}
        </div>
      )}

      {ai.insights.length > 0 && (
        <div className="grid gap-2.5 px-4 pb-3 md:grid-cols-2 2xl:grid-cols-4">
          {ai.insights.map((i) => (
            <Link key={i.event_id} href={`/events/${i.event_id}`} className="group flex flex-col rounded-lg border border-line bg-bg/50 p-3 hover:border-accent/50">
              <div className="mb-1.5 flex flex-wrap items-center gap-1"><PriorityBadge p={i.priority} /><StatusBadge s={i.status} /><Badge>{i.type}</Badge>{i.data_origin !== "live" && <OriginBadge o={i.data_origin} />}</div>
              <p className="text-[12.5px] font-medium leading-snug group-hover:text-blue">{i.title}</p>
              {i.so_what && <p className="mt-2 text-[12px] leading-snug text-muted"><span className="font-medium text-accent">So what: </span>{i.so_what}</p>}
              {i.next_step && <p className="mt-1 text-[12px] leading-snug text-muted"><span className="font-medium text-cyan">Next step: </span>{i.next_step}</p>}
              {i.why.length > 0 && <p className="mt-auto pt-2 text-[10.5px] text-faint">Why your team: {i.why.join(" · ")}</p>}
            </Link>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 border-t border-line/70 bg-bg/30 px-4 py-2.5">
        <span className="text-[11.5px] text-faint">Ask about it:</span>
        {ai.questions.map((q) => (
          <button key={q} onClick={() => openAssistant({ prompt: q })} className="rounded-full border border-accent/30 px-2.5 py-1 text-[11.5px] text-muted hover:border-accent hover:bg-accent/10 hover:text-fg">{q}</button>
        ))}
        <span className="ml-auto text-[10.5px] text-faint">&ldquo;So what&rdquo; lines are analysis, not fact.</span>
      </div>
    </section>
  );
}

const ALL_MI = [
  { href: "/market", label: "Market feed", icon: Radar },
  { href: "/map", label: "Global map", icon: Globe2 },
  { href: "/companies", label: "Companies & partners", icon: Building2 },
  { href: "/live-grid", label: "Live grid", icon: Zap },
  { href: "/regulatory", label: "Regulation", icon: Landmark },
  { href: "/innovation", label: "Technology", icon: Lightbulb },
];

/** Every team keeps the whole market intelligence one click away. */
export function FullMarketIntel() {
  return (
    <nav aria-label="All market intelligence" className="flex flex-wrap items-center gap-1.5">
      <span className="mr-1 text-[11.5px] text-faint">All market intelligence:</span>
      {ALL_MI.map(({ href, label, icon: Icon }) => (
        <Link key={href} href={href} className="flex items-center gap-1.5 rounded-md border border-line bg-panel px-2.5 py-1.5 text-[12px] text-muted hover:border-faint hover:text-fg">
          <Icon className="h-3.5 w-3.5" />{label}<ArrowRight className="h-3 w-3 opacity-50" />
        </Link>
      ))}
    </nav>
  );
}
