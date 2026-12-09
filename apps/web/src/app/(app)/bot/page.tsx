"use client";

import { useEffect, useRef, useState } from "react";
import { Bot, Send } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { cn } from "@/lib/cn";
import { Badge, Button, Card, Empty, Input, Page, Q, Select } from "@/components/ui";

type Delivery = { channel: string; status: string; mode: string; detail: string };
type Message = { id: number; kind: string; from: "bot" | "analyst"; title: string; body: string; at: string | null; reason: string; deliveries: Delivery[] };
type Status = {
  version: string; subscribed: boolean; lang: string; langs: string[]; subscribers: number; mode: string; sandbox: boolean; daily_hour_utc: number; rules: string[];
};

const LANG_LABEL: Record<string, string> = { nl: "Nederlands", fr: "Français", en: "English" };
const KIND_LABEL: Record<string, string> = { bot_brief: "Daily brief", bot_alert: "Alert", bot_reply: "Reply" };
const EXAMPLES: Record<string, string[]> = {
  nl: ["1", "details 2", "dossier 1", "ruis 3", "briefing", "hulp"],
  fr: ["1", "details 2", "dossier 1", "bruit 3", "briefing", "aide"],
  en: ["1", "details 2", "case 1", "noise 3", "brief", "help"],
};

function Bubble({ m }: { m: Message }) {
  const mine = m.from === "analyst";
  const teams = m.deliveries.find((d) => d.channel === "teams");
  return (
    <div className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[min(680px,92%)] rounded-lg border px-3 py-2 text-[13px]", mine ? "border-blue/40 bg-blue/10" : "border-line bg-panel-2")}>
        {!mine && (
          <div className="mb-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
            <Badge tone={m.kind === "bot_alert" ? "warn" : m.kind === "bot_brief" ? "cyan" : "neutral"}>{KIND_LABEL[m.kind] ?? "Bot"}</Badge>
            {teams && <Badge tone={teams.mode === "sandbox" ? "neutral" : "ok"} title={teams.detail}>Teams: {teams.mode === "sandbox" ? "SANDBOX" : teams.status}</Badge>}
          </div>
        )}
        <pre className="whitespace-pre-wrap break-words font-sans">{m.body}</pre>
        <div className="mt-1 text-right text-[10.5px] text-faint">{m.at ? ago(m.at) : ""}</div>
      </div>
    </div>
  );
}

export default function BotPage() {
  const status = useApi<Status>("bot/status");
  const convo = useApi<{ messages: Message[] }>("bot/conversation", { refetchInterval: 60_000 });
  const subscribe = useAction((b: { on: boolean; lang: string }) => api("bot/subscribe", { body: b }), ["bot"]);
  const briefNow = useAction(() => api("bot/brief-now", { method: "POST" }), ["bot"]);
  const reply = useAction((text: string) => api("bot/reply", { body: { text } }), ["bot"]);
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const count = convo.data?.messages.length ?? 0;
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [count]);
  const send = (t: string) => { if (t.trim()) reply.mutate(t.trim(), { onSuccess: () => setText("") }); };

  return (
    <Page title="Alert Bot" subtitle="The daily threat brief and alerts in your chat, in Dutch, French or English. Only analysts who subscribe themselves receive it. Reply to follow up.">
      <Q q={status}>{(s) => (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <Card title="Conversation" subtitle={s.subscribed ? `Subscribed in ${LANG_LABEL[s.lang] ?? s.lang}. Numbers refer to the items of the last brief or alert.` : "Subscribe to start the conversation."}
            actions={s.subscribed ? <Button size="sm" loading={briefNow.isPending} onClick={() => briefNow.mutate(undefined)}>Send today&apos;s brief now</Button> : undefined}>
            <Q q={convo} isEmpty={(d) => d.messages.length === 0} empty={<Empty icon={<Bot className="h-4 w-4" />}>No messages yet. {s.subscribed ? "Send today's brief now, or wait for the 06:00 UTC run." : "Subscribe on the right."}</Empty>}>
              {(d) => (
                <div className="max-h-[60vh] space-y-2 overflow-y-auto pr-1">
                  {d.messages.map((m) => <Bubble key={m.id} m={m} />)}
                  <div ref={end} />
                </div>
              )}
            </Q>
            {s.subscribed && (
              <div className="mt-3 space-y-2">
                <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
                  <Input placeholder={`Reply, e.g. "${EXAMPLES[s.lang]?.[1] ?? "details 2"}"`} value={text} onChange={(e) => setText(e.target.value)} />
                  <Button type="submit" variant="primary" loading={reply.isPending} disabled={!text.trim()}><Send size={14} />Send</Button>
                </form>
                <div className="flex flex-wrap gap-1.5">
                  {(EXAMPLES[s.lang] ?? EXAMPLES.en).map((x) => (
                    <button key={x} type="button" className="rounded border border-line px-2 py-0.5 text-xs text-muted hover:bg-panel-2" onClick={() => send(x)}>{x}</button>
                  ))}
                </div>
              </div>
            )}
          </Card>
          <div className="space-y-4">
            <Card title="Subscription" subtitle="You can only subscribe yourself.">
              <div className="space-y-3 text-sm">
                <Select label="Language" value={s.lang} onChange={(v) => subscribe.mutate({ on: s.subscribed, lang: v })}
                  options={s.langs.map((l) => ({ value: l, label: LANG_LABEL[l] ?? l }))} />
                <Button variant={s.subscribed ? "ghost" : "primary"} loading={subscribe.isPending} onClick={() => subscribe.mutate({ on: !s.subscribed, lang: s.lang })}>
                  {s.subscribed ? "Unsubscribe" : "Subscribe me"}
                </Button>
                <p className="text-xs text-muted">{s.subscribers} analyst(s) subscribed in this organisation.</p>
              </div>
            </Card>
            <Card title="Delivery" subtitle={s.version}>
              <div className="space-y-2 text-xs text-muted">
                <Badge tone={s.sandbox ? "neutral" : "ok"}>{s.sandbox ? "SANDBOX: Teams posts are simulated, nothing leaves GridEye" : `Mode: ${s.mode}`}</Badge>
                <ul className="list-disc space-y-1 pl-4">{s.rules.map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            </Card>
          </div>
        </div>
      )}</Q>
    </Page>
  );
}
