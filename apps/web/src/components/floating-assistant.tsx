"use client";

import { useEffect, useRef, useState } from "react";
import { Maximize2, Mic, MessageSquare, Sparkles, Square, X } from "lucide-react";
import Link from "next/link";
import { cn } from "@/lib/cn";
import { ROLE_LABELS } from "@/lib/format";
import { ResearchChat } from "./research-chat";
import { useShell, type AssistantCtx } from "./shell-context";

type Mode = "chat" | "voice";

/** The assistant as a floating bubble, bottom right, on every page: text chat or voice. */
export function FloatingAssistant({ open, ctx, onOpen, onClose }: { open: boolean; ctx: AssistantCtx; onOpen: () => void; onClose: () => void }) {
  const { me } = useShell();
  const [mode, setMode] = useState<Mode>("chat");
  useEffect(() => { if (ctx?.prompt) setMode("chat"); }, [ctx]);
  return (
    <>
      {open && (
        <div role="dialog" aria-label="GRIDEYE assistant"
          className="fixed bottom-[88px] right-5 z-50 flex h-[min(620px,calc(100vh-120px))] w-[min(420px,calc(100vw-40px))] flex-col overflow-hidden rounded-2xl border border-line-strong bg-panel shadow-2xl shadow-black/50">
          <div className="flex items-center gap-2 border-b border-line bg-panel-2/60 px-3.5 py-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent/20"><Sparkles className="h-3.5 w-3.5 text-accent" /></span>
            <div className="min-w-0 flex-1 leading-tight">
              <div className="text-[13px] font-semibold">Ask GRIDEYE</div>
              <div className="truncate text-[10.5px] text-faint">{ROLE_LABELS[me.active_role] ?? me.active_role} · answers cite their sources</div>
            </div>
            <div className="flex rounded-lg border border-line p-0.5" role="tablist" aria-label="Input mode">
              {(["chat", "voice"] as Mode[]).map((m) => (
                <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                  className={cn("flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px]", mode === m ? "bg-accent/20 text-fg" : "text-faint hover:text-fg")}>
                  {m === "chat" ? <MessageSquare className="h-3 w-3" /> : <Mic className="h-3 w-3" />}{m === "chat" ? "Chat" : "Voice"}
                </button>
              ))}
            </div>
            <Link href="/research" onClick={onClose} title="Open full research page" aria-label="Open full research page" className="rounded-md p-1 text-faint hover:text-fg"><Maximize2 className="h-3.5 w-3.5" /></Link>
            <button aria-label="Close assistant" onClick={onClose} className="rounded-md p-1 text-faint hover:text-fg"><X className="h-4 w-4" /></button>
          </div>
          {mode === "chat" ? (
            <ResearchChat key={JSON.stringify(ctx)} context={ctx?.type ? ctx : null} initialQuestion={ctx?.prompt} compact accessory={<MicButton onClick={() => setMode("voice")} />} />
          ) : (
            <VoicePanel onTypeInstead={() => setMode("chat")} />
          )}
        </div>
      )}
      <button onClick={open ? onClose : onOpen} aria-label={open ? "Close assistant" : "Ask GRIDEYE"} aria-expanded={open}
        className={cn("group fixed bottom-5 right-5 z-50 flex h-14 items-center gap-2 rounded-full bg-accent pl-4 pr-5 text-[13px] font-semibold text-white shadow-xl shadow-accent/30 transition hover:brightness-110", open && "pr-4")}>
        {open ? <X className="h-5 w-5" /> : <><Sparkles className="h-5 w-5" /><span>Ask GRIDEYE</span></>}
      </button>
    </>
  );
}

function MicButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} title="Ask by voice" aria-label="Ask by voice"
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-line text-muted hover:border-accent/50 hover:text-accent">
      <Mic className="h-4 w-4" />
    </button>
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
