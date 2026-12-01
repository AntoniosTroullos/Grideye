"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Inbox, Send } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, fmtDate } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, Empty, Field, Input, Modal, OriginBadge, Page, Q, Select, SensitivityBadge, Tabs, Textarea, useDebounced } from "@/components/ui";
import { useToast } from "@/components/toast";

type Entry = { id: number; type: string; content: string; company_id: number | null; company: string | null; author: string; created_at: string; sensitivity: string; source_type: string; data_origin: string };
type Emp = { id: number; name: string; title: string; department: string; expertise: string[] };
type KR = { id: number; requester: Emp; recipient: Emp; company_id: number | null; company: string | null; question: string; gap_description: string; rationale: string; status: string; answer: string | null; created_at: string; sent_at: string | null; answered_at: string | null; confirmed_at: string | null };
type Expert = { id: number; employee_id: number; name: string; title: string; department: string; score: number; evidence: string[] };
type Tab = "requests" | "entries" | "experts" | "followups";

function Knowledge() {
  const sp = useSearchParams();
  const [tab, setTab] = useState<Tab>(sp.get("request") ? "requests" : (sp.get("tab") as Tab) || "requests");
  const krs = useApi<{ incoming: KR[]; outgoing: KR[] }>("knowledge-requests");
  const pending = krs.data?.incoming.filter((k) => k.status === "sent" || k.status === "answered").length ?? 0;
  const [ask, setAsk] = useState(false);
  return (
    <Page title="Organizational Knowledge" subtitle="What colleagues know, captured with their confirmation. Answers become knowledge only after the person who wrote them approves."
      actions={<Button variant="primary" size="sm" onClick={() => setAsk(true)}><Send className="h-3.5 w-3.5" />Ask a colleague</Button>}>
      <AskDialog open={ask} onClose={() => setAsk(false)} />
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: "requests", label: <span>Knowledge requests {pending > 0 && <Badge tone="accent" className="ml-1">{pending}</Badge>}</span> },
        { value: "entries", label: "Knowledge base" }, { value: "experts", label: "Find an expert" }, { value: "followups", label: "My follow-ups" },
      ]} />
      <div className="mt-4">
        {tab === "requests" && <Requests q={krs} focus={Number(sp.get("request")) || undefined} />}
        {tab === "entries" && <Entries />}
        {tab === "experts" && <Experts />}
        {tab === "followups" && <FollowUps />}
      </div>
    </Page>
  );
}

function Requests({ q, focus }: { q: ReturnType<typeof useApi<{ incoming: KR[]; outgoing: KR[] }>>; focus?: number }) {
  return (
    <Q q={q}>
      {(d) => (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Incoming" subtitle="Colleagues asking you"><KRList rows={d.incoming} incoming focus={focus} /></Card>
          <Card title="Outgoing" subtitle="Questions you asked"><KRList rows={d.outgoing} focus={focus} /></Card>
        </div>
      )}
    </Q>
  );
}

const STATUS_TONE: Record<string, "neutral" | "accent" | "warn" | "ok" | "crit"> = { draft: "neutral", sent: "accent", answered: "warn", confirmed: "ok", declined: "crit" };

function KRList({ rows, incoming, focus }: { rows: KR[]; incoming?: boolean; focus?: number }) {
  if (!rows.length) return <Empty icon={<Inbox className="h-4 w-4" />}>{incoming ? "No one has asked you anything yet." : "You have not asked anyone yet."}</Empty>;
  return <ul className="space-y-3">{rows.map((k) => <KRItem key={k.id} k={k} incoming={incoming} focused={focus === k.id} />)}</ul>;
}

