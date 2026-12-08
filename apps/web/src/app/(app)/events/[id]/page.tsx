"use client";

import Link from "next/link";
import { use, useState } from "react";
import { useRouter } from "next/navigation";
import { Bookmark, BookmarkCheck, Building2, ExternalLink, FileText, Copy, Share2, Sparkles, Eye, MapPin, Scale, Zap } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { COUNTRY, eurM, fmtDate, num, ROLE_LABELS } from "@/lib/format";
import type { EventSummary } from "@/lib/types";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, ErrorState, Loading, OriginBadge, Page, PriorityBadge, SensitivityBadge, STATUS_HELP, StatusBadge } from "@/components/ui";
import { EventRow, NoiseFeedback } from "@/components/events";
import { ShareDialog } from "@/components/share-dialog";
import { useToast } from "@/components/toast";

type Source = { id: number; title: string; url: string; publisher: string; published_at: string; detected_at: string; retrieved_at: string; trust_tier: number; category: string; is_independent: boolean; origin_document_id: number | null; similarity_to_origin: number | null; data_origin: string; summary: string };
type Detail = EventSummary & {
  sources: Source[]; claims: { id: number; text: string; polarity: string; quantity: number | null; unit: string | null; document_id: number; extracted_by: string }[];
  impacts: { project: { id: number; code: string; name: string; status: string } | null; asset: { id: number; name: string } | null; impact: string; basis: string }[];
  internal_context: { id: number; type: string; content: string; author: string; created_at: string; sensitivity: string }[];
  implications: { for_role: string[]; by_role: Record<string, string[]>; generated_by: string; label: string } | null;
  scoring: Record<string, unknown> & { version: string };
  knowledge_gaps: { question: string; why: string; proposal: { status: string; recipient?: string; recipient_id?: number; company_id?: number; rationale?: string } }[];
  related_events: EventSummary[];
};
type Factor = { value: unknown; reason: string };

const TIER = { 1: "Tier 1 · official / primary", 2: "Tier 2 · established trade or news media", 3: "Tier 3 · aggregator / unverified outlet" } as Record<number, string>;

