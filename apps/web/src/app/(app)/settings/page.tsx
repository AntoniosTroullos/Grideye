"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Play, Plus, RotateCcw } from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, fmtDate } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { Badge, Button, Card, Field, Input, Modal, OriginBadge, Page, Q, Select, Tabs } from "@/components/ui";
import { useToast } from "@/components/toast";
import { NoiseFilterCard } from "@/components/noise-card";

type Tab = "notifications" | "sources" | "demo" | "audit" | "access";

export default function SettingsPage() {
  const { me } = useShell();
  const admin = me.permissions.includes("sources:manage") || me.permissions.includes("ingestion:run");
  const [tab, setTab] = useState<Tab>("notifications");
  const tabs: { value: Tab; label: string }[] = [{ value: "notifications", label: "Notifications" }, { value: "sources", label: "Sources & ingestion" }];
  if (me.permissions.includes("ingestion:run")) tabs.push({ value: "demo", label: "Demo replay" });
  if (me.permissions.includes("audit:read")) tabs.push({ value: "audit", label: "Audit log" });
  tabs.push({ value: "access", label: "My access" });
  return (
    <Page title="Settings" subtitle={admin ? "Personal preferences and administration." : "Personal preferences."}>
      <Tabs value={tab} onChange={setTab} tabs={tabs} />
      <div className="mt-4">
        {tab === "notifications" && <Prefs />}
        {tab === "sources" && <Sources />}
        {tab === "demo" && <Demo />}
        {tab === "audit" && <Audit />}
        {tab === "access" && <Access />}
      </div>
    </Page>
  );
}

const CHANNELS = [["in_app", "In-app"], ["web_push", "Web push"], ["email", "Email"], ["sms", "SMS"]] as const;

