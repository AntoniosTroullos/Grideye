"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { FolderOpen, Plus } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Badge, Button, Card, Empty, Field, Input, Modal, Page, Q, Select, Textarea } from "@/components/ui";

type Indicator = { text: string; state: "watching" | "seen" | "cleared"; updated_at: string };
type TimelineRow =
  | { kind: "event"; at: string | null; event_id: number; title: string; label: string; status: string; independent_sources: number; added_by: string; reason: string }
  | { kind: "change"; at: string; by: string; what: string };
type Case = {
  id: number; title: string; section: string; section_title: string; status: string; severity: number; assessment: string; indicators: Indicator[];
  keywords: string[]; project_key: string | null; origin: string; created_at: string; updated_at: string; closed_at: string | null;
  event_count: number; new_events_24h: number; indicators_seen: number; timeline?: TimelineRow[];
  latest_event: { title: string; label: string; at: string | null } | null;
};
type Listing = { version: string; cases: Case[]; counts: Record<string, number>; definition: string; statuses: string[] };

const SEV_TONE = ["neutral", "cyan", "warn", "crit"] as const;
const LABEL_TONE: Record<string, "ok" | "blue" | "warn"> = { confirmed: "ok", reported: "blue", unconfirmed: "warn" };
const STATE_TONE: Record<string, "neutral" | "crit" | "ok"> = { watching: "neutral", seen: "crit", cleared: "ok" };
const SECTIONS = [
  { value: "far_left", label: "Far-left extremism and direct action" }, { value: "state_hybrid", label: "State and hybrid threats" },
  { value: "projects", label: "Ventilus, Boucle du Hainaut and data centres" }, { value: "geopolitics", label: "War and geopolitics" },
  { value: "travel", label: "Middle East: travellers" },
];
const NEXT_STATE: Record<string, Indicator["state"]> = { watching: "seen", seen: "cleared", cleared: "watching" };

function CaseDetail({ id }: { id: number }) {
  const q = useApi<Case>(`cases/${id}`);
  const patch = useAction((b: object) => api(`cases/${id}`, { method: "PATCH", body: b }), ["cases"]);
  const [assessment, setAssessment] = useState<string | null>(null);
  const [newInd, setNewInd] = useState("");
  const [closing, setClosing] = useState(false);
  const [reason, setReason] = useState("");
  return (
    <Q q={q}>{(c) => (
      <div className="space-y-4">
        <Card title={c.title} subtitle={`${c.section_title} · opened ${ago(c.created_at)}${c.origin === "starter" ? " · starter case, confirm or close" : ""}`}
          actions={<div className="flex items-center gap-2">
            <Select value={String(c.severity)} onChange={(v) => patch.mutate({ severity: Number(v) })} options={[0, 1, 2, 3].map((n) => ({ value: String(n), label: `Severity ${n}` }))} />
            <Select value={c.status} onChange={(v) => (v === "closed" ? setClosing(true) : patch.mutate({ status: v }))}
              options={["open", "monitoring", "escalated", "closed"].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))} />
          </div>}>
          <Field label="Assessment" hint="What we think is going on and why, in plain words. Saved to the timeline.">
            <Textarea rows={4} value={assessment ?? c.assessment} onChange={(e) => setAssessment(e.target.value)} />
          </Field>
          {assessment !== null && assessment !== c.assessment && (
            <div className="mt-2 flex gap-2"><Button size="sm" variant="primary" loading={patch.isPending} onClick={() => patch.mutate({ assessment }, { onSuccess: () => setAssessment(null) })}>Save assessment</Button>
              <Button size="sm" variant="ghost" onClick={() => setAssessment(null)}>Cancel</Button></div>
          )}
          <p className="mt-3 text-xs text-muted">Auto-attach keywords: {c.keywords.length ? c.keywords.join(", ") : "none"} (all words of one keyword must appear in a headline).</p>
        </Card>
        <Card title="Indicators to watch" subtitle="Click an indicator to move it: watching, seen, cleared.">
          <ul className="space-y-1.5">
            {c.indicators.map((i, n) => (
              <li key={n}><button className="flex w-full items-center gap-2 rounded px-1 py-1 text-left text-sm hover:bg-panel-2" onClick={() => patch.mutate({ indicator: { index: n, state: NEXT_STATE[i.state] } })}>
                <Badge tone={STATE_TONE[i.state]}>{i.state}</Badge><span className="min-w-0 flex-1">{i.text}</span><span className="text-xs text-faint">{ago(i.updated_at)}</span>
              </button></li>
            ))}
          </ul>
          <div className="mt-2 flex gap-2"><Input placeholder="Add an indicator" value={newInd} onChange={(e) => setNewInd(e.target.value)} />
            <Button size="sm" disabled={!newInd.trim()} onClick={() => patch.mutate({ add_indicator: newInd }, { onSuccess: () => setNewInd("") })}><Plus size={14} />Add</Button></div>
        </Card>
        <Card title="Timeline" subtitle={`${c.event_count} public event(s); every change by a person is logged.`}>
          <ol className="space-y-2">
            {(c.timeline ?? []).map((t, n) => (
              <li key={n} className="flex gap-3 text-sm">
                <span className="w-24 shrink-0 text-xs text-faint">{t.at ? ago(t.at) : ""}</span>
                {t.kind === "event" ? (
                  <div className="min-w-0 flex-1">
                    <Link href={`/events/${t.event_id}`} className="hover:underline">{t.title}</Link>
                    <div className="mt-0.5 flex flex-wrap gap-2 text-xs text-muted">
                      <Badge tone={LABEL_TONE[t.label] ?? "warn"}>{t.label.toUpperCase()}</Badge>
                      <span>{t.independent_sources} independent source(s)</span><span>{t.added_by === "auto" ? `auto: ${t.reason}` : t.reason}</span>
                    </div>
                  </div>
                ) : <div className="min-w-0 flex-1 text-muted"><b className="text-fg">{t.by}</b>: {t.what}</div>}
              </li>
            ))}
          </ol>
        </Card>
        <Modal open={closing} onClose={() => setClosing(false)} title="Close this case">
          <Field label="Why is it closed?" hint="Required. For example: threat passed, permit granted, confirmed false alarm.">
            <Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <div className="mt-3 flex justify-end"><Button variant="primary" disabled={!reason.trim()} loading={patch.isPending}
            onClick={() => patch.mutate({ status: "closed", close_reason: reason }, { onSuccess: () => { setClosing(false); setReason(""); } })}>Close case</Button></div>
        </Modal>
      </div>
    )}</Q>
  );
}

