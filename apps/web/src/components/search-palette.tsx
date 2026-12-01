"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Building2, FolderKanban, Radar, Search, Sparkles } from "lucide-react";
import { useApi } from "@/lib/api";
import type { Company, EventSummary } from "@/lib/types";
import { PriorityBadge, StatusBadge, useDebounced } from "./ui";

type Results = { events: EventSummary[]; companies: Company[]; projects: { id: number; code: string; name: string; status: string }[] };

export function SearchPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 200);
  const res = useApi<Results>(open && dq.trim().length >= 2 ? `search?q=${encodeURIComponent(dq)}` : null);
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (open) setTimeout(() => input.current?.focus(), 10);
    else setQ("");
  }, [open]);
  if (!open) return null;
  const go = (href: string) => { router.push(href); onClose(); };
  const d = res.data;
  const none = d && !d.events.length && !d.companies.length && !d.projects.length;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 pt-[12vh]" onClick={onClose}>
      <div role="dialog" aria-label="Search" className="w-full max-w-2xl rounded-lg border border-line-strong bg-panel shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search className="h-4 w-4 text-faint" />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onClose()}
            placeholder="Search events, companies, projects…" className="h-11 flex-1 bg-transparent text-[14px] outline-none placeholder:text-faint" />
        </div>
        <div className="max-h-[60vh] overflow-y-auto p-2">
          {q.trim().length < 2 && <p className="p-4 text-center text-[12px] text-faint">Type at least two characters. Full-text search covers event titles, summaries, companies and projects.</p>}
          {res.isLoading && <p className="p-4 text-center text-[12px] text-faint">Searching…</p>}
          {none && <p className="p-4 text-center text-[12px] text-faint">No matches for “{dq}”.</p>}
          {d?.events.length ? <Group label="Events" /> : null}
          {d?.events.map((e) => (
            <Row key={`e${e.id}`} onClick={() => go(`/events/${e.id}`)} icon={<Radar className="h-4 w-4 text-cyan" />}>
              <span className="flex-1 truncate">{e.title}</span><PriorityBadge p={e.priority} /><StatusBadge s={e.status} />
            </Row>
          ))}
          {d?.companies.length ? <Group label="Companies" /> : null}
          {d?.companies.map((c) => (
            <Row key={`c${c.id}`} onClick={() => go(`/companies/${c.id}`)} icon={<Building2 className="h-4 w-4 text-blue" />}>
              <span className="flex-1 truncate">{c.name}</span><span className="text-[11px] text-faint">{c.company_type} · {c.hq_country}</span>
            </Row>
          ))}
          {d?.projects.length ? <Group label="Projects" /> : null}
          {d?.projects.map((p) => (
            <Row key={`p${p.id}`} onClick={() => go(`/projects?focus=${p.id}`)} icon={<FolderKanban className="h-4 w-4 text-muted" />}>
              <span className="flex-1 truncate">{p.code} · {p.name}</span><span className="text-[11px] text-faint">{p.status}</span>
            </Row>
          ))}
          {q.trim().length >= 2 && (
            <Row onClick={() => go(`/research?q=${encodeURIComponent(q)}`)} icon={<Sparkles className="h-4 w-4 text-accent" />}>
              <span className="flex-1">Ask the research assistant: “{q}”</span>
            </Row>
          )}
        </div>
      </div>
    </div>
  );
}

const Group = ({ label }: { label: string }) => <div className="px-2 pb-1 pt-2 text-[10.5px] font-semibold uppercase tracking-wide text-faint">{label}</div>;
function Row({ children, onClick, icon }: { children: React.ReactNode; onClick: () => void; icon: React.ReactNode }) {
  return <button onClick={onClick} className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-[12.5px] hover:bg-panel-2">{icon}{children}</button>;
}
