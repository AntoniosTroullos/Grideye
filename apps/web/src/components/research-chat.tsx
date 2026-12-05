"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Bot, ChevronDown, ChevronRight, Loader2, Send, ShieldCheck, Square, User, Wrench } from "lucide-react";
import { api, streamSSE, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Citation } from "@/lib/types";
import type { AssistantCtx } from "./shell-context";
import { CitationList, CitedMarkdown } from "./citations";
import { Badge, Button, Textarea } from "./ui";
import { useToast } from "./toast";

type Proposal = { status: string; company_id: number; company: string; recipient_id: number; recipient: string; recipient_title: string; rationale: string; question: string; note: string; sent_id?: number };
type ToolCall = { tool: string; args: Record<string, unknown>; denied?: boolean };
export type Msg = { id?: number; role: "user" | "assistant"; content: string; citations?: Citation[]; tool_calls?: ToolCall[]; suggestions?: Proposal[]; provider?: string | null; status?: string; error?: string };

const STARTERS: Record<string, string[]> = {
  default: [
    "What are the most important developments this week?",
    "What does the Helion acquisition of Voltaris mean for our projects?",
    "Which start-ups are developing grid-enhancing technologies?",
    "Who internally knows about Voltaris Cables?",
  ],
  company: ["Prepare a briefing for my next meeting with this company", "What are the strategic implications for us?", "Which colleagues have relevant knowledge?", "Find alternative suppliers"],
  event: ["What does this mean for our projects?", "Who internally should know about this?", "What information is missing?"],
};

export function ResearchChat({ context, conversationId, compact, initialQuestion, onConversation, accessory }: {
  context?: AssistantCtx; conversationId?: number | null; compact?: boolean; initialQuestion?: string; onConversation?: (id: number) => void; accessory?: React.ReactNode;
}) {
  const [cid, setCid] = useState<number | null>(conversationId ?? null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  // Load history only for the conversation this component was opened with, never mid-stream.
  const [initialId] = useState(conversationId ?? null);
  const existing = useApi<{ messages: Msg[]; context_type?: string; context_id?: number }>(initialId ? `research/conversations/${initialId}` : null, { staleTime: Infinity });
  const asked = useRef(false);

  useEffect(() => { if (existing.data) setMsgs(existing.data.messages); }, [existing.data]);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [msgs]);
  useEffect(() => {
    if (initialQuestion && !asked.current && !initialId) { asked.current = true; send(initialQuestion); }
  }, [initialQuestion]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(text: string) {
    const q = text.trim();
    if (q.length < 2 || busy) return;
    setInput("");
    setBusy(true);
    let id = cid;
    try {
      if (!id) {
        const c = await api<{ id: number }>("research/conversations", { body: { title: q.slice(0, 120), context_type: context?.type ?? null, context_id: context?.id ?? null } });
        id = c.id;
        setCid(id);
        onConversation?.(id);
      }
      setMsgs((m) => [...m, { role: "user", content: q }, { role: "assistant", content: "", status: "Planning…" }]);
      const patch = (f: (m: Msg) => Msg) => setMsgs((all) => { const c = [...all]; c[c.length - 1] = f(c[c.length - 1]); return c; });
      abort.current = new AbortController();
      await streamSSE(`research/conversations/${id}/messages`, { content: q }, (e) => {
        if (e.type === "status") patch((m) => ({ ...m, status: String(e.text) }));
        if (e.type === "tool") patch((m) => ({ ...m, tool_calls: [...(m.tool_calls ?? []), ...((e.calls as ToolCall[]) ?? (e.name ? [{ tool: String(e.name), args: (e.args as Record<string, unknown>) ?? {} }] : []))], status: e.name ? `Using ${e.name}…` : m.status }));
        if (e.type === "delta") patch((m) => ({ ...m, content: m.content + String(e.text), status: undefined }));
        if (e.type === "suggestions") patch((m) => ({ ...m, suggestions: e.items as Proposal[] }));
        if (e.type === "done") patch((m) => ({ ...m, content: String(e.text ?? m.content), citations: e.citations as Citation[], provider: String(e.provider ?? ""), status: undefined, tool_calls: (e.tool_calls as ToolCall[]) ?? m.tool_calls }));
        if (e.type === "error") patch((m) => ({ ...m, error: String(e.text), status: undefined }));
      }, abort.current.signal);
    } catch (err) {
      if ((err as Error).name !== "AbortError") setMsgs((m) => [...m.slice(0, -1), { role: "assistant", content: "", error: (err as Error).message }]);
    } finally {
      setBusy(false);
      qc.invalidateQueries({ queryKey: ["research/conversations"] });
    }
  }

  const starters = STARTERS[context?.type ?? "default"];
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {context?.type && (
        <div className="border-b border-line px-3 py-1.5 text-[11.5px] text-muted">
          Context: <span className="text-fg">{context.type} #{context.id}</span>. Answers use this record plus anything you are permitted to see.
        </div>
      )}
      <div className={cn("min-h-0 flex-1 overflow-y-auto", compact ? "px-3 py-3" : "px-5 py-4")}>
        {msgs.length === 0 && !existing.isLoading && (
          <div className="mx-auto max-w-xl py-6">
            <div className="mb-3 flex items-center gap-2 text-[13px] font-semibold"><Bot className="h-4 w-4 text-accent" /> Ask about markets, companies, projects or internal knowledge</div>
            <p className="mb-3 text-[12px] text-muted">Every factual statement links to a stored source, event, internal record or deterministic calculation. Internal records are filtered by your access level. Analysis is labelled as such.</p>
            <div className="grid gap-1.5">
              {starters.map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-md border border-line px-3 py-2 text-left text-[12.5px] text-muted hover:border-accent/50 hover:text-fg">{s}</button>
              ))}
            </div>
          </div>
        )}
        <div className={cn("space-y-4", !compact && "mx-auto max-w-3xl")}>
          {msgs.map((m, i) => <Message key={m.id ?? i} m={m} />)}
        </div>
        <div ref={bottom} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="border-t border-line p-2.5">
        <div className="flex items-end gap-2">
          {accessory}
          <Textarea rows={compact ? 2 : 3} value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a question… (Enter to send, Shift+Enter for a new line)"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} className="resize-none" aria-label="Question" />
          {busy ? (
            <Button type="button" variant="default" onClick={() => abort.current?.abort()} aria-label="Stop"><Square className="h-3.5 w-3.5" /></Button>
          ) : (
            <Button type="submit" variant="primary" disabled={input.trim().length < 2} aria-label="Send"><ArrowUp className="h-4 w-4" /></Button>
          )}
        </div>
      </form>
    </div>
  );
}

