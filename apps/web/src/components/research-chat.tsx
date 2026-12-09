"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Bot, ChevronDown, ChevronRight, Loader2, Send, ShieldCheck, Square, Wrench } from "lucide-react";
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

export type Starter = { text: string; why?: string };

export function ResearchChat({ context, conversationId, compact, initialQuestion, onConversation, accessory, variant, greeting, starters: starterOverride }: {
  context?: AssistantCtx; conversationId?: number | null; compact?: boolean; initialQuestion?: string; onConversation?: (id: number) => void; accessory?: React.ReactNode;
  /** "full": ChatGPT-like page, greeting and composer centred until the first question. */
  variant?: "full"; greeting?: string; starters?: Starter[];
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
      qc.invalidateQueries({ queryKey: ["research/memory"] });
    }
  }

  const starters: Starter[] = starterOverride?.length ? starterOverride : STARTERS[context?.type ?? "default"].map((text) => ({ text }));
  const full = variant === "full";
  const empty = msgs.length === 0 && !existing.isLoading && !initialId;
  const composer = (
    <Composer value={input} onChange={setInput} onSend={() => send(input)} busy={busy} onStop={() => abort.current?.abort()} accessory={accessory} big={full} autoFocus={full} />
  );
  const contextLine = context?.type && (
    <div className={cn("text-[11.5px] text-muted", full ? "mx-auto mb-2 max-w-3xl px-1" : "border-b border-line px-3 py-1.5")}>
      Context: <span className="text-fg">{context.label ?? `${context.type} #${context.id}`}</span>. Answers use this record plus anything you are permitted to see.
    </div>
  );

  if (full && empty) {
    return (
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-3 pb-[12vh] md:px-6">
        <h2 className="mb-6 text-center text-[26px] font-medium tracking-tight text-fg">{greeting ?? "What would you like to know?"}</h2>
        <div className="w-full max-w-3xl">
          {contextLine}
          {composer}
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {starters.slice(0, 6).map((s) => (
              <button key={s.text} onClick={() => send(s.text)} className="rounded-xl border border-line bg-panel/60 px-3.5 py-2.5 text-left transition hover:border-accent/50 hover:bg-panel-2">
                <span className="block text-[12.5px] text-fg">{s.text}</span>
                {s.why && <span className="mt-0.5 block text-[11px] text-faint">{s.why}</span>}
              </button>
            ))}
          </div>
          <p className="mt-4 text-center text-[11px] text-faint">Every factual statement links to a source, event, internal record or deterministic calculation. Internal records are filtered by your access level.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {!full && contextLine}
      <div className={cn("min-h-0 flex-1 overflow-y-auto", compact ? "px-3 py-3" : "px-3 py-4 md:px-5 md:py-6")}>
        {empty && (
          <div className="mx-auto max-w-xl py-6">
            <div className="mb-3 flex items-center gap-2 text-[13px] font-semibold"><Bot className="h-4 w-4 text-accent" /> Ask about markets, companies, projects or internal knowledge</div>
            <p className="mb-3 text-[12px] text-muted">Every factual statement links to a stored source, event, internal record or deterministic calculation. Internal records are filtered by your access level. Analysis is labelled as such.</p>
            <div className="grid gap-1.5">
              {starters.map((s) => (
                <button key={s.text} onClick={() => send(s.text)} className="rounded-md border border-line px-3 py-2 text-left text-[12.5px] text-muted hover:border-accent/50 hover:text-fg">{s.text}</button>
              ))}
            </div>
          </div>
        )}
        <div className={cn("space-y-5", !compact && "mx-auto max-w-3xl")}>
          {full && contextLine}
          {msgs.map((m, i) => <Message key={m.id ?? i} m={m} />)}
        </div>
        <div ref={bottom} />
      </div>
      <div className={cn(full ? "px-2 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-1 md:px-5 md:pb-5" : "border-t border-line p-2.5")}>
        <div className={cn(full && "mx-auto max-w-3xl")}>{composer}</div>
        {full && <p className="mt-2 text-center text-[10.5px] text-faint">GRIDEYE can be wrong. Check the cited sources; model results are screening, not measurements.</p>}
      </div>
    </div>
  );
}

/** Pill-shaped composer: grows with the text, Enter sends, Shift+Enter adds a line. */
export function Composer({ value, onChange, onSend, busy, onStop, accessory, big, autoFocus, placeholder }: {
  value: string; onChange: (v: string) => void; onSend: () => void; busy?: boolean; onStop?: () => void; accessory?: React.ReactNode; big?: boolean; autoFocus?: boolean; placeholder?: string;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const t = ref.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = `${Math.min(t.scrollHeight, 200)}px`;
  }, [value]);
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSend(); }}
      className={cn("flex items-end gap-1.5 rounded-[26px] border border-line-strong bg-panel-2 p-1.5 shadow-lg shadow-black/20 focus-within:border-accent/60", big && "p-2")}>
      <textarea ref={ref} rows={1} value={value} autoFocus={autoFocus} onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder ?? "Ask GRIDEYE anything…"} aria-label="Question"
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSend(); } }}
        className={cn("max-h-[200px] min-h-[36px] flex-1 resize-none bg-transparent px-3 py-2 text-fg placeholder:text-faint focus:outline-none", big ? "text-[14.5px]" : "text-[13px]")} />
      {accessory}
      {busy ? (
        <button type="button" onClick={onStop} aria-label="Stop" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-fg text-bg"><Square className="h-3.5 w-3.5" /></button>
      ) : (
        <button type="submit" disabled={value.trim().length < 2} aria-label="Send" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-accent text-white transition disabled:bg-line-strong disabled:text-faint"><ArrowUp className="h-4 w-4" /></button>
      )}
    </form>
  );
}

function Message({ m }: { m: Msg }) {
  const [showTools, setShowTools] = useState(false);
  const [showSources, setShowSources] = useState(false);
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-panel-2 px-3.5 py-2 text-[13px]">{m.content}</div>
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
