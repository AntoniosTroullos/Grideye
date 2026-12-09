"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Send, Siren, X } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { Badge, Button } from "./ui";

type A = { id: string; title: string; horizon: string; place: string; data_origin: string; likelihood: { value: number }; severity: { value: number };
  routing: { channels: string[] }; actions: { team: string; do: string; by: string }[]; hazard: { label: string } | null };
type Board = { threshold: number; alerts: A[] };
type Rep = { teams: { grid_ops?: { headline: string; grid: { available: boolean; result?: { headline: string } } } } };

const CH: Record<string, string> = { whatsapp: "WhatsApp", call: "Phone call", email: "Email" };
const KEY = "grideye.dismissed-alerts";
const SEV = ["neutral", "cyan", "warn", "crit"] as const;

/** Pop-up for a new high-likelihood or within-24 h event: runs its scenario and proposes the first actions and the channel. Dismissed ids are remembered. */
export function AlertPopup() {
  const path = usePathname();
  const [dismissed, setDismissed] = useState<string[] | null>(null);
  useEffect(() => { try { setDismissed(JSON.parse(localStorage.getItem(KEY) || "[]")); } catch { setDismissed([]); } }, []);
  const board = useApi<Board>("risk/event-alerts?days=7&demo=true", { refetchInterval: 5 * 60_000, enabled: dismissed !== null });
  const top = board.data?.alerts.find((a) => (a.likelihood.value >= board.data!.threshold || (a.horizon === "within 24 h" && a.severity.value >= 2)) && !dismissed?.includes(a.id));
  const rep = useApi<Rep>(top ? `risk/event-alerts/${encodeURIComponent(top.id)}/report?team=grid_ops&demo=true` : null, { staleTime: 10 * 60_000 });
  const send = useAction(() => api(`risk/event-alerts/${encodeURIComponent(top!.id)}/dispatch?demo=true`, { method: "POST" }), ["risk/event-alerts/outbox"]);
  if (!top || path.startsWith("/login") || path.startsWith("/event-alerts")) return null;
  const close = () => { const next = [...(dismissed ?? []), top.id].slice(-200); localStorage.setItem(KEY, JSON.stringify(next)); setDismissed(next); };
  const grid = rep.data?.teams.grid_ops?.grid;
  return (
    <div role="alertdialog" aria-label="New event alert" className="fixed right-4 top-16 z-50 w-[380px] max-w-[calc(100vw-2rem)] rounded-xl border border-warn/60 bg-panel p-4 shadow-2xl print:hidden">
      <div className="flex items-start gap-2">
        <Siren className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-semibold leading-snug">{top.title}</div>
          <div className="mt-0.5 text-[11.5px] text-muted">{top.place} · {top.horizon}</div>
        </div>
        <button onClick={close} aria-label="Dismiss" className="text-faint hover:text-fg"><X className="h-4 w-4" /></button>
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {top.data_origin === "synthetic" && <Badge tone="warn">SYNTHETIC</Badge>}
        {top.hazard && <Badge tone="cyan">{top.hazard.label}</Badge>}
        <Badge tone={top.likelihood.value >= 70 ? "warn" : "neutral"}>Likelihood {top.likelihood.value}</Badge>
        <Badge tone={SEV[top.severity.value] ?? "neutral"}>Severity {top.severity.value}</Badge>
      </div>
      <p className="mt-2 text-[12px] text-muted">{rep.isLoading ? "Running the grid scenario…" : grid?.available ? grid.result?.headline : rep.data?.teams.grid_ops?.headline}</p>
      <div className="mt-2 text-[11px] font-medium text-muted">Proposed now</div>
      <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-[12px]">{top.actions.slice(0, 3).map((a) => <li key={a.do}>{a.do} <span className="text-faint">({a.by})</span></li>)}</ul>
      <div className="mt-2 text-[11.5px] text-muted">Channel: <b className="text-fg">{top.routing.channels.map((c) => CH[c] ?? c).join(" + ")}</b> (simulated)</div>
      {send.isSuccess && <div className="mt-1 text-[11.5px] text-ok">Logged in the sandbox outbox. Nothing was sent.</div>}
      <div className="mt-3 flex gap-2">
        <Link href={`/event-alerts?pick=${encodeURIComponent(top.id)}`} onClick={close}><Button size="sm">Open report</Button></Link>
        <Button size="sm" variant="ghost" onClick={() => send.mutate(undefined)} loading={send.isPending}><Send size={13} /> Notify (sandbox)</Button>
      </div>
    </div>
  );
}