function Prefs() {
  const q = useApi<{ channels: Record<string, string[]>; min_priority: string; delivery_mode: string }>("preferences");
  const [ch, setCh] = useState<Record<string, string[]>>({});
  const [minP, setMinP] = useState("P2");
  const toast = useToast();
  useEffect(() => { if (q.data) { setCh(q.data.channels); setMinP(q.data.min_priority); } }, [q.data]);
  const save = useAction(() => api("preferences", { method: "PUT", body: { channels: ch, min_priority: minP } }), ["preferences"]);
  return (
    <Card title="Alert delivery" subtitle={`Delivery mode: ${q.data?.delivery_mode ?? "sandbox"}. External channels are simulated and logged; no message leaves the system without configured, authorized providers.`}>
      <table className="text-[12.5px]">
        <thead className="text-[11px] text-faint"><tr><th className="pb-2 pr-6 text-left font-medium">Priority</th>{CHANNELS.map(([k, l]) => <th key={k} className="px-4 pb-2 font-medium">{l}</th>)}</tr></thead>
        <tbody>
          {["P0", "P1", "P2", "P3"].map((p) => (
            <tr key={p} className="border-t border-line">
              <td className="py-2 pr-6">{p} <span className="text-[11px] text-faint">{{ P0: "critical", P1: "high", P2: "medium", P3: "low" }[p]}</span></td>
              {CHANNELS.map(([k]) => (
                <td key={k} className="px-4 text-center"><input type="checkbox" aria-label={`${p} via ${k}`} checked={(ch[p] ?? []).includes(k)} onChange={(e) => setCh({ ...ch, [p]: e.target.checked ? [...(ch[p] ?? []), k] : (ch[p] ?? []).filter((x) => x !== k) })} /></td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex items-end gap-3">
        <Field label="Include in my daily brief from"><Select value={minP} onChange={setMinP} options={["P0", "P1", "P2", "P3"].map((p) => ({ value: p, label: `${p} and above` }))} /></Field>
        <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => toast("Preferences saved") })}>Save</Button>
      </div>
    </Card>
  );
}

type Source = { id: number; key: string; name: string; publisher: string; category: string; adapter: string; url: string; trust_tier: number; is_active: boolean; last_fetched_at: string | null; last_success_at: string | null; last_error: string | null; consecutive_failures: number; item_count: number; terms_note: string; data_origin: string; reliability?: { score: number | null; grade: string | null; parts: Record<string, { value: number; max: number; reason: string }> | null; definition: string } };
type Run = { id: number; source: string; started_at: string; finished_at: string | null; status: string; fetched: number; new_documents: number; duplicates: number; syndicated: number; events_created: number; events_updated: number; alerts_created: number; error: string | null };

function Sources() {
  const { me } = useShell();
  const canManage = me.permissions.includes("sources:manage");
  const canRun = me.permissions.includes("ingestion:run");
  const src = useApi<Source[]>("sources");
  const runs = useApi<Run[]>("ingestion/runs");
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);
  const [add, setAdd] = useState(false);
  const toggle = useAction((id: number) => api(`sources/${id}/toggle`, { body: {} }), ["sources"]);
  return (
    <div className="space-y-4">
      <NoiseFilterCard />
      <Card title="Sources" subtitle="Tier 1 official/primary · Tier 2 established media · Tier 3 aggregators. Live feeds require network access from the API host." actions={canManage && <Button size="sm" onClick={() => setAdd(true)}><Plus className="h-3.5 w-3.5" />Add RSS source</Button>} bodyClass="p-0">
        <AddSource open={add} onClose={() => setAdd(false)} />
        <Q q={src}>
          {(rows) => (
            <table className="w-full text-[12.5px]">
              <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Source</th><th className="font-medium">Adapter</th><th className="font-medium">Tier</th><th className="font-medium" title="Source reliability (signal-quality-v1): tier, fetch success, items kept after filtering, corroboration. 0-100.">Reliability</th><th className="font-medium">Last success</th><th className="font-medium">Items</th><th className="font-medium">Status</th><th className="px-3.5" /></tr></thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id} className={cn("border-b border-line last:border-0", !s.is_active && "opacity-60")}>
                    <td className="px-3.5 py-2"><div className="font-medium">{s.name}</div><div className="max-w-md truncate text-[11px] text-faint" title={s.terms_note}>{s.url}</div></td>
                    <td>{s.adapter} <OriginBadge o={s.data_origin} /></td>
                    <td>{s.trust_tier}</td>
                    <td>{s.reliability?.grade ? <Badge tone={s.reliability.grade === "A" ? "ok" : s.reliability.grade === "D" ? "warn" : undefined} title={[s.reliability.definition, ...Object.values(s.reliability.parts ?? {}).map((x) => `${x.value}/${x.max}: ${x.reason}`)].join("\n")}>{s.reliability.grade} · {s.reliability.score}/100</Badge> : "–"}</td>
                    <td className="text-muted">{ago(s.last_success_at)}</td>
                    <td className="tabular-nums">{s.item_count}</td>
                    <td>{s.last_error ? <Badge tone="crit" title={s.last_error}>{s.consecutive_failures} failure(s)</Badge> : s.is_active ? <Badge tone="ok">active</Badge> : <Badge>paused</Badge>}</td>
                    <td className="space-x-1 px-3.5 text-right">
                      {canRun && <Button size="sm" loading={busy === s.id} onClick={async () => { setBusy(s.id); try { const r = await api<Run>(`sources/${s.id}/run`, { body: {} }); toast(`${s.name}: ${r.status}, ${r.new_documents} new, ${r.duplicates} duplicate(s)`, r.status === "error" ? "error" : "ok"); runs.refetch(); src.refetch(); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(null); } }}><Play className="h-3 w-3" />Run</Button>}
                      {canManage && <Button size="sm" variant="ghost" onClick={() => toggle.mutate(s.id)}>{s.is_active ? "Pause" : "Activate"}</Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Q>
      </Card>
      <Card title="Ingestion runs" subtitle="Most recent 50" bodyClass="p-0">
        <Q q={runs} empty="No runs yet.">
          {(rows) => (
            <table className="w-full text-[12px]">
              <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Started</th><th className="font-medium">Source</th><th className="font-medium">Status</th><th className="text-right font-medium">Fetched</th><th className="text-right font-medium">New</th><th className="text-right font-medium">Duplicates</th><th className="text-right font-medium">Syndicated</th><th className="text-right font-medium">Events +/~</th><th className="px-3.5 text-right font-medium">Alerts</th></tr></thead>
              <tbody className="tabular-nums">
                {rows.map((r) => (
                  <tr key={r.id} className="border-b border-line last:border-0"><td className="px-3.5 py-1.5 text-muted">{fmtDate(r.started_at, true)}</td><td>{r.source}</td>
                    <td><Badge tone={r.status === "success" ? "ok" : r.status === "partial" ? "warn" : "crit"} title={r.error ?? undefined}>{r.status}</Badge></td>
                    <td className="text-right">{r.fetched}</td><td className="text-right">{r.new_documents}</td><td className="text-right">{r.duplicates}</td><td className="text-right">{r.syndicated}</td><td className="text-right">{r.events_created}/{r.events_updated}</td><td className="px-3.5 text-right">{r.alerts_created}</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Q>
      </Card>
    </div>
  );
}

function AddSource({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ name: "", publisher: "", url: "", category: "news", trust_tier: "2" });
  const toast = useToast();
  const add = useAction(() => api("sources", { body: { ...f, trust_tier: Number(f.trust_tier) } }), ["sources"]);
  return (
    <Modal open={open} onClose={onClose} title="Add RSS/Atom source">
      <div className="space-y-3">
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Publisher"><Input value={f.publisher} onChange={(e) => setF({ ...f, publisher: e.target.value })} /></Field>
        <Field label="Feed URL" hint="Confirm the publisher's terms permit automated retrieval."><Input type="url" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Category"><Select className="w-full" value={f.category} onChange={(v) => setF({ ...f, category: v })} options={["news", "trade_media", "official_company", "regulator", "eu_institution", "tso"].map((c) => ({ value: c, label: c.replace("_", " ") }))} /></Field>
          <Field label="Trust tier"><Select className="w-full" value={f.trust_tier} onChange={(v) => setF({ ...f, trust_tier: v })} options={[{ value: "1", label: "1 · official / primary" }, { value: "2", label: "2 · established media" }, { value: "3", label: "3 · aggregator" }]} /></Field>
        </div>
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending} disabled={!f.name || !f.url} onClick={() => add.mutate(undefined, { onSuccess: () => { toast("Source added"); onClose(); }, onError: (e) => toast((e as Error).message, "error") })}>Add</Button></div>
      </div>
    </Modal>
  );
}

function Demo() {
  const { me } = useShell();
  const router = useRouter();
  const st = useApi<{ stage: number; max_stage: number; synthetic_documents: number; key_event_id: number | null; stages: Record<string, string> }>("demo/state");
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const run = async (k: string, path: string, msg: (r: { runs?: Run[] }) => string) => {
    setBusy(k);
    try { const r = await api<{ runs?: Run[] }>(path, { body: {} }); toast(msg(r)); st.refetch(); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(null); }
  };
  return (
    <Card title="Controlled demo replay" subtitle="Replays a fixed synthetic news fixture in stages so the scenario is reproducible. All replayed items are labelled synthetic.">
      <Q q={st}>
        {(d) => (
          <div>
            <ol className="space-y-2">
              {Object.entries(d.stages).map(([n, label]) => {
                const k = Number(n);
                const done = d.stage >= k;
                return (
                  <li key={n} className={cn("flex items-center gap-3 rounded-md border p-2.5", done ? "border-ok/40" : "border-line")}>
                    <span className={cn("flex h-6 w-6 items-center justify-center rounded-full text-[12px] font-semibold", done ? "bg-ok/15 text-ok" : "bg-panel-2 text-muted")}>{n}</span>
                    <span className="flex-1 text-[12.5px]">{label}</span>
                    {done ? <Badge tone="ok">replayed</Badge> : <Button size="sm" variant={k === d.stage + 1 ? "primary" : "default"} loading={busy === n} onClick={() => run(n, `demo/replay/${k}`, (r) => `Stage ${k} replayed: ${(r.runs ?? []).reduce((a, x) => a + x.new_documents, 0)} new document(s), ${(r.runs ?? []).reduce((a, x) => a + x.alerts_created, 0)} alert(s)`)}>Replay stage {n}</Button>}
                  </li>
                );
              })}
            </ol>
            <p className="mt-3 text-[11.5px] text-faint">{d.synthetic_documents} synthetic documents stored.{d.key_event_id && <> Key event: <a className="text-blue hover:underline" href={`/events/${d.key_event_id}`}>#{d.key_event_id}</a>.</>}</p>
            {me.permissions.includes("demo:reset") && (
              <div className="mt-4 border-t border-line pt-3">
                <Button variant="danger" size="sm" onClick={() => setConfirmReset(true)}><RotateCcw className="h-3.5 w-3.5" />Reset demo tenant</Button>
                <Modal open={confirmReset} onClose={() => setConfirmReset(false)} title="Reset the demo tenant?">
                  <p className="text-[12.5px] text-muted">This deletes all data in this deployment&apos;s database (events, notes, knowledge requests, conversations, audit log) and re-seeds stage 1. Everyone signed in will be signed out.</p>
                  <div className="mt-4 flex justify-end gap-2"><Button variant="ghost" onClick={() => setConfirmReset(false)}>Cancel</Button>
                    <Button variant="danger" loading={busy === "reset"} onClick={async () => { await run("reset", "demo/reset", () => "Demo tenant reset"); router.replace("/login"); }}>Reset everything</Button></div>
                </Modal>
              </div>
            )}
          </div>
        )}
      </Q>
    </Card>
  );
}

function Audit() {
  const q = useApi<{ id: number; actor: string | null; action: string; target_type: string | null; target_id: number | null; detail: Record<string, unknown>; created_at: string }[]>("audit");
  return (
    <Card title="Audit log" subtitle="Most recent 200 actions in this organization" bodyClass="p-0">
      <Q q={q}>
        {(rows) => (
          <table className="w-full text-[12px]">
            <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="px-3.5 py-2 font-medium">Time</th><th className="font-medium">Actor</th><th className="font-medium">Action</th><th className="font-medium">Target</th><th className="px-3.5 font-medium">Detail</th></tr></thead>
            <tbody>{rows.map((a) => <tr key={a.id} className="border-b border-line last:border-0"><td className="px-3.5 py-1.5 text-muted">{fmtDate(a.created_at, true)}</td><td>{a.actor ?? "system"}</td><td className="font-mono text-[11.5px]">{a.action}</td><td className="text-muted">{a.target_type ? `${a.target_type} #${a.target_id ?? ""}` : "—"}</td><td className="max-w-md truncate px-3.5 font-mono text-[11px] text-faint">{Object.keys(a.detail ?? {}).length ? JSON.stringify(a.detail) : ""}</td></tr>)}</tbody>
          </table>
        )}
      </Q>
    </Card>
  );
}

function Access() {
  const { me } = useShell();
  return (
    <Card title="My access" subtitle="Enforced on the server for every request">
      <dl className="grid grid-cols-2 gap-3 text-[12.5px] md:grid-cols-4">
        <div><dt className="text-[11px] text-faint">Department</dt><dd>{me.department}</dd></div>
        <div><dt className="text-[11px] text-faint">Active role</dt><dd>{me.active_role_label}</dd></div>
        <div><dt className="text-[11px] text-faint">Clearance</dt><dd>{me.clearance}</dd></div>
        <div><dt className="text-[11px] text-faint">Administrator</dt><dd>{me.is_admin ? "yes" : "no"}</dd></div>
      </dl>
      <h3 className="mb-1 mt-4 text-[11px] font-semibold uppercase tracking-wide text-faint">Permissions in this role</h3>
      <div className="flex flex-wrap gap-1">{me.permissions.map((p) => <Badge key={p}>{p}</Badge>)}</div>
    </Card>
  );
}