function NewCase({ open, onClose, eventId, onCreated }: { open: boolean; onClose: () => void; eventId: number | null; onCreated: (id: number) => void }) {
  const [f, setF] = useState({ title: "", section: "far_left", severity: "1", assessment: "", keywords: "", indicators: "" });
  const create = useAction((b: object) => api<Case>("cases", { body: b }), ["cases"]);
  return (
    <Modal open={open} onClose={onClose} title={eventId ? "Open a case from this event" : "New case"}>
      <div className="space-y-3">
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Section"><Select value={f.section} onChange={(v) => setF({ ...f, section: v })} options={SECTIONS} /></Field>
          <Field label="Severity (0-3)"><Select value={f.severity} onChange={(v) => setF({ ...f, severity: v })} options={[0, 1, 2, 3].map((n) => ({ value: String(n), label: String(n) }))} /></Field>
        </div>
        <Field label="Assessment"><Textarea rows={3} value={f.assessment} onChange={(e) => setF({ ...f, assessment: e.target.value })} /></Field>
        <Field label="Keywords" hint="Comma-separated. New events whose headline has all words of one keyword attach automatically."><Input value={f.keywords} onChange={(e) => setF({ ...f, keywords: e.target.value })} /></Field>
        <Field label="Indicators to watch" hint="One per line."><Textarea rows={3} value={f.indicators} onChange={(e) => setF({ ...f, indicators: e.target.value })} /></Field>
        {create.error && <p className="text-sm text-crit">{String((create.error as Error).message)}</p>}
        <div className="flex justify-end"><Button variant="primary" disabled={f.title.trim().length < 3} loading={create.isPending}
          onClick={() => create.mutate({ title: f.title, section: f.section, severity: Number(f.severity), assessment: f.assessment, event_id: eventId,
            keywords: f.keywords.split(","), indicators: f.indicators.split("\n") }, { onSuccess: (c) => { onCreated(c.id); onClose(); } })}>Open case</Button></div>
      </div>
    </Modal>
  );
}

export default function CasesPage() {
  const params = useSearchParams();
  const fromEvent = params.get("event") ? Number(params.get("event")) : null;
  const [closed, setClosed] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const q = useApi<Listing>(`cases?include_closed=${closed}`);
  useEffect(() => { if (fromEvent) setCreating(true); }, [fromEvent]);
  const selected = sel ?? q.data?.cases[0]?.id ?? null;
  return (
    <Page title="Case Tracking" subtitle="Open security cases: status, timeline, assessment and indicators to watch. New public events attach by keyword."
      actions={<div className="flex items-center gap-2">
        <label className="flex items-center gap-1.5 text-xs text-muted"><input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} />Show closed</label>
        <Button size="sm" variant="primary" onClick={() => setCreating(true)}><Plus size={14} />New case</Button>
      </div>}>
      <Q q={q} isEmpty={(d) => !d.cases.length} empty={<Empty icon={<FolderOpen />}>No cases yet. Open one from a brief item or with New case.</Empty>}>{(d) => (
        <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
          <div className="space-y-2">
            {d.cases.map((c) => (
              <button key={c.id} onClick={() => setSel(c.id)} className={cn("w-full rounded-lg border p-3 text-left", selected === c.id ? "border-accent bg-panel-2" : "border-line hover:border-line-strong")}>
                <div className="flex items-center gap-2">
                  <Badge tone={SEV_TONE[c.severity] ?? "neutral"}>Severity {c.severity}</Badge><Badge>{c.status}</Badge>
                  {c.new_events_24h > 0 && <Badge tone="accent">{c.new_events_24h} new</Badge>}
                </div>
                <div className="mt-1.5 text-sm font-medium">{c.title}</div>
                <div className="mt-1 text-xs text-muted">{c.event_count} event(s) · {c.indicators_seen}/{c.indicators.length} indicators seen · updated {ago(c.updated_at)}</div>
                {c.latest_event && <div className="mt-1 truncate text-xs text-faint">Latest: {c.latest_event.title}</div>}
              </button>
            ))}
            <p className="px-1 text-xs text-faint">{d.definition}</p>
          </div>
          <div>{selected ? <CaseDetail key={selected} id={selected} /> : null}</div>
        </div>
      )}</Q>
      <NewCase open={creating} onClose={() => setCreating(false)} eventId={fromEvent} onCreated={setSel} />
    </Page>
  );
}
