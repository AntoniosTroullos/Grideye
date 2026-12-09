"use client";

import Link from "next/link";

/** Pages removed when the app was focused on the event-to-report workflow: citations to them show as plain text. */
const REMOVED = /^\/(companies|projects|knowledge|meetings|scenarios|strategy|research|simulation|regulatory|innovation|team|risk)(\/|\?|$)/;
const live = (link?: string | null) => (link && !REMOVED.test(link) ? link : undefined);
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ExternalLink } from "lucide-react";
import type { Citation } from "@/lib/types";
import { Badge, OriginBadge, SensitivityBadge, StatusBadge } from "./ui";

const KIND_LABEL: Record<string, string> = {
  source: "External source", event: "Event", internal_document: "Internal document", knowledge: "Internal knowledge", meeting_note: "Meeting note",
  meeting: "Meeting", company: "Company record", project: "Project", calculation: "Deterministic calculation",
};

/** Markdown with [S1]-style markers turned into citation chips. */
export function CitedMarkdown({ text, citations }: { text: string; citations: Citation[] }) {
  const byId = Object.fromEntries(citations.map((c) => [c.id, c]));
  const md = text.replace(/\[([SEDKNMCPX]\d+)\]/g, (_, id) => `[${id}](#cite-${id})`);
  return (
    <div className="prose-gx">
      <ReactMarkdown remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith("#cite-")) {
              const id = href.slice(6);
              const c = byId[id];
              const target = live(c?.link) || c?.url || undefined;
              const chip = (
                <span title={c ? `${KIND_LABEL[c.kind] ?? c.kind}: ${c.title}` : "Citation"}
                  className="mx-[1px] inline-flex h-[17px] items-center rounded border border-blue/40 bg-blue/10 px-1 align-[1px] font-mono text-[10px] text-blue">{id}</span>
              );
              if (!target) return chip;
              return target.startsWith("http") ? <a href={target} target="_blank" rel="noreferrer noopener">{chip}</a> : <Link href={target}>{chip}</Link>;
            }
            if (href?.startsWith("/")) return <Link href={href} className="text-blue hover:underline">{children}</Link>;
            return <a href={href} className="text-blue hover:underline" target="_blank" rel="noreferrer noopener">{children}</a>;
          },
        }}>
        {md}
      </ReactMarkdown>
    </div>
  );
}

export function CitationList({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return (
    <ol className="space-y-1.5">
      {citations.map((c) => (
        <li key={c.id} id={`cite-${c.id}`} className="flex items-start gap-2 text-[11.5px]">
          <span className="mt-[1px] inline-flex h-[17px] shrink-0 items-center rounded border border-blue/40 bg-blue/10 px-1 font-mono text-[10px] text-blue">{c.id}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1">
              {live(c.link) ? <Link href={live(c.link)!} className="font-medium hover:text-blue">{c.title}</Link> : <span className="font-medium">{c.title}</span>}
              {c.url && <a href={c.url} target="_blank" rel="noreferrer noopener" className="text-faint hover:text-blue" aria-label="Open original source"><ExternalLink className="h-3 w-3" /></a>}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-1 text-faint">
              <span>{KIND_LABEL[c.kind] ?? c.kind}</span>
              {c.publisher && <span>· {c.publisher}</span>}
              {c.date && <span>· {c.date.slice(0, 10)}</span>}
              <StatusBadge s={c.status} />
              <OriginBadge o={c.origin} />
              <SensitivityBadge s={c.sensitivity} />
              {c.kind === "calculation" && <Badge tone="cyan">deterministic</Badge>}
            </div>
          </div>
        </li>
      ))}
    </ol>
  );
}