function KRItem({ k, incoming, focused }: { k: KR; incoming?: boolean; focused?: boolean }) {
  const [answer, setAnswer] = useState(k.answer ?? "");
  const [edit, setEdit] = useState(k.answer ?? "");
  const [sens, setSens] = useState("internal");
  const toast = useToast();
  const act = useAction(({ path, body }: { path: string; body: unknown }) => api(path, { body }), ["knowledge", "auth/me", "briefings"]);
  const run = (path: string, body: unknown, msg: string) => act.mutate({ path, body }, { onSuccess: () => toast(msg), onError: (e) => toast((e as Error).message, "error") });
  useEffect(() => setEdit(k.answer ?? ""), [k.answer]);
  return (
    <li className={cn("rounded-md border p-3", focused ? "border-accent/60" : "border-line")}>
      <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-faint">
        <Badge tone={STATUS_TONE[k.status]}>{k.status}</Badge>
        {incoming ? <span>from <b className="text-fg">{k.requester.name}</b></span> : <span>to <b className="text-fg">{k.recipient.name}</b></span>}
        {k.company && <Link href={`/companies/${k.company_id}`}><Badge tone="blue">{k.company}</Badge></Link>}
        <span>· {ago(k.sent_at ?? k.created_at)}</span>
      </div>
      <p className="mt-1.5 text-[13px]">{k.question}</p>
      {k.rationale && <p className="mt-0.5 text-[11px] text-faint">Why {incoming ? "you" : "them"}: {k.rationale}</p>}

      {incoming && k.status === "sent" && (
        <div className="mt-2 space-y-2">
          <Textarea rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Your answer…" aria-label="Answer" />
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={answer.trim().length < 3} loading={act.isPending} onClick={() => run(`knowledge-requests/${k.id}/answer`, { answer }, "Answer saved. Review and confirm it to add it to the knowledge base.")}>Submit answer</Button>
            <Button size="sm" variant="ghost" onClick={() => run(`knowledge-requests/${k.id}/decline`, {}, "Request declined")}>Decline</Button>
          </div>
        </div>
      )}
      {k.answer && <div className="mt-2 rounded-md bg-panel-2 p-2.5 text-[12.5px]"><div className="mb-0.5 text-[11px] text-faint">Answer{k.answered_at ? ` · ${ago(k.answered_at)}` : ""}</div>{k.answer}</div>}
      {incoming && k.status === "answered" && (
        <div className="mt-2 space-y-2 rounded-md border border-warn/40 p-2.5">
          <p className="text-[11.5px] text-warn">Confirm before this becomes organizational knowledge. You can edit the wording and set who may see it.</p>
          <Textarea rows={2} value={edit} onChange={(e) => setEdit(e.target.value)} aria-label="Knowledge entry text" />
          <div className="flex items-center gap-2">
            <Select label="Access level" value={sens} onChange={setSens} options={[{ value: "internal", label: "Internal (all employees)" }, { value: "confidential", label: "Confidential (cleared staff)" }, { value: "restricted", label: "Restricted" }]} />
            <Button size="sm" variant="primary" loading={act.isPending} onClick={() => run(`knowledge-requests/${k.id}/confirm`, { content: edit, sensitivity: sens }, "Confirmed and stored as knowledge")}><CheckCircle2 className="h-3.5 w-3.5" />Confirm & store</Button>
          </div>
        </div>
      )}
      {k.status === "confirmed" && <p className="mt-1.5 text-[11.5px] text-ok">Stored in the knowledge base {k.confirmed_at && `· ${fmtDate(k.confirmed_at, true)}`}</p>}
    </li>
  );
}

function Entries() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const res = useApi<Entry[]>(`knowledge${dq ? `?q=${encodeURIComponent(dq)}` : ""}`);
  return (
    <Card bodyClass="p-0">
      <div className="border-b border-line px-3.5 py-2.5"><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search findings, commitments, risks…" className="max-w-sm" aria-label="Search knowledge" /></div>
      <div className="p-3.5">
        <Q q={res} empty="No knowledge entries you can access match.">
          {(rows) => (
            <ul className="divide-y divide-line">
              {rows.map((k) => (
                <li key={k.id} className="py-2.5">
                  <div className="flex flex-wrap items-center gap-1"><Badge>{k.type.replace("_", " ")}</Badge><SensitivityBadge s={k.sensitivity} /><OriginBadge o={k.data_origin} />{k.company && <Link href={`/companies/${k.company_id}`}><Badge tone="blue">{k.company}</Badge></Link>}</div>
                  <p className="mt-1 text-[13px]">{k.content}</p>
                  <p className="text-[11px] text-faint">{k.author} · {fmtDate(k.created_at)} · from {k.source_type.replace("_", " ")}</p>
                </li>
              ))}
            </ul>
          )}
        </Q>
      </div>
    </Card>
  );
}

