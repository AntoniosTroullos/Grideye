"use client";

import Link from "next/link";
import { CalendarDays, CheckSquare, HelpCircle, Inbox, Lightbulb, Search } from "lucide-react";
import { useApi } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { Badge, Card, Q, PriorityBadge, StatusBadge } from "./ui";

type Brief = {
  role: string; role_label: string; generated_at: string; generated_by: string;
  major_developments: { cite: string; event_id: number; title: string; priority: string; status: string; confidence: number; implications_for_role: string[]; why_for_you: string[] }[];
  critical_alerts: { id: number; title: string; priority: string; link: string }[];
  company_updates: { company_id: number; company: string; events: { event_id: number; title: string; status: string }[] }[];
  new_internal_knowledge: { id?: number; cite?: string; content: string; company?: string; author?: string; type?: string }[];
  opportunities: { id: number; title: string; score: number; company_id: number | null }[];
  upcoming_meetings: { id: number; title: string; starts_at: string }[];
  follow_ups: { id: number; title: string; due: string | null }[];
  knowledge_requests: { id: number; question: string; status: string; direction: string }[];
  recommended_investigations: { company: string; company_id: number; question: string; why: string }[];
};

export function DailyBrief() {
  const q = useApi<Brief>("briefings/today");
  return (
    <Card title="Your daily brief" subtitle={q.data ? `${q.data.role_label} · generated ${fmtDate(q.data.generated_at, true)} · ${q.data.generated_by}` : undefined}>
      <Q q={q} rows={6}>
        {(b) => (
          <div className="space-y-4 text-[12.5px]">
            <section>
              <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-faint">Major developments for you</h3>
              {b.major_developments.length === 0 && <p className="text-faint">Nothing new in your focus areas.</p>}
              <ul className="space-y-2">
                {b.major_developments.slice(0, 5).map((m) => (
                  <li key={m.event_id}>
                    <div className="flex items-start gap-1.5"><PriorityBadge p={m.priority} /><StatusBadge s={m.status} /><Link href={`/events/${m.event_id}`} className="font-medium leading-snug hover:text-blue">{m.title}</Link></div>
                    {m.implications_for_role[0] && <p className="mt-0.5 pl-1 text-[11.5px] text-muted"><span className="text-faint">Analysis:</span> {m.implications_for_role[0]}</p>}
                    {m.why_for_you.length > 0 && <p className="pl-1 text-[11px] text-faint">Why you: {m.why_for_you.join("; ")}</p>}
                  </li>
                ))}
              </ul>
            </section>
            {b.recommended_investigations.length > 0 && (
              <section>
                <h3 className="mb-1.5 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-faint"><Search className="h-3 w-3" />Recommended investigations</h3>
                <ul className="space-y-1.5">{b.recommended_investigations.map((r, i) => <li key={i}><Link href={`/companies/${r.company_id}`} className="text-blue hover:underline">{r.company}</Link>: {r.question} <span className="text-[11px] text-faint">({r.why})</span></li>)}</ul>
              </section>
            )}
            <div className="grid grid-cols-2 gap-3">
              <Mini icon={<CalendarDays className="h-3 w-3" />} title="Upcoming meetings" items={b.upcoming_meetings.map((m) => ({ k: m.id, node: <Link href={`/meetings?m=${m.id}`} className="hover:text-blue">{m.title} <span className="text-faint">· {fmtDate(m.starts_at, true)}</span></Link> }))} />
              <Mini icon={<CheckSquare className="h-3 w-3" />} title="Follow-ups" items={b.follow_ups.map((t) => ({ k: t.id, node: <Link href="/knowledge?tab=followups" className="hover:text-blue">{t.title} {t.due && <span className="text-faint">· due {fmtDate(t.due)}</span>}</Link> }))} />
              <Mini icon={<Inbox className="h-3 w-3" />} title="Knowledge requests" items={b.knowledge_requests.map((k) => ({ k: k.id, node: <Link href={`/knowledge?request=${k.id}`} className="hover:text-blue"><Badge>{k.direction}</Badge> {k.question.slice(0, 80)} <span className="text-faint">· {k.status}</span></Link> }))} />
              <Mini icon={<Lightbulb className="h-3 w-3" />} title="Opportunities" items={b.opportunities.map((o) => ({ k: o.id, node: <span>{o.title} <span className="tabular-nums text-cyan">{o.score}</span></span> }))} />
            </div>
            {b.new_internal_knowledge.length > 0 && (
              <section>
                <h3 className="mb-1.5 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-faint"><HelpCircle className="h-3 w-3" />New internal knowledge</h3>
                <ul className="space-y-1">{b.new_internal_knowledge.slice(0, 4).map((k, i) => <li key={k.cite ?? i} className="text-muted">{k.content} {k.author && <span className="text-faint">· {k.author}</span>}</li>)}</ul>
              </section>
            )}
          </div>
        )}
      </Q>
    </Card>
  );
}

function Mini({ icon, title, items }: { icon: React.ReactNode; title: string; items: { k: number; node: React.ReactNode }[] }) {
  return (
    <section>
      <h3 className="mb-1 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-faint">{icon}{title}</h3>
      {items.length ? <ul className="space-y-1 text-[12px]">{items.slice(0, 4).map((i) => <li key={i.k}>{i.node}</li>)}</ul> : <p className="text-[11.5px] text-faint">None.</p>}
    </section>
  );
}
