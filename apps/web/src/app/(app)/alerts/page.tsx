"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronDown, ChevronRight, ShieldAlert, Zap } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { ago, fmtDate, ROLE_LABELS } from "@/lib/format";
import type { EventSummary, Notification } from "@/lib/types";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, Page, PriorityBadge, Q, StatusBadge, Tabs } from "@/components/ui";
import { useToast } from "@/components/toast";

type Factor = { value: unknown; reason: string };
type Alert = {
  id: number; priority: string; title: string; status: string; created_at: string; responsible_department: string; escalate_after_minutes: number; recipients: number; acknowledged: number; event: EventSummary;
  explanation: { what: string; when: { detected: string; published: string }; evidence: { status: string; confidence: number; independent_sources: number; unverified_warning: boolean; sources: { url: string; title: string; publisher: string; independent: boolean }[] }; exposure: string[]; why_it_matters: Record<string, Factor>; recommended_next: string; disclaimer: string };
};

export default function AlertsPage() {
  const { me } = useShell();
  const [tab, setTab] = useState<"alerts" | "inbox">(me.permissions.includes("alerts:read") ? "alerts" : "inbox");
  return (
    <Page title="Risks & Alerts" subtitle={<span className="flex items-center gap-1"><ShieldAlert className="h-3.5 w-3.5 text-warn" />Business-intelligence alerts. GRIDEYE is not a replacement for operational emergency or grid-control systems.</span>}>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "alerts", label: "Organization alerts" }, { value: "inbox", label: "My notifications" }]} />
      <div className="mt-4">{tab === "alerts" ? <Alerts /> : <Inbox />}</div>
    </Page>
  );
}

function Alerts() {
  const q = useApi<Alert[]>("alerts");
  return <Q q={q} empty="No alerts have been raised.">{(rows) => <div className="space-y-3">{rows.map((a) => <AlertCard key={a.id} a={a} />)}</div>}</Q>;
}

