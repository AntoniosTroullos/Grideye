"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Brain, ChevronDown, ExternalLink, Gauge, History, MessageSquare, Mic, Minimize2, PanelLeft, Search, Square, SquarePen, X } from "lucide-react";
import Link from "next/link";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ROLE_LABELS } from "@/lib/format";
import { Composer, ResearchChat } from "./research-chat";
import { useShell, type AssistantCtx } from "./shell-context";

type Mode = "chat" | "voice";
type Conv = { id: number; title: string; updated_at: string; context_type: string | null; context_id: number | null };
type Memory = {
  profile: { name: string; title: string | null; department: string | null; role: string };
  followed: { id: number; name: string; link: string }[];
  recent_topics: { id: number; title: string }[];
  questions_asked: number;
  prompts: { text: string; why: string; link: string }[];
  note: string;
};

/**
 * The assistant on every page. Minimised it is a chat bar at the bottom of the frame; asking (typing or the
 * microphone) lifts it into a full ChatGPT-style page with past conversations and what GRIDEYE remembers about
 * you. The minimise button at the top drops it back to the bar and keeps the conversation.
 */
export function ChatDock({ open, ctx, navWidth, onOpen, onClose }: {
  open: boolean; ctx: AssistantCtx; navWidth: number; onOpen: (ctx?: AssistantCtx) => void; onClose: () => void;
}) {
  const { me } = useShell();
  const path = usePathname();
  const qc = useQueryClient();
  const [mounted, setMounted] = useState(false);
  const [mode, setMode] = useState<Mode>("chat");
  const [active, setActive] = useState<number | null>(null);
  const [chatKey, setChatKey] = useState(0);
  const [pending, setPending] = useState<{ prompt?: string; ctx: AssistantCtx }>({ ctx: null });
  const [draft, setDraft] = useState("");
  const [filter, setFilter] = useState("");
  const [showMemory, setShowMemory] = useState(true);
  // Phones: the chat list is a drawer over the conversation instead of a fixed column.
  const [showSide, setShowSide] = useState(false);
  const convs = useApi<Conv[]>(mounted ? "research/conversations" : null);
  const memory = useApi<Memory>(open ? "research/memory" : null);

  // A new ask from anywhere in the app (bar, map, company page) starts a fresh conversation with that context.
  const consumed = useRef<AssistantCtx>(null);
  useEffect(() => {
    if (!open) return;
    setMounted(true);
    if (ctx !== consumed.current && (ctx?.prompt || ctx?.type)) {
      consumed.current = ctx;
      setPending({ prompt: ctx.prompt, ctx });
      setActive(null);
      setChatKey((k) => k + 1);
      setMode("chat");
    }
  }, [open, ctx]);
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);

  function newChat() { setActive(null); setPending({ ctx: null }); setChatKey((k) => k + 1); setMode("chat"); setShowSide(false); }
  function openConv(id: number) { setActive(id); setPending({ ctx: null }); setChatKey((k) => k + 1); setMode("chat"); setShowSide(false); }
  function submitBar() {
    const q = draft.trim();
    if (q.length < 2) return;
    setDraft("");
    onOpen({ ...(contextFromPath(path) ?? {}), prompt: q });
  }

  const first = me.name.split(" ")[0];
  const hour = new Date().getHours();
  const greeting = `${hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening"}, ${first}. What would you like to know${topicFor(path, pending.ctx)}?`;
  const list = (convs.data ?? []).filter((c) => !filter || c.title.toLowerCase().includes(filter.toLowerCase()));
  const groups = groupByDay(list);
  const activeTitle = convs.data?.find((c) => c.id === active)?.title;
  const hideBar = open || path.startsWith("/research");
  // Pages with their own chat box: on phones one composer at the bottom is enough.
  const ownComposer = ["/scenario-builder", "/what-if"].some((p) => path.startsWith(p));

  return (
    <>
      {/* Minimised: the chat bar at the bottom of the frame */}
      <div className={cn("pointer-events-none fixed bottom-[max(0.75rem,env(safe-area-inset-bottom))] left-0 right-0 z-40 flex justify-center px-3 transition-all duration-300 md:bottom-4 md:left-[var(--gx-nav)] md:px-6",
        hideBar ? "translate-y-6 opacity-0" : "translate-y-0 opacity-100", ownComposer && "max-md:hidden")} style={{ "--gx-nav": `${navWidth}px` } as React.CSSProperties} aria-hidden={hideBar}>
        <div className={cn("w-full max-w-[720px]", !hideBar && "pointer-events-auto")}>
          <Composer value={draft} onChange={setDraft} onSend={submitBar} placeholder="Ask GRIDEYE anything…"
            accessory={<>
              <IconBtn label="Open chat history" onClick={() => onOpen(null)}><History className="h-4 w-4" /></IconBtn>
              <IconBtn label="Ask by voice" onClick={() => { onOpen(null); setMode("voice"); }}><Mic className="h-4 w-4" /></IconBtn>
            </>} />
        </div>
      </div>

      {/* Expanded: full chat page */}
      {mounted && (
        <div role="dialog" aria-modal="true" aria-label="GRIDEYE assistant" aria-hidden={!open}
          className={cn("fixed inset-0 z-50 flex origin-bottom bg-bg transition-[transform,opacity] duration-300 ease-out",
            open ? "translate-y-0 scale-100 opacity-100" : "pointer-events-none translate-y-[60%] scale-[0.97] opacity-0")}>
          {showSide && <button aria-label="Close chat list" onClick={() => setShowSide(false)} className="absolute inset-0 z-10 bg-black/60 md:hidden" />}
          <aside className={cn("flex w-[280px] shrink-0 flex-col border-r border-line bg-panel max-md:absolute max-md:inset-y-0 max-md:left-0 max-md:z-20 max-md:w-[86vw] max-md:max-w-[320px] max-md:shadow-2xl max-md:transition-transform",
            !showSide && "max-md:-translate-x-full")}>
            <div className="flex h-14 items-center gap-2 px-3">
              <Gauge className="h-5 w-5 text-accent" />
              <span className="text-[13px] font-semibold tracking-[0.18em]">GRIDEYE</span>
              <span className="ml-1 rounded bg-accent/15 px-1.5 py-0.5 text-[10px] font-medium text-accent">AI</span>
              <button onClick={() => setShowSide(false)} aria-label="Close chat list" className="ml-auto flex h-9 w-9 items-center justify-center rounded-md text-muted hover:text-fg md:hidden"><X className="h-5 w-5" /></button>
            </div>
            <div className="space-y-1 px-2">
              <SideBtn onClick={newChat} icon={<SquarePen className="h-4 w-4" />}>New chat</SideBtn>
              <label className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-muted focus-within:bg-panel-2">
                <Search className="h-4 w-4 shrink-0" />
                <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Search chats" aria-label="Search chats" className="w-full bg-transparent text-fg placeholder:text-muted focus:outline-none" />
              </label>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
              <div className="mt-3 rounded-xl border border-line bg-bg/40">
                <button onClick={() => setShowMemory(!showMemory)} className="flex w-full items-center gap-2 px-3 py-2 text-[12px] font-semibold">
                  <Brain className="h-3.5 w-3.5 text-accent" /> Memory
                  <ChevronDown className={cn("ml-auto h-3.5 w-3.5 text-faint transition", !showMemory && "-rotate-90")} />
                </button>
                {showMemory && (
                  <div className="space-y-2.5 px-3 pb-3 text-[11.5px]">
                    {memory.isLoading && <p className="text-faint">Loading…</p>}
                    {memory.data && <>
                      <div>
                        <div className="text-fg">{memory.data.profile.name}</div>
                        <div className="text-faint">{[memory.data.profile.title, ROLE_LABELS[me.active_role] ?? me.active_role].filter(Boolean).join(" · ")}</div>
                      </div>
                      {memory.data.followed.length > 0 && (
                        <div>
                          <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">You follow</div>
                          <div className="flex flex-wrap gap-1">
                            {memory.data.followed.map((f) => (
                              <Link key={f.id} href={f.link} onClick={onClose} className="rounded-full border border-line px-2 py-0.5 text-muted hover:border-accent/50 hover:text-fg">{f.name}</Link>
                            ))}
                          </div>
                        </div>
                      )}
                      <div>
                        <div className="mb-1 text-[10.5px] uppercase tracking-wide text-faint">Connected to your data</div>
                        <ul className="space-y-1">
                          {memory.data.prompts.slice(0, 4).map((pr) => (
                            <li key={pr.text} className="flex items-start gap-1.5">
                              <button onClick={() => onOpen({ prompt: pr.text })} className="flex-1 text-left text-muted hover:text-fg">{pr.text}</button>
                              <Link href={pr.link} onClick={onClose} title={`Open: ${pr.why}`} aria-label="Open in the app" className="mt-0.5 text-faint hover:text-blue"><ExternalLink className="h-3 w-3" /></Link>
                            </li>
                          ))}
                        </ul>
                      </div>
                      <p className="text-[10.5px] leading-snug text-faint">{memory.data.questions_asked} questions asked. {memory.data.note}</p>
                    </>}
                  </div>
                )}
              </div>

              {groups.map(([label, items]) => (
                <div key={label} className="mt-4">
                  <div className="px-2.5 pb-1 text-[11px] font-medium text-faint">{label}</div>
                  {items.map((c) => (
                    <button key={c.id} onClick={() => openConv(c.id)} title={c.title}
                      className={cn("flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12.5px] hover:bg-panel-2", active === c.id ? "bg-panel-2 text-fg" : "text-muted")}>
                      <span className="truncate">{c.title}</span>
                      {c.context_type && <span className="ml-auto shrink-0 text-[10px] text-faint">{c.context_type}</span>}
                    </button>
                  ))}
                </div>
              ))}
              {convs.data?.length === 0 && <p className="px-2.5 pt-4 text-[12px] text-faint">No conversations yet. They are saved here automatically.</p>}
            </div>
            <p className="border-t border-line p-3 text-[10.5px] leading-snug text-faint">Tools run with your permissions. Restricted records are never sent to the model or shown in answers.</p>
          </aside>

          {/* A link inside an answer (map scenario, company, event) drops the chat to the bar so the page shows. */}
          <section className="flex min-w-0 flex-1 flex-col" onClickCapture={(e) => {
            const a = (e.target as HTMLElement).closest("a");
            if (a && a.getAttribute("href")?.startsWith("/")) onClose();
          }}>
            <header className="flex h-14 items-center gap-2 px-2 md:px-4">
              <button onClick={() => setShowSide(true)} aria-label="Show chats and memory" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-muted hover:bg-panel-2 hover:text-fg md:hidden"><PanelLeft className="h-5 w-5" /></button>
              <div className="min-w-0 flex-1 truncate text-[13.5px] font-medium">{active ? activeTitle ?? "Conversation" : pending.prompt ? pending.prompt.slice(0, 80) : "New chat"}</div>
              <div className="flex rounded-lg border border-line p-0.5" role="tablist" aria-label="Input mode">
                {(["chat", "voice"] as Mode[]).map((m) => (
                  <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                    className={cn("flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] max-md:py-1.5", mode === m ? "bg-accent/20 text-fg" : "text-faint hover:text-fg")}>
                    {m === "chat" ? <MessageSquare className="h-3 w-3" /> : <Mic className="h-3 w-3" />}<span className="max-sm:sr-only">{m === "chat" ? "Chat" : "Voice"}</span>
                  </button>
                ))}
              </div>
              <button onClick={onClose} title="Minimise to the bottom bar (Esc)" aria-label="Minimise chat"
                className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-[12px] text-muted hover:border-line-strong hover:text-fg">
                <Minimize2 className="h-3.5 w-3.5" /><span className="max-sm:sr-only">Minimise</span>
              </button>
            </header>
            {mode === "chat" ? (
              <ResearchChat key={chatKey} variant="full" conversationId={active} initialQuestion={active ? undefined : pending.prompt}
                context={pending.ctx?.type ? pending.ctx : null} greeting={greeting}
                starters={memory.data?.prompts.map((p) => ({ text: p.text, why: p.why }))}
                onConversation={(id) => { setActive(id); qc.invalidateQueries({ queryKey: ["research/memory"] }); }}
                accessory={<IconBtn label="Ask by voice" onClick={() => setMode("voice")}><Mic className="h-4 w-4" /></IconBtn>} />
            ) : (
              <div className="mx-auto flex w-full max-w-md min-h-0 flex-1 flex-col"><VoicePanel onTypeInstead={() => setMode("chat")} /></div>
            )}
          </section>
        </div>
      )}
    </>
  );
}