function Experts() {
  const [topic, setTopic] = useState("Voltaris");
  const dt = useDebounced(topic, 300);
  const res = useApi<Expert[]>(dt.trim().length >= 2 ? `experts?topic=${encodeURIComponent(dt)}` : null);
  return (
    <Card title="Who knows about…" subtitle="Ranked from declared expertise, meeting attendance, authored notes and project roles">
      <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Company, technology or topic" className="mb-3 max-w-sm" aria-label="Expertise topic" />
      <Q q={res} empty="No colleague has recorded knowledge on this topic.">
        {(rows) => (
          <ul className="space-y-2.5">
            {rows.map((e) => (
              <li key={e.employee_id} className="rounded-md border border-line p-2.5">
                <div className="flex items-center justify-between"><span className="text-[13px] font-medium">{e.name}</span><span className="text-[11px] text-faint">score {e.score}</span></div>
                <p className="text-[11.5px] text-muted">{e.title}</p>
                <ul className="mt-1 list-disc pl-4 text-[11.5px] text-faint">{e.evidence.map((x, i) => <li key={i}>{x}</li>)}</ul>
              </li>
            ))}
          </ul>
        )}
      </Q>
    </Card>
  );
}

function FollowUps() {
  const res = useApi<{ id: number; title: string; due_date: string | null; status: string; company_id: number | null; source: string }[]>("follow-ups");
  const done = useAction((id: number) => api(`follow-ups/${id}/done`, { body: {} }), ["follow-ups", "briefings"]);
  return (
    <Card title="My follow-ups" subtitle="Created from confirmed meeting notes">
      <Q q={res} empty="No follow-ups. Confirm a meeting note with action items to create some.">
        {(rows) => (
          <ul className="divide-y divide-line">
            {rows.map((t) => (
              <li key={t.id} className="flex items-center gap-2 py-2 text-[12.5px]">
                <input type="checkbox" checked={t.status === "done"} disabled={t.status === "done"} onChange={() => done.mutate(t.id)} aria-label={`Mark ${t.title} done`} />
                <span className={cn("flex-1", t.status === "done" && "text-faint line-through")}>{t.title}</span>
                {t.due_date && <span className="text-[11px] text-faint">due {fmtDate(t.due_date)}</span>}
              </li>
            ))}
          </ul>
        )}
      </Q>
    </Card>
  );
}

function AskDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { me } = useShell();
  const emps = useApi<Emp[]>(open ? "employees" : null);
  const cos = useApi<{ id: number; name: string }[]>(open ? "companies" : null);
  const [to, setTo] = useState("");
  const [company, setCompany] = useState("");
  const [question, setQuestion] = useState("");
  const toast = useToast();
  const send = useAction(() => api("knowledge-requests", { body: { recipient_id: Number(to), company_id: company ? Number(company) : null, question, send: true } }), ["knowledge"]);
  return (
    <Modal open={open} onClose={onClose} title="Ask a colleague">
      <div className="space-y-3">
        <Field label="Colleague"><Select value={to} onChange={setTo} className="w-full" options={[{ value: "", label: "Choose…" }, ...(emps.data ?? []).filter((e) => e.id !== me.id).map((e) => ({ value: String(e.id), label: `${e.name} · ${e.title}` }))]} /></Field>
        <Field label="About (optional)"><Select value={company} onChange={setCompany} className="w-full" options={[{ value: "", label: "No specific company" }, ...(cos.data ?? []).map((c) => ({ value: String(c.id), label: c.name }))]} /></Field>
        <Field label="Question"><Textarea rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} /></Field>
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!to || question.trim().length < 8} loading={send.isPending} onClick={() => send.mutate(undefined, { onSuccess: () => { toast("Request sent"); onClose(); setQuestion(""); }, onError: (e) => toast((e as Error).message, "error") })}>Send</Button></div>
      </div>
    </Modal>
  );
}

export default function KnowledgePage() {
  return <Suspense><Knowledge /></Suspense>;
}