function AlertCard({ a }: { a: Alert }) {
  const [open, setOpen] = useState(a.status === "open" && a.priority === "P0");
  const { me } = useShell();
  const toast = useToast();
  const esc = useAction(() => api(`alerts/${a.id}/escalate`, { body: {} }), ["alerts"]);
  const ex = a.explanation;
  return (
    <Card bodyClass="p-0" className={a.priority === "P0" && a.status === "open" ? "border-crit/50" : undefined}>
      <button onClick={() => setOpen(!open)} className="flex w-full items-start gap-2 px-3.5 py-3 text-left">
        {open ? <ChevronDown className="mt-0.5 h-4 w-4 text-faint" /> : <ChevronRight className="mt-0.5 h-4 w-4 text-faint" />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5"><PriorityBadge p={a.priority} /><Badge tone={a.status === "open" ? (a.priority === "P0" ? "crit" : "warn") : a.status === "escalated" ? "warn" : "ok"}>{a.status}</Badge><StatusBadge s={a.event?.status} /><span className="text-[11px] text-faint">{ago(a.created_at)} · owner: {ROLE_LABELS[a.responsible_department] ?? a.responsible_department}</span></div>
          <div className="mt-1 text-[13px] font-medium">{a.title}</div>
        </div>
        <div className="shrink-0 text-right text-[11.5px] text-faint"><span className="tabular-nums text-fg">{a.acknowledged}/{a.recipients}</span> acknowledged<br />escalates after {a.escalate_after_minutes} min</div>
      </button>
      {open && (
        <div className="grid gap-4 border-t border-line px-3.5 py-3 text-[12.5px] md:grid-cols-2">
          <div className="space-y-2">
            <p><span className="text-faint">What: </span>{ex.what}</p>
            <p><span className="text-faint">When: </span>published {fmtDate(ex.when.published, true)}, detected {fmtDate(ex.when.detected, true)}</p>
            <p><span className="text-faint">Evidence: </span>{ex.evidence.status}, confidence {ex.evidence.confidence.toFixed(2)}, {ex.evidence.independent_sources} independent source(s)</p>
            {ex.evidence.unverified_warning && <p className="rounded-md border border-warn/40 bg-warn/5 p-2 text-warn">Unverified: based on a single non-primary report. Verify before acting.</p>}
            <ul className="list-disc pl-4 text-[12px]">{ex.evidence.sources.map((s, i) => <li key={i}><a href={s.url} target="_blank" rel="noreferrer noopener" className="text-blue hover:underline">{s.title}</a> <span className="text-faint">· {s.publisher}{s.independent ? "" : " · syndicated"}</span></li>)}</ul>
            <p><span className="text-faint">Recommended next step: </span>{ex.recommended_next}</p>
          </div>
          <div className="space-y-2">
            <div><span className="text-faint">Exposure</span><ul className="list-disc pl-4">{ex.exposure.length ? ex.exposure.map((x, i) => <li key={i}>{x}</li>) : <li className="text-faint">none recorded</li>}</ul></div>
            <div><span className="text-faint">Why it matters (relevance factors)</span>
              <ul className="mt-0.5 space-y-0.5 text-[11.5px]">{Object.entries(ex.why_it_matters).map(([k, f]) => <li key={k}><span className="inline-block w-20 text-muted">{k.replace("_", " ")}</span> <span className="tabular-nums">+{String(f.value)}</span> <span className="text-faint">· {f.reason}</span></li>)}</ul></div>
            <div className="flex gap-2 pt-1">
              <Link href={`/scenario-builder?event=${a.event.id}&run=1`}><Button size="sm" variant="primary" title="Run the most likely scenario for this alert: MW, euros and what to do"><Zap className="h-3.5 w-3.5" />Impact now</Button></Link>
              <Link href={`/events/${a.event.id}`}><Button size="sm">Open event</Button></Link>
              {me.permissions.includes("alerts:escalate") && a.status !== "escalated" && <Button size="sm" variant="danger" loading={esc.isPending} onClick={() => esc.mutate(undefined, { onSuccess: () => toast("Alert escalated"), onError: (e) => toast((e as Error).message, "error") })}>Escalate</Button>}
            </div>
            <p className="text-[11px] text-faint">{ex.disclaimer}</p>
          </div>
        </div>
      )}
    </Card>
  );
}

function Inbox() {
  const q = useApi<{ unread: number; items: Notification[] }>("notifications?limit=100");
  const ack = useAction((id: number) => api(`notifications/${id}/ack`, { body: {} }));
  const readAll = useAction(() => api("notifications/read-all", { body: {} }));
  return (
    <Card title="My notifications" subtitle="External channels run in sandbox mode: they are recorded as simulated and never sent to a third party." actions={<Button size="sm" variant="ghost" onClick={() => readAll.mutate(undefined)}>Mark all read</Button>} bodyClass="p-0">
      <Q q={q} isEmpty={(d) => !d.items.length} empty="No notifications.">
        {(d) => (
          <table className="w-full text-[12.5px]">
            <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Notification</th><th className="font-medium">Why you</th><th className="font-medium">Delivery</th><th className="px-3.5 text-right font-medium">Status</th></tr></thead>
            <tbody>
              {d.items.map((n) => (
                <tr key={n.id} className="border-b border-line align-top last:border-0">
                  <td className="px-3.5 py-2"><div className="flex items-center gap-1.5"><PriorityBadge p={n.priority} /><Badge>{n.kind.replace("_", " ")}</Badge>{!n.read_at && <span className="h-1.5 w-1.5 rounded-full bg-accent" />}</div>
                    {n.link ? <Link href={n.link} className="mt-0.5 block font-medium hover:text-blue">{n.title}</Link> : <div className="mt-0.5 font-medium">{n.title}</div>}
                    {n.body && <p className="text-[11.5px] text-muted">{n.body}</p>}<p className="text-[11px] text-faint">{fmtDate(n.created_at, true)}</p></td>
                  <td className="py-2 pr-2 text-[11.5px] text-muted">{n.routing_reason}</td>
                  <td className="py-2"><div className="flex flex-wrap gap-1">{n.deliveries.map((x) => <Badge key={x.channel} tone={x.status === "delivered" ? "ok" : x.status === "failed" ? "crit" : "neutral"} title={x.detail}>{x.channel}: {x.status}</Badge>)}</div></td>
                  <td className="px-3.5 py-2 text-right">{n.alert_id ? (n.acknowledged_at ? <span className="text-[11.5px] text-ok">acknowledged {ago(n.acknowledged_at)}</span> : <Button size="sm" onClick={() => ack.mutate(n.id)}>Acknowledge</Button>) : <span className="text-[11px] text-faint">{n.read_at ? "read" : "unread"}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Q>
    </Card>
  );
}
