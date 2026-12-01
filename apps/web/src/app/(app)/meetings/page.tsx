"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CalendarDays, CheckCircle2, Mic, MicOff, Plus, Trash2 } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, Empty, Input, Loading, OriginBadge, Page, Q, Select, SensitivityBadge, Textarea } from "@/components/ui";
import { useToast } from "@/components/toast";

type MeetingRow = { id: number; title: string; company_id: number | null; company: string | null; starts_at: string; ends_at: string; status: string; location: string; participants: string[]; sensitivity: string; data_origin: string; needs_note?: boolean; note_status?: string[] };
type Note = { id: number; author: string; author_id: number; raw_text: string; extracted: Extracted; status: string; created_at: string; input_mode: string };
type Extracted = { company?: string | null; company_id?: number | null; topics?: string[]; findings?: string[]; open_questions?: string[]; commitments?: string[]; follow_ups?: string[]; opportunities?: string[]; risks?: string[]; dates?: string[]; extracted_by?: string };
type Meeting = MeetingRow & { agenda: string; participant_ids: number[]; notes: Note[]; is_participant: boolean };

const SECTIONS: [keyof Extracted, string][] = [["findings", "Findings"], ["commitments", "Commitments"], ["open_questions", "Open questions"], ["follow_ups", "Follow-up actions"], ["risks", "Risks"], ["opportunities", "Opportunities"]];