/** The greeting follows where the chat was opened from: "…know about the grid?", "…about this company?". */
function topicFor(path: string, ctx: AssistantCtx): string {
  if (ctx?.type === "company") return ` about ${ctx.label ?? "this company"}`;
  if (ctx?.type === "event") return " about this event";
  const t: [string, string][] = [["/infrastructure", " about the grid"], ["/live-grid", " about the live grid"], ["/simulation", " about the market simulation"],
    ["/market", " about the market"], ["/regulatory", " about regulation and policy"], ["/projects", " about our projects"], ["/companies", " about companies and partners"],
    ["/strategy", " about our strategy"], ["/innovation", " about innovation and technology"], ["/alerts", " about risks and alerts"], ["/knowledge", " from our internal knowledge"],
    ["/map", " about what is happening where"], ["/scenarios", " about our scenarios"]];
  return t.find(([p]) => path.startsWith(p))?.[1] ?? "";
}

function contextFromPath(path: string): AssistantCtx {
  const m = path.match(/^\/(companies|events)\/(\d+)/);
  if (!m) return null;
  return { type: m[1] === "companies" ? "company" : "event", id: Number(m[2]) };
}

function groupByDay(list: Conv[]): [string, Conv[]][] {
  const now = Date.now();
  const out: Record<string, Conv[]> = {};
  for (const c of list) {
    const d = (now - new Date(c.updated_at).getTime()) / 86_400_000;
    const k = d < 1 ? "Today" : d < 2 ? "Yesterday" : d < 7 ? "Previous 7 days" : d < 30 ? "Previous 30 days" : "Older";
    (out[k] ??= []).push(c);
  }
  return ["Today", "Yesterday", "Previous 7 days", "Previous 30 days", "Older"].filter((k) => out[k]).map((k) => [k, out[k]]);
}

