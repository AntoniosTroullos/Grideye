"use client";

import Link from "next/link";
import { use, useState } from "react";
import { useRouter } from "next/navigation";
import { CalendarDays, Eye, EyeOff, FileText, Lock, Sparkles } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { eurM, fmtDate, num } from "@/lib/format";
import type { Company, EventSummary } from "@/lib/types";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, ErrorState, Loading, OriginBadge, Page, SensitivityBadge, Tabs } from "@/components/ui";
import { EventRow } from "@/components/events";
import { GRAPH_LEGEND, RelationshipGraph } from "@/components/relationship-graph";
import { useToast } from "@/components/toast";

type K = { id: number; type: string; content: string; author: string; author_id: number; created_at: string; sensitivity: string; source_type: string; resolved: boolean; data_origin: string };
type Meeting = { id: number; title: string; starts_at: string; status: string; participants: string[]; sensitivity: string };
type Profile = Company & {
  ownership: string | null; countries_active: string[]; website: string | null; provenance: string | null; trl_evidence: string | null;
  financials: { revenue_m_eur: number | null; employees_estimate: number | null; source: string | null };
  recent_events: EventSummary[];
  relationships: { relation: string; company: Company; description: string; evidence_status: string; direction: string }[];
  graph: { nodes: { id: number; name: string; type: string; relationship: string; center?: boolean }[]; edges: { from: number; to: number; relation: string }[] };
  hidden_relationships: number;
  projects: { project_id: number; code: string; name: string; relation: string; scope: string; contract_value_m_eur: number | null; on_time_delivery_pct: number | null; lead_time_weeks: number | null; status: string; risk_level: string }[];
  investments: { id: number; title: string; type: string; amount_m_eur: number | null; stage: string }[];
  assets: { id: number; name: string; type: string; capacity_mw: number | null; status: string }[];
  contacts: { id: number; name: string; title: string }[];
  internal: { allowed: boolean; knowledge: K[]; documents: { id: number; title: string; doc_type: string; content: string; sensitivity: string; created_at: string }[]; meetings: Meeting[]; notes: { id: number; meeting: string; text: string; author: string; created_at: string }[]; withheld_count: number };
  open_questions: K[];
  knowledge_gaps: { question: string; why: string; proposal: { status: string; recipient?: string; recipient_id?: number; company_id?: number; rationale?: string } }[];
  risks: { type: string; content: string; event_id?: number; status?: string }[];
  opportunities: { id: number; title: string; type: string; score: number; status: string }[];
  recommended_actions: string[];
  timeline: { date: string; kind: string; title: string; id: number; status: string; priority?: string }[];
};