export default function EventPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const q = useApi<Detail>(`events/${id}`);
  const { me, openAssistant } = useShell();
  const [share, setShare] = useState(false);
  const save = useAction(() => api(`events/${id}/save`, { body: {} }), [`events/${id}`, "events"]);
  const toast = useToast();
  const router = useRouter();
  const [reporting, setReporting] = useState(false);

  if (q.isLoading) return <Page title="Event"><Loading rows={8} /></Page>;
  if (q.error) return <Page title="Event"><ErrorState error={q.error} retry={q.refetch} /></Page>;
  const e = q.data!;
  const sc = e.scoring as Record<string, Record<string, Factor> | Factor | string>;

  return (
    <Page
      title={e.title}
      subtitle={<div className="mt-1 flex flex-wrap items-center gap-1.5"><PriorityBadge p={e.priority} /><StatusBadge s={e.status} /><Badge>{e.event_type_label}</Badge>{e.legal_stage && <Badge tone="accent">{e.legal_stage.replace("_", " ")}</Badge>}<OriginBadge o={e.data_origin} />
        <span className="text-faint">Published {fmtDate(e.first_published_at, true)} · detected {fmtDate(e.first_detected_at, true)} · updated {fmtDate(e.last_updated_at, true)}</span></div>}
      actions={<>
        <Button size="sm" onClick={() => save.mutate(undefined)}>{e.saved ? <BookmarkCheck className="h-3.5 w-3.5 text-accent" /> : <Bookmark className="h-3.5 w-3.5" />}{e.saved ? "Saved" : "Save"}</Button>
        {e.companies[0] && <Button size="sm" onClick={async () => { await api(`companies/${e.companies[0].id}/follow`, { body: {} }); toast(`Watchlist updated for ${e.companies[0].name}`); }}><Eye className="h-3.5 w-3.5" />Follow {e.companies[0].name}</Button>}
        <Button size="sm" onClick={() => setShare(true)}><Share2 className="h-3.5 w-3.5" />Share</Button>
        <Button size="sm" loading={reporting} onClick={async () => { setReporting(true); try { const r = await api<{ id: number }>(`events/${id}/report`, { body: {} }); router.push(`/reports?r=${r.id}`); } catch (x) { toast((x as Error).message, "error"); } finally { setReporting(false); } }}><FileText className="h-3.5 w-3.5" />Create report</Button>
        <Button size="sm" variant="primary" onClick={() => router.push(`/scenario-builder?event=${e.id}&run=1`)} title="One click: draft the most likely scenario for this event, run it on the grid and show MW, euros and what to do"><Zap className="h-3.5 w-3.5" />Impact now</Button>
        <Button size="sm" onClick={() => router.push(`/scenario-builder?event=${e.id}`)} title="Claude drafts three what-if scenarios from this event and the assets near it"><Zap className="h-3.5 w-3.5" />Build scenario</Button>
        <Button size="sm" variant="primary" onClick={() => openAssistant({ type: "event", id: e.id })}><Sparkles className="h-3.5 w-3.5" />Research</Button>
      </>}
    >
      <ShareDialog open={share} onClose={() => setShare(false)} path={`events/${id}/share`} title="Share event" />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card title="What happened">
            <p className="text-[13.5px] leading-relaxed">{e.summary}</p>
            <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-[12px] md:grid-cols-4">
              <Dt k="Location">{e.country ? <span className="flex items-center gap-1"><MapPin className="h-3 w-3" />{e.region ? `${e.region}, ` : ""}{COUNTRY[e.country] ?? e.country}</span> : "—"}<span className="block text-[11px] text-faint">precision: {e.geo_precision}</span></Dt>
              <Dt k="Amount">{e.amount_m_eur ? eurM(e.amount_m_eur) : "—"}</Dt>
              <Dt k="Capacity">{e.capacity_mw ? `${num(e.capacity_mw)} MW` : "—"}</Dt>
              <Dt k="Deadline">{e.deadline ? fmtDate(e.deadline) : "—"}</Dt>
              <Dt k="Technologies">{e.technologies.join(", ") || "—"}</Dt>
              <Dt k="Companies">{e.companies.map((c) => <Link key={c.id} href={`/companies/${c.id}`} className="flex items-center gap-1 text-blue hover:underline"><Building2 className="h-3 w-3" />{c.name}{c.role && c.role !== "mentioned" && <span className="text-faint">({c.role})</span>}</Link>)}</Dt>
            </dl>
          </Card>

          <Card title={`Sources (${e.sources.length})`} subtitle={`${e.independent_source_count} independent · syndicated or duplicate copies do not count as corroboration`} bodyClass="p-0">
            {e.sources.map((s) => (
              <div key={s.id} className={cn("border-b border-line px-3.5 py-2.5 last:border-0", !s.is_independent && "opacity-75")}>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone={s.trust_tier === 1 ? "ok" : s.trust_tier === 2 ? "blue" : "neutral"} title={TIER[s.trust_tier]}>tier {s.trust_tier}</Badge>
                  <Badge>{s.category.replace("_", " ")}</Badge>
                  {s.is_independent ? <Badge tone="cyan">independent</Badge> : <Badge tone="warn" title={`Text similarity to origin: ${s.similarity_to_origin ?? "?"}`}><Copy className="h-3 w-3" />syndicated copy{s.similarity_to_origin ? ` · ${Math.round(s.similarity_to_origin * 100)}% similar` : ""}</Badge>}
                  <OriginBadge o={s.data_origin} />
                </div>
                <a href={s.url} target="_blank" rel="noreferrer noopener" className="mt-1 flex items-center gap-1 text-[13px] font-medium hover:text-blue">{s.title}<ExternalLink className="h-3 w-3 text-faint" /></a>
                <p className="mt-0.5 text-[12px] text-muted">{s.summary}</p>
                <p className="mt-1 text-[11px] text-faint">{s.publisher} · published {fmtDate(s.published_at, true)} · retrieved {fmtDate(s.retrieved_at, true)}</p>
              </div>
            ))}
          </Card>

          <Card title="Extracted claims" subtitle="Rule-based extraction; polarity shows assertions, denials and uncertainty">
            <ul className="space-y-1.5 text-[12.5px]">
              {e.claims.map((c) => (
                <li key={c.id} className="flex items-start gap-2">
                  <Badge tone={c.polarity === "deny" ? "crit" : c.polarity === "uncertain" ? "warn" : "neutral"}>{c.polarity}</Badge>
                  <span className="flex-1">{c.text}{c.quantity ? <span className="text-faint"> ({num(c.quantity)} {c.unit})</span> : null}</span>
                  <span className="text-[11px] text-faint">doc {c.document_id}</span>
                </li>
              ))}
            </ul>
          </Card>

          {e.implications && (
            <Card title="Implications by role" subtitle={e.implications.label}>
              <div className="grid gap-3 md:grid-cols-2">
                {Object.entries(e.implications.by_role).map(([role, items]) => (
                  <div key={role} className={cn("rounded-md border p-2.5", role === me.active_role ? "border-accent/50 bg-accent/[0.05]" : "border-line")}>
                    <div className="mb-1 text-[11.5px] font-semibold text-muted">{ROLE_LABELS[role] ?? role}{role === me.active_role && " · your role"}</div>
                    <ul className="list-disc space-y-0.5 pl-4 text-[12px]">{items.map((i, n) => <li key={n}>{i}</li>)}</ul>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {e.related_events?.length > 0 && <Card title="Related events" bodyClass="p-0">{e.related_events.map((r) => <EventRow key={r.id} e={r} compact />)}</Card>}
        </div>

        <div className="space-y-4">
          <Card title="Scores" subtitle={`${e.scoring.version} · every factor is shown`}>
            <div className="mb-3 grid grid-cols-4 gap-2 text-center">
              <Score label="Severity" v={`${e.severity}/5`} />
              <Score label="Confidence" v={e.confidence.toFixed(2)} />
              <Score label="Relevance" v={`${e.relevance}/100`} />
              <Score label="Urgency" v={e.urgency} />
            </div>
            <p className="mb-2 text-[11.5px] text-muted"><Scale className="mr-1 inline h-3 w-3" />Evidence: <b className="text-fg">{e.status}</b>. {STATUS_HELP[e.status]}</p>
            {["evidence", "severity", "relevance"].map((k) => sc[k] && typeof sc[k] === "object" && (
              <div key={k} className="mb-2">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-faint">{k}</div>
                <ul className="mt-0.5 space-y-0.5 text-[11.5px]">
                  {Object.entries(sc[k] as Record<string, Factor>).map(([f, v]) => <li key={f} className="flex gap-2"><span className="w-24 shrink-0 text-muted">{f.replace(/_/g, " ")}</span><span className="tabular-nums">{String(v.value)}</span><span className="text-faint">· {v.reason}</span></li>)}
                </ul>
              </div>
            ))}
            {["urgency", "priority"].map((k) => sc[k] && <p key={k} className="text-[11.5px]"><span className="text-muted">{k}:</span> {String((sc[k] as Factor).value)} <span className="text-faint">· {(sc[k] as Factor).reason}</span></p>)}
          </Card>

          <Card title="Noise filter" subtitle="Whether the ML filter shows or hides this item, and why" actions={<NoiseFeedback e={e} size="md" />}>
            {e.noise_explanation ? (
              <div className="space-y-1 text-[12px]">
                <p><Badge tone={e.is_noise ? "warn" : "ok"}>{e.is_noise ? "hidden as noise" : "shown"}</Badge> <span className="text-muted">{e.noise_explanation.decision} · P(noise) <span className="tabular-nums text-fg">{e.noise_explanation.p_noise.toFixed(2)}</span> (threshold {e.noise_explanation.threshold})</span></p>
                {e.noise_explanation.towards_noise.length > 0 && <p className="text-[11.5px] text-faint">Words pointing to noise: {e.noise_explanation.towards_noise.join(", ")}</p>}
                {e.noise_explanation.towards_relevant.length > 0 && <p className="text-[11.5px] text-faint">Words pointing to relevance: {e.noise_explanation.towards_relevant.join(", ")}</p>}
                <p className="text-[11px] text-faint">{e.noise_explanation.version}. Use the thumbs to correct it; the filter retrains at once.</p>
              </div>
            ) : <p className="text-[12px] text-faint">Not scored yet. Use the thumbs to teach the filter.</p>}
          </Card>

          <Card title="Exposure" subtitle="Organization projects and assets linked to this event">
            {e.impacts.length ? <ul className="space-y-2 text-[12.5px]">{e.impacts.map((i, n) => (
              <li key={n}>{i.project && <Link href={`/projects?focus=${i.project.id}`} className="font-medium text-blue hover:underline">{i.project.code} · {i.project.name}</Link>}{i.asset && <span className="font-medium">{i.asset.name}</span>}
                <p className="text-muted">{i.impact}</p><p className="text-[11px] text-faint">Basis: {i.basis}</p></li>))}</ul> : <p className="text-[12px] text-faint">No linked projects or assets.</p>}
          </Card>

          <Card title="Internal context" subtitle="Filtered by your access level">
            {e.internal_context.length ? <ul className="space-y-2 text-[12.5px]">{e.internal_context.map((k) => (
              <li key={k.id}><div className="flex items-center gap-1.5"><Badge>{k.type.replace("_", " ")}</Badge><SensitivityBadge s={k.sensitivity} /></div><p className="mt-0.5">{k.content}</p><p className="text-[11px] text-faint">{k.author} · {fmtDate(k.created_at)}</p></li>))}</ul>
              : <p className="text-[12px] text-faint">No internal records you can access.</p>}
          </Card>

          {e.knowledge_gaps?.length > 0 && (
            <Card title="Missing information" subtitle="Questions internal records do not answer yet">
              <ul className="space-y-2.5 text-[12.5px]">
                {e.knowledge_gaps.map((g, n) => <Gap key={n} g={g} />)}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </Page>
  );
}

function Gap({ g }: { g: Detail["knowledge_gaps"][number] }) {
  const [sent, setSent] = useState(false);
  const toast = useToast();
  const p = g.proposal;
  return (
    <li>
      <p>{g.question}</p>
      <p className="text-[11px] text-faint">{g.why}</p>
      {p.status === "draft" && (
        sent ? <p className="mt-1 text-[11.5px] text-ok">Request sent to {p.recipient}.</p> :
        <div className="mt-1 flex items-center gap-2 text-[11.5px]">
          <span className="text-muted">Suggested expert: <b className="text-fg">{p.recipient}</b></span>
          <Button size="sm" onClick={async () => {
            try { await api("knowledge-requests", { body: { recipient_id: p.recipient_id, company_id: p.company_id, question: g.question, gap_description: g.why, rationale: p.rationale ?? "", send: true } }); setSent(true); toast(`Asked ${p.recipient}`); }
            catch (x) { toast((x as Error).message, "error"); }
          }}>Ask {p.recipient?.split(" ")[0]}</Button>
        </div>
      )}
    </li>
  );
}

const Dt = ({ k, children }: { k: string; children: React.ReactNode }) => <div><dt className="text-[11px] text-faint">{k}</dt><dd className="mt-0.5">{children}</dd></div>;
const Score = ({ label, v }: { label: string; v: string }) => <div className="rounded-md border border-line py-2"><div className="text-[15px] font-semibold tabular-nums">{v}</div><div className="text-[10.5px] text-faint">{label}</div></div>;
