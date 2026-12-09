"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { MessageSquare, Plus } from "lucide-react";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago } from "@/lib/format";
import { ResearchChat } from "@/components/research-chat";
import { Button } from "@/components/ui";

type Conv = { id: number; title: string; updated_at: string; context_type: string | null; context_id: number | null; messages?: number };

function Research() {
  const sp = useSearchParams();
  const initial = sp.get("q") ?? undefined;
  const list = useApi<Conv[]>("research/conversations");
  const [active, setActive] = useState<number | null>(null);
  const [key, setKey] = useState(0);
  return (
    <div className="flex h-[calc(100vh-76px)]">
      <div className="hidden w-[260px] shrink-0 flex-col border-r border-line bg-panel md:flex">
        <div className="flex items-center justify-between border-b border-line p-3">
          <h1 className="text-[14px] font-semibold">AI Research</h1>
          <Button size="sm" onClick={() => { setActive(null); setKey((k) => k + 1); }}><Plus className="h-3.5 w-3.5" />New</Button>
        </div>
        <div className="flex-1 overflow-y-auto p-1.5">
          {list.data?.length === 0 && <p className="p-3 text-[12px] text-faint">No conversations yet. They are saved here automatically.</p>}
          {list.data?.map((c) => (
            <button key={c.id} onClick={() => { setActive(c.id); setKey((k) => k + 1); }}
              className={cn("flex w-full items-start gap-2 rounded-md px-2 py-2 text-left text-[12.5px] hover:bg-panel-2", active === c.id && "bg-panel-2")}>
              <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-faint" />
              <span className="min-w-0 flex-1"><span className="line-clamp-2">{c.title}</span><span className="text-[11px] text-faint">{ago(c.updated_at)}{c.context_type ? ` · ${c.context_type}` : ""}</span></span>
            </button>
          ))}
        </div>
        <p className="border-t border-line p-3 text-[11px] leading-snug text-faint">Tools run with your permissions. Restricted records are never sent to the model or shown in answers.</p>
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Phones: title, past conversations as a picker, and New, above the chat. */}
        <div className="flex items-center gap-2 border-b border-line bg-panel px-3 py-2 md:hidden">
          <h1 className="shrink-0 text-[14px] font-semibold">AI Research</h1>
          <select aria-label="Past conversations" value={active ?? ""} onChange={(e) => { setActive(e.target.value ? Number(e.target.value) : null); setKey((k) => k + 1); }}
            className="h-9 min-w-0 flex-1 rounded-md border border-line-strong bg-bg px-2 text-fg">
            <option value="">{list.data?.length ? "Past conversations…" : "No past conversations"}</option>
            {list.data?.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
          <Button size="sm" onClick={() => { setActive(null); setKey((k) => k + 1); }}><Plus className="h-3.5 w-3.5" />New</Button>
        </div>
        <ResearchChat key={key} conversationId={active} initialQuestion={active ? undefined : initial} onConversation={(id) => setActive(id)} />
      </div>
    </div>
  );
}

export default function ResearchPage() {
  return <Suspense><Research /></Suspense>;
}