function SideBtn({ onClick, icon, children }: { onClick: () => void; icon: React.ReactNode; children: React.ReactNode }) {
  return <button onClick={onClick} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-fg hover:bg-panel-2">{icon}{children}</button>;
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} title={label} aria-label={label}
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-muted hover:bg-panel hover:text-fg">{children}</button>
  );
}

/**
 * Voice input, visual only for now: it can listen to the microphone to show the level, but it does not
 * transcribe, store or send audio anywhere. The recording is discarded when it stops.
 */
function VoicePanel({ onTypeInstead }: { onTypeInstead: () => void }) {
  const [state, setState] = useState<"idle" | "recording" | "done">("idle");
  const [secs, setSecs] = useState(0);
  const [levels, setLevels] = useState<number[]>(() => Array(28).fill(0.08));
  const [micNote, setMicNote] = useState<string | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audio = useRef<AudioContext | null>(null);
  const raf = useRef<number | null>(null);

  function stopAudio() {
    if (raf.current) cancelAnimationFrame(raf.current);
    stream.current?.getTracks().forEach((t) => t.stop());
    audio.current?.close().catch(() => {});
    stream.current = null; audio.current = null; raf.current = null;
  }
  useEffect(() => stopAudio, []);
  useEffect(() => {
    if (state !== "recording") return;
    const id = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [state]);

  async function start() {
    setSecs(0); setMicNote(null); setState("recording");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.current = s;
      const ctx = new AudioContext();
      audio.current = ctx;
      const an = ctx.createAnalyser();
      an.fftSize = 64;
      ctx.createMediaStreamSource(s).connect(an);
      const buf = new Uint8Array(an.frequencyBinCount);
      const tick = () => {
        an.getByteFrequencyData(buf);
        setLevels(Array.from({ length: 28 }, (_, i) => Math.max(0.08, buf[i % buf.length] / 255)));
        raf.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      // No microphone or permission refused: keep the visual so the flow can still be shown.
      setMicNote("Microphone not available, so this is a preview of the recording screen.");
      const tick = () => {
        const t = performance.now() / 180;
        setLevels(Array.from({ length: 28 }, (_, i) => 0.15 + 0.5 * Math.abs(Math.sin(t + i * 0.55)) * (0.6 + 0.4 * Math.sin(t / 3 + i))));
        raf.current = requestAnimationFrame(tick);
      };
      tick();
    }
  }
  function stop() {
    stopAudio();
    setLevels(Array(28).fill(0.08));
    setState("done");
  }
  const mmss = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;

  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-5 px-6 text-center">
      <p className="text-[13px] font-medium">{state === "recording" ? "Listening…" : state === "done" ? `Recorded ${mmss}` : "Ask your question out loud"}</p>
      <div className="flex h-16 items-center gap-[3px]" aria-hidden>
        {levels.map((l, i) => (
          <span key={i} className={cn("w-[5px] rounded-full transition-[height] duration-75", state === "recording" ? "bg-accent" : "bg-line-strong")} style={{ height: `${Math.round(8 + l * 56)}px` }} />
        ))}
      </div>
      <button onClick={state === "recording" ? stop : start} aria-label={state === "recording" ? "Stop recording" : "Start recording"}
        className={cn("relative flex h-20 w-20 items-center justify-center rounded-full text-white shadow-lg transition",
          state === "recording" ? "bg-crit shadow-crit/30" : "bg-accent shadow-accent/30 hover:brightness-110")}>
        {state === "recording" && <span className="absolute inset-0 animate-ping rounded-full bg-crit/40" />}
        {state === "recording" ? <Square className="relative h-7 w-7" /> : <Mic className="h-8 w-8" />}
      </button>
      <p className="h-4 text-[12px] tabular-nums text-muted">{state === "recording" ? mmss : state === "done" ? "Tap the microphone to record again" : "Tap to start, tap again to stop"}</p>
      <div className="w-full rounded-lg border border-line bg-bg/60 px-3 py-2.5 text-left text-[11.5px] text-muted">
        <span className="font-medium text-fg">Voice answers are coming soon.</span> Speech-to-text is not connected yet, so recordings are not transcribed,
        stored or sent anywhere; they are discarded when you stop. {micNote}
      </div>
      <button onClick={onTypeInstead} className="text-[12px] text-blue hover:underline">Type your question instead</button>
    </div>
  );
}