export default function CompanyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const q = useApi<Profile>(`companies/${id}`);
  const { openAssistant } = useShell();
  const follow = useAction(() => api(`companies/${id}/follow`, { body: {} }), [`companies`]);
  const [tab, setTab] = useState<"overview" | "internal" | "timeline">("overview");
  const [briefing, setBriefing] = useState(false);
  const router = useRouter();
  const toast = useToast();

  if (q.isLoading) return <Page title="Company"><Loading rows={8} /></Page>;
  if (q.error) return <Page title="Company"><ErrorState error={q.error} retry={q.refetch} /></Page>;
  const c = q.data!;

  return (
    <Page
      title={c.name}
      subtitle={<div className="mt-1 flex flex-wrap items-center gap-1.5"><Badge>{c.company_type.replace("_", " ")}</Badge><Badge tone="blue">relationship: {c.org_relationship}</Badge><OriginBadge o={c.data_origin} />
        <span className="text-faint">{[c.hq_city, c.hq_country].filter(Boolean).join(", ")}{c.aliases.length ? ` · also known as ${c.aliases.join(", ")}` : ""}</span></div>}
      actions={<>
        <Button size="sm" onClick={() => follow.mutate(undefined)}>{c.followed ? <><EyeOff className="h-3.5 w-3.5" />Unfollow</> : <><Eye className="h-3.5 w-3.5" />Follow</>}</Button>
        <Button size="sm" loading={briefing} onClick={async () => { setBriefing(true); try { const r = await api<{ id: number }>(`companies/${id}/brief`, { body: {} }); router.push(`/reports?r=${r.id}`); } catch (x) { toast((x as Error).message, "error"); } finally { setBriefing(false); } }}><FileText className="h-3.5 w-3.5" />Generate brief</Button>
        <Button size="sm" variant="primary" onClick={() => openAssistant({ type: "company", id: c.id })}><Sparkles className="h-3.5 w-3.5" />Research</Button>
      </>}
    >
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "overview", label: "Overview" }, { value: "internal", label: <span className="flex items-center gap-1">Internal knowledge {!c.internal.allowed && <Lock className="h-3 w-3" />}</span> }, { value: "timeline", label: "Timeline" }]} />
      <div className="mt-4">
        {tab === "overview" && (
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              <Card title="Profile">
                <p className="text-[13px] leading-relaxed">{c.description}</p>
                <dl className="mt-3 grid grid-cols-2 gap-3 text-[12px] md:grid-cols-4">
                  <D k="Ownership">{c.ownership ?? "—"}</D>
                  <D k="Revenue">{c.financials.revenue_m_eur ? `${eurM(c.financials.revenue_m_eur)} / yr` : "—"}</D>
                  <D k="Employees">{c.financials.employees_estimate ? `≈ ${num(c.financials.employees_estimate)}` : "—"}</D>
                  <D k="Technology readiness">{c.technology_readiness ? `TRL ${c.technology_readiness}` : "—"}</D>
                  <D k="Technologies">{c.technologies.join(", ") || "—"}</D>
                  <D k="Countries active">{c.countries_active?.join(", ") || "—"}</D>
                  <D k="Financials source">{c.financials.source ?? "—"}</D>
                  <D k="Provenance">{c.provenance ?? "—"}</D>
                </dl>
                {c.trl_evidence && <p className="mt-2 text-[11.5px] text-faint">TRL evidence: {c.trl_evidence}</p>}
              </Card>
              <Card title="Recent events" bodyClass="p-0">{c.recent_events.length ? c.recent_events.map((e) => <EventRow key={e.id} e={e} compact />) : <p className="p-4 text-[12px] text-faint">No events recorded.</p>}</Card>
              <Card title="Relationship network" subtitle={`Direct relationships and event links${c.hidden_relationships ? ` · ${c.hidden_relationships} hidden by access control` : ""}`}>
                <RelationshipGraph nodes={c.graph.nodes} edges={c.graph.edges} />
                <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-faint">{Object.entries(GRAPH_LEGEND).map(([k, v]) => <span key={k} className="flex items-center gap-1"><span className="h-2 w-2 rounded-full" style={{ background: v }} />{k}</span>)}<span className="flex items-center gap-1"><span className="w-4 border-t border-dashed border-warn" />event link</span></div>
                {c.relationships.length > 0 && <ul className="mt-3 space-y-1 text-[12px]">{c.relationships.map((r, i) => <li key={i}><Badge>{r.relation}</Badge> <Link href={`/companies/${r.company.id}`} className="text-blue hover:underline">{r.company.name}</Link> <span className="text-muted">· {r.description}</span> <Badge tone={r.evidence_status === "confirmed" ? "ok" : "neutral"}>{r.evidence_status}</Badge></li>)}</ul>}
              </Card>
            </div>
            <div className="space-y-4">
              {c.recommended_actions.length > 0 && (
                <Card title="Recommended next actions" subtitle="Rule-generated analysis, not verified fact">
                  <ul className="list-disc space-y-1 pl-4 text-[12.5px]">{c.recommended_actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
                </Card>
              )}
              <Card title="Projects with us">
                {c.projects.length ? <ul className="space-y-2 text-[12.5px]">{c.projects.map((p) => (
                  <li key={p.project_id}><Link href={`/projects?focus=${p.project_id}`} className="font-medium hover:text-blue">{p.code} · {p.name}</Link> <Badge tone={p.risk_level === "high" ? "crit" : p.risk_level === "medium" ? "warn" : "ok"}>{p.risk_level} risk</Badge>
                    <p className="text-muted">{p.relation}: {p.scope}</p>
                    <p className="text-[11.5px] text-faint">Contract {eurM(p.contract_value_m_eur)} · on-time {p.on_time_delivery_pct ?? "—"}% · lead time {p.lead_time_weeks ?? "—"} wk</p></li>))}</ul> : <p className="text-[12px] text-faint">No project involvement recorded.</p>}
              </Card>
              <Card title="Risks & opportunities">
                <ul className="space-y-1.5 text-[12.5px]">
                  {c.risks.map((r, i) => <li key={`r${i}`} className="flex gap-1.5"><Badge tone="warn">risk</Badge>{r.event_id ? <Link href={`/events/${r.event_id}`} className="hover:text-blue">{r.content}</Link> : <span>{r.content}</span>}</li>)}
                  {c.opportunities.map((o) => <li key={`o${o.id}`} className="flex gap-1.5"><Badge tone="cyan">opportunity</Badge><span>{o.title} <span className="tabular-nums text-cyan">{o.score}</span></span></li>)}
                  {!c.risks.length && !c.opportunities.length && <li className="text-faint">None recorded.</li>}
                </ul>
              </Card>
              {c.knowledge_gaps.length > 0 && (
                <Card title="Knowledge gaps" subtitle="What we should know but internal records don't answer">
                  <ul className="space-y-2.5 text-[12.5px]">{c.knowledge_gaps.map((g, i) => <GapItem key={i} g={g} />)}</ul>
                </Card>
              )}
              {(c.investments.length > 0 || c.assets.length > 0 || c.contacts.length > 0) && (
                <Card title="Investments, assets & contacts">
                  <ul className="space-y-1 text-[12px]">
                    {c.investments.map((i) => <li key={`i${i.id}`}>{i.title} · {eurM(i.amount_m_eur)} <span className="text-faint">({i.stage})</span></li>)}
                    {c.assets.map((a) => <li key={`a${a.id}`}>{a.name} · {a.type}{a.capacity_mw ? ` · ${num(a.capacity_mw)} MW` : ""} <span className="text-faint">({a.status})</span></li>)}
                    {c.contacts.map((x) => <li key={`c${x.id}`}>{x.name} <span className="text-faint">· {x.title}</span></li>)}
                  </ul>
                </Card>
              )}
            </div>
          </div>
        )}
        {tab === "internal" && (
          !c.internal.allowed ? <Card><p className="flex items-center gap-2 text-[12.5px] text-muted"><Lock className="h-4 w-4" />Your role does not include internal knowledge for this company.</p></Card> : (
            <div className="grid gap-4 xl:grid-cols-2">
              <Card title="Knowledge entries" subtitle={c.internal.withheld_count ? `${c.internal.withheld_count} record(s) withheld at your access level` : "Confirmed by the employee who contributed them"}>
                {c.internal.knowledge.length ? <ul className="space-y-2.5 text-[12.5px]">{c.internal.knowledge.map((k) => (
                  <li key={k.id}><div className="flex flex-wrap items-center gap-1"><Badge>{k.type.replace("_", " ")}</Badge><SensitivityBadge s={k.sensitivity} />{k.type === "open_question" && !k.resolved && <Badge tone="warn">open</Badge>}<OriginBadge o={k.data_origin} /></div>
                    <p className="mt-0.5">{k.content}</p><p className="text-[11px] text-faint">{k.author} · {fmtDate(k.created_at)} · from {k.source_type.replace("_", " ")}</p></li>))}</ul> : <p className="text-[12px] text-faint">No knowledge entries.</p>}
              </Card>
              <div className="space-y-4">
                <Card title="Meetings">
                  {c.internal.meetings.length ? <ul className="space-y-2 text-[12.5px]">{c.internal.meetings.map((m) => (
                    <li key={m.id} className="flex items-start gap-2"><CalendarDays className="mt-0.5 h-3.5 w-3.5 text-faint" /><div><Link href={`/meetings?m=${m.id}`} className="font-medium hover:text-blue">{m.title}</Link> <SensitivityBadge s={m.sensitivity} />
                      <p className="text-[11.5px] text-faint">{fmtDate(m.starts_at, true)} · {m.status} · {m.participants.join(", ")}</p></div></li>))}</ul> : <p className="text-[12px] text-faint">No meetings you can access.</p>}
                </Card>
                <Card title="Confirmed meeting notes">
                  {c.internal.notes.length ? <ul className="space-y-2 text-[12.5px]">{c.internal.notes.map((n) => <li key={n.id}><p className="text-[11.5px] font-medium text-muted">{n.meeting}</p><p>{n.text}</p><p className="text-[11px] text-faint">{n.author} · {fmtDate(n.created_at)}</p></li>)}</ul> : <p className="text-[12px] text-faint">None.</p>}
                </Card>
                <Card title="Internal documents">
                  {c.internal.documents.length ? <ul className="space-y-2 text-[12.5px]">{c.internal.documents.map((d) => <li key={d.id}><div className="flex items-center gap-1"><span className="font-medium">{d.title}</span><Badge>{d.doc_type}</Badge><SensitivityBadge s={d.sensitivity} /></div><p className="line-clamp-3 text-muted">{d.content}</p></li>)}</ul> : <p className="text-[12px] text-faint">None you can access.</p>}
                </Card>
              </div>
            </div>
          )
        )}
        {tab === "timeline" && (
          <Card title="Timeline" subtitle="External events, meetings and internal knowledge in one sequence">
            <ol className="relative ml-2 border-l border-line">
              {c.timeline.map((t, i) => (
                <li key={i} className="mb-3 ml-4">
                  <span className={cn("absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full", t.kind === "event" ? "bg-cyan" : t.kind === "meeting" ? "bg-accent" : "bg-faint")} />
                  <div className="text-[11px] text-faint">{fmtDate(t.date, true)} · {t.kind}{t.priority ? ` · ${t.priority}` : ""} · {t.status}</div>
                  {t.kind === "event" ? <Link href={`/events/${t.id}`} className="text-[12.5px] hover:text-blue">{t.title}</Link> : t.kind === "meeting" ? <Link href={`/meetings?m=${t.id}`} className="text-[12.5px] hover:text-blue">{t.title}</Link> : <p className="text-[12.5px]">{t.title}</p>}
                </li>
              ))}
            </ol>
          </Card>
        )}
      </div>
    </Page>
  );
}

function GapItem({ g }: { g: Profile["knowledge_gaps"][number] }) {
  const [sent, setSent] = useState(false);
  const toast = useToast();
  const p = g.proposal;
  return (
    <li>
      <p>{g.question}</p>
      <p className="text-[11px] text-faint">{g.why}</p>
      {p.status === "draft" && (sent ? <p className="mt-1 text-[11.5px] text-ok">Request sent to {p.recipient}.</p> : (
        <div className="mt-1 flex items-center gap-2 text-[11.5px]"><span className="text-muted">Best placed to answer: <b className="text-fg">{p.recipient}</b></span>
          <Button size="sm" onClick={async () => { try { await api("knowledge-requests", { body: { recipient_id: p.recipient_id, company_id: p.company_id, question: g.question, gap_description: g.why, rationale: p.rationale ?? "", send: true } }); setSent(true); toast(`Asked ${p.recipient}`); } catch (x) { toast((x as Error).message, "error"); } }}>Ask</Button></div>
      ))}
    </li>
  );
}

const D = ({ k, children }: { k: string; children: React.ReactNode }) => <div><dt className="text-[11px] text-faint">{k}</dt><dd className="mt-0.5">{children}</dd></div>;
