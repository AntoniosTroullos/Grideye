"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Printer, Share2 } from "lucide-react";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate } from "@/lib/format";
import type { Citation } from "@/lib/types";
import { CitationList, CitedMarkdown } from "@/components/citations";
import { ShareDialog } from "@/components/share-dialog";
import { Badge, Button, Card, Empty, Loading, Page, Q, SensitivityBadge } from "@/components/ui";

type Row = { id: number; title: string; kind: string; author: string; created_at: string; sensitivity: string; shared: boolean };
type Report = Row & { content_md: string; citations: Citation[] };

function Reports() {
  const sp = useSearchParams();
  const list = useApi<Row[]>("reports");
  const [sel, setSel] = useState<number | null>(Number(sp.get("r")) || null);
  useEffect(() => { if (!sel && list.data?.length) setSel(list.data[0].id); }, [list.data, sel]);
  return (
    <Page title="Reports" subtitle="Company briefs and event reports generated from stored records, with citations. Create them from an event or company page.">
      <div className="grid gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
        <Card title="Reports" bodyClass="p-0">
          <Q q={list} empty="No reports yet. Use “Create report” on an event or “Generate brief” on a company.">
            {(rows) => <ul>{rows.map((r) => (
              <li key={r.id}><button onClick={() => setSel(r.id)} className={cn("w-full border-l-2 px-3.5 py-2 text-left hover:bg-panel-2", sel === r.id ? "border-accent bg-panel-2" : "border-transparent")}>
                <div className="text-[12.5px] font-medium">{r.title}</div><div className="text-[11px] text-faint">{r.kind.replace("_", " ")} · {r.author} · {fmtDate(r.created_at, true)}{r.shared && " · shared"}</div></button></li>))}</ul>}
          </Q>
        </Card>
        {sel ? <ReportView id={sel} /> : <Card><Empty>Select a report.</Empty></Card>}
      </div>
    </Page>
  );
}

function ReportView({ id }: { id: number }) {
  const q = useApi<Report>(`reports/${id}`);
  const [share, setShare] = useState(false);
  if (q.isLoading) return <Card><Loading rows={8} /></Card>;
  if (!q.data) return <Card><Empty>Report not available.</Empty></Card>;
  const r = q.data;
  return (
    <Card title={r.kind.replace("_", " ")} actions={<><SensitivityBadge s={r.sensitivity} /><Button size="sm" onClick={() => window.print()}><Printer className="h-3.5 w-3.5" />Print / PDF</Button><Button size="sm" onClick={() => setShare(true)}><Share2 className="h-3.5 w-3.5" />Share</Button></>}>
      <ShareDialog open={share} onClose={() => setShare(false)} path={`reports/${id}/share`} title="Share report" />
      <CitedMarkdown text={r.content_md} citations={r.citations ?? []} />
      {r.citations?.length > 0 && <div className="mt-4 border-t border-line pt-3"><div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-faint">Sources</div><CitationList citations={r.citations} /></div>}
      <p className="mt-3 text-[11px] text-faint">By {r.author} · {fmtDate(r.created_at, true)} · <Badge>{r.kind}</Badge></p>
    </Card>
  );
}

export default function ReportsPage() {
  return <Suspense><Reports /></Suspense>;
}