function Message({ m }: { m: Msg }) {
  const [showTools, setShowTools] = useState(false);
  const [showSources, setShowSources] = useState(false);
  if (m.role === "user") {
    return (
      <div className="flex items-start gap-2">
        <User className="mt-0.5 h-4 w-4 shrink-0 text-faint" />
        <div className="rounded-md bg-panel-2 px-3 py-2 text-[13px]">{m.content}</div>
      </div>
    );
  }
  return (
    <div className="flex items-start gap-2">
      <Bot className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        {m.status && <div className="flex items-center gap-1.5 text-[12px] text-muted"><Loader2 className="h-3.5 w-3.5 animate-spin" />{m.status}</div>}
        {m.error && <div className="rounded-md border border-crit/40 bg-crit/5 px-3 py-2 text-[12px] text-crit">{m.error}</div>}
        {m.content && <CitedMarkdown text={m.content} citations={m.citations ?? []} />}
        <Proposals items={m.suggestions?.filter((s) => s.status === "draft") ?? []} />
        {(m.tool_calls?.length || m.citations?.length) ? (
          <div className="mt-2 flex flex-wrap items-center gap-3 text-[11.5px] text-faint">
            {!!m.citations?.length && (
              <button onClick={() => setShowSources(!showSources)} className="flex items-center gap-1 hover:text-fg">
                {showSources ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}{m.citations.length} sources
              </button>
            )}
            {!!m.tool_calls?.length && (
              <button onClick={() => setShowTools(!showTools)} className="flex items-center gap-1 hover:text-fg">
                <Wrench className="h-3 w-3" />{m.tool_calls.length} tool calls
              </button>
            )}
            {m.provider && <span title="Answer generator">{m.provider}</span>}
          </div>
        ) : null}
        {showTools && (
          <ul className="mt-1.5 space-y-0.5 rounded-md border border-line bg-bg p-2 font-mono text-[11px] text-muted">
            {m.tool_calls?.map((t, i) => (
              <li key={i}>{t.denied ? "⛔ " : "→ "}{t.tool}({Object.entries(t.args ?? {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")}){t.denied && " · denied by permissions"}</li>
            ))}
          </ul>
        )}
        {showSources && !!m.citations?.length && <div className="mt-2 rounded-md border border-line bg-bg p-2.5"><CitationList citations={m.citations} /></div>}
      </div>
    </div>
  );
}

function Proposals({ items }: { items: Proposal[] }) {
  const [i, setI] = useState(0);
  if (!items.length) return null;
  return (
    <div>
      <ProposalCard key={i} p={items[i]} />
      {items.length > 1 && (
        <div className="mt-1 flex items-center gap-2 text-[11.5px] text-faint">
          {items.length - 1} more unanswered question(s):
          {items.map((it, n) => n !== i && <button key={n} onClick={() => setI(n)} className="text-blue hover:underline">{it.question.slice(0, 48)}…</button>)}
        </div>
      )}
    </div>
  );
}

function ProposalCard({ p }: { p: Proposal }) {
  const [q, setQ] = useState(p.question);
  const [state, setState] = useState<"draft" | "sending" | "sent" | "dismissed">("draft");
  const toast = useToast();
  const qc = useQueryClient();
  if (state === "dismissed") return null;
  return (
    <div className="mt-3 rounded-md border border-accent/40 bg-accent/[0.05] p-3">
      <div className="flex items-center gap-2 text-[12px] font-semibold"><Send className="h-3.5 w-3.5 text-accent" /> Draft knowledge request</div>
      <p className="mt-1 text-[11.5px] text-muted">
        To <span className="text-fg">{p.recipient}</span> ({p.recipient_title}). Why them: {p.rationale}.
      </p>
      {state === "sent" ? (
        <p className="mt-2 flex items-center gap-1.5 text-[12px] text-ok"><ShieldCheck className="h-3.5 w-3.5" /> Sent. {p.recipient} will see it in their notifications. Their answer is stored as knowledge only after they confirm it.</p>
      ) : (
        <>
          <Textarea rows={2} className="mt-2" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Question to colleague" />
          <div className="mt-2 flex items-center gap-2">
            <Button size="sm" variant="primary" loading={state === "sending"} onClick={async () => {
              setState("sending");
              try {
                await api("knowledge-requests", { body: { recipient_id: p.recipient_id, company_id: p.company_id, question: q, gap_description: p.question, rationale: p.rationale, send: true } });
                setState("sent");
                qc.invalidateQueries();
                toast(`Request sent to ${p.recipient}`);
              } catch (e) {
                setState("draft");
                toast((e as Error).message, "error");
              }
            }}>Send request</Button>
            <Button size="sm" variant="ghost" onClick={() => setState("dismissed")}>Dismiss</Button>
            <Badge className="ml-auto">nothing is sent without your confirmation</Badge>
          </div>
        </>
      )}
    </div>
  );
}