function Meetings() {
  const sp = useSearchParams();
  const [scope, setScope] = useState("mine");
  const [sel, setSel] = useState<number | null>(Number(sp.get("m")) || null);
  const list = useApi<MeetingRow[]>(`meetings?scope=${scope}`);
  useEffect(() => { if (!sel && list.data?.length) setSel((list.data.find((m) => m.needs_note) ?? list.data[list.data.length - 1]).id); }, [list.data, sel]);
  const [now] = useState(() => Date.now());
  return (
    <Page title="Meetings & Calendar" subtitle="After a meeting, add notes. GRIDEYE extracts findings, commitments and open questions; nothing is stored as knowledge until you confirm it.">
      <div className="grid gap-4 xl:grid-cols-[380px_minmax(0,1fr)]">
        <Card title="Meetings" actions={<Select label="Scope" value={scope} onChange={setScope} options={[{ value: "mine", label: "My meetings" }, { value: "all", label: "All I can access" }]} />} bodyClass="p-0">
          <div className="p-3.5 pt-2">
            <Q q={list} empty="No meetings in range.">
              {(rows) => (
                <ul className="-mx-3.5">
                  {[...rows].sort((a, b) => +new Date(b.starts_at) - +new Date(a.starts_at)).map((m) => (
                    <li key={m.id}>
                      <button onClick={() => setSel(m.id)} className={cn("w-full border-l-2 px-3.5 py-2 text-left hover:bg-panel-2", sel === m.id ? "border-accent bg-panel-2" : "border-transparent")}>
                        <div className="flex items-center gap-1.5 text-[11px] text-faint"><CalendarDays className="h-3 w-3" />{fmtDate(m.starts_at, true)}{+new Date(m.starts_at) > now && <Badge tone="blue">upcoming</Badge>}{m.needs_note && <Badge tone="warn">notes needed</Badge>}</div>
                        <div className="mt-0.5 text-[12.5px] font-medium">{m.title}</div>
                        <div className="text-[11px] text-faint">{m.participants.join(", ")}</div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Q>
          </div>
        </Card>
        {sel ? <MeetingDetail id={sel} /> : <Card><Empty>Select a meeting.</Empty></Card>}
      </div>
    </Page>
  );
}

function MeetingDetail({ id }: { id: number }) {
  const q = useApi<Meeting>(`meetings/${id}`);
  const { me } = useShell();
  const complete = useAction(() => api(`meetings/${id}/complete`, { body: {} }), ["meetings"]);
  if (q.isLoading) return <Card><Loading rows={6} /></Card>;
  if (!q.data) return <Card><Empty>Meeting not available.</Empty></Card>;
  const m = q.data;
  const mine = m.notes.filter((n) => n.author_id === me.id);
  const pending = mine.find((n) => n.status === "pending_review");
  return (
    <div className="space-y-4">
      <Card title={m.title} subtitle={`${fmtDate(m.starts_at, true)} – ${new Date(m.ends_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} · ${m.location}`}
        actions={<><SensitivityBadge s={m.sensitivity} /><OriginBadge o={m.data_origin} /><Badge>{m.status}</Badge></>}>
        <dl className="grid grid-cols-2 gap-3 text-[12.5px]">
          <div><dt className="text-[11px] text-faint">Company</dt><dd>{m.company_id ? <Link className="text-blue hover:underline" href={`/companies/${m.company_id}`}>{m.company}</Link> : "—"}</dd></div>
          <div><dt className="text-[11px] text-faint">Participants</dt><dd>{m.participants.join(", ")}</dd></div>
          <div className="col-span-2"><dt className="text-[11px] text-faint">Agenda</dt><dd className="text-muted">{m.agenda || "—"}</dd></div>
        </dl>
        {m.is_participant && m.status === "scheduled" && new Date(m.ends_at) < new Date() && <Button size="sm" className="mt-3" onClick={() => complete.mutate(undefined)}>Mark as completed</Button>}
      </Card>
      {pending ? <Review note={pending} /> : m.is_participant ? <NoteForm meetingId={m.id} /> : null}
      <Card title="Notes" subtitle="Confirmed notes from participants">
        {m.notes.filter((n) => n.status === "confirmed").length === 0 ? <p className="text-[12px] text-faint">No confirmed notes yet.</p> :
          <ul className="space-y-3">{m.notes.filter((n) => n.status === "confirmed").map((n) => (
            <li key={n.id} className="text-[12.5px]"><p>{n.raw_text}</p><p className="mt-0.5 text-[11px] text-faint">{n.author} · {fmtDate(n.created_at, true)} · {n.input_mode}</p>
              <div className="mt-1 flex flex-wrap gap-1">{SECTIONS.flatMap(([k, label]) => ((n.extracted?.[k] as string[] | undefined)?.length ? [<Badge key={k}>{(n.extracted[k] as string[]).length} {label.toLowerCase()}</Badge>] : []))}</div></li>))}</ul>}
      </Card>
    </div>
  );
}

function NoteForm({ meetingId }: { meetingId: number }) {
  const [text, setText] = useState("");
  const [mode, setMode] = useState<"text" | "voice">("text");
  const [listening, setListening] = useState(false);
  const rec = useRef<{ stop: () => void } | null>(null);
  const toast = useToast();
  const submit = useAction(() => api(`meetings/${meetingId}/notes`, { body: { text, input_mode: mode } }), [`meetings/${meetingId}`]);
  const speech = typeof window !== "undefined" && ((window as unknown as Record<string, unknown>).SpeechRecognition || (window as unknown as Record<string, unknown>).webkitSpeechRecognition);

  function toggleMic() {
    if (listening) { rec.current?.stop(); setListening(false); return; }
    const SR = speech as unknown as new () => { lang: string; continuous: boolean; interimResults: boolean; onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> ; resultIndex: number }) => void; onend: () => void; start: () => void; stop: () => void };
    const r = new SR();
    r.lang = "en-GB"; r.continuous = true; r.interimResults = false;
    r.onresult = (e) => { for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) setText((t) => (t ? t + " " : "") + e.results[i][0].transcript.trim() + "."); };
    r.onend = () => setListening(false);
    r.start(); rec.current = r; setListening(true); setMode("voice");
  }

  return (
    <Card title="Add your notes" subtitle="Type or dictate. Extraction is rule-based (rules-v1) and you review everything before it is stored.">
      <Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Voltaris confirmed the Q2 2027 slot still holds. Open question: will Helion keep the Ghent plant priorities? Action: Lukas to review the change-of-control clause by Friday." aria-label="Meeting notes" />
      <div className="mt-2 flex items-center gap-2">
        <Button variant="primary" size="sm" disabled={text.trim().length < 10} loading={submit.isPending} onClick={() => submit.mutate(undefined, { onSuccess: () => { setText(""); toast("Extracted. Review below before confirming."); }, onError: (e) => toast((e as Error).message, "error") })}>Extract for review</Button>
        {speech ? <Button size="sm" onClick={toggleMic}>{listening ? <><MicOff className="h-3.5 w-3.5 text-crit" />Stop dictation</> : <><Mic className="h-3.5 w-3.5" />Dictate</>}</Button> : <span className="text-[11px] text-faint">Voice dictation needs a browser with speech recognition (e.g. Chrome).</span>}
      </div>
    </Card>
  );
}

function Review({ note }: { note: Note }) {
  const [ex, setEx] = useState<Extracted>(note.extracted);
  const toast = useToast();
  const save = useAction(() => api(`notes/${note.id}`, { method: "PUT", body: { extracted: ex } }), []);
  const confirm = useAction(async () => { await api(`notes/${note.id}`, { method: "PUT", body: { extracted: ex } }); return api(`notes/${note.id}/confirm`, { body: {} }); }, "all");
  const upd = (k: keyof Extracted, items: string[]) => setEx({ ...ex, [k]: items });
  return (
    <Card title="Review extracted knowledge" subtitle={`Pending your confirmation · ${ex.extracted_by ?? "rules-v1"} · company: ${ex.company ?? "not detected"}`} className="border-warn/40">
      <p className="mb-3 rounded-md bg-panel-2 p-2.5 text-[12px] text-muted">{note.raw_text}</p>
      <div className="grid gap-3 md:grid-cols-2">
        {SECTIONS.map(([k, label]) => {
          const items = (ex[k] as string[] | undefined) ?? [];
          return (
            <div key={k}>
              <div className="mb-1 flex items-center justify-between"><span className="text-[11.5px] font-semibold text-muted">{label}</span><button onClick={() => upd(k, [...items, ""])} className="text-faint hover:text-fg" aria-label={`Add ${label}`}><Plus className="h-3.5 w-3.5" /></button></div>
              {items.length === 0 && <p className="text-[11.5px] text-faint">None</p>}
              <ul className="space-y-1">{items.map((it, i) => (
                <li key={i} className="flex gap-1"><Input value={it} onChange={(e) => upd(k, items.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`${label} ${i + 1}`} /><button onClick={() => upd(k, items.filter((_, j) => j !== i))} className="text-faint hover:text-crit" aria-label="Remove"><Trash2 className="h-3.5 w-3.5" /></button></li>
              ))}</ul>
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button variant="primary" size="sm" loading={confirm.isPending} onClick={() => confirm.mutate(undefined, { onSuccess: () => toast("Confirmed. Knowledge entries and follow-ups created."), onError: (e) => toast((e as Error).message, "error") })}><CheckCircle2 className="h-3.5 w-3.5" />Confirm & store</Button>
        <Button size="sm" variant="ghost" loading={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => toast("Draft saved") })}>Save draft</Button>
        <span className="ml-auto text-[11px] text-faint">Stored with the meeting&apos;s access level.</span>
      </div>
    </Card>
  );
}

export default function MeetingsPage() {
  return <Suspense><Meetings /></Suspense>;
}
