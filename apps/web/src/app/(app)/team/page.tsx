"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { ROLE_LABELS } from "@/lib/format";
import { Badge, Card, Input, Page, Q, useDebounced } from "@/components/ui";

type Emp = { id: number; name: string; title: string; department: string; expertise: string[]; email: string };

export default function TeamPage() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q).toLowerCase();
  const res = useApi<Emp[]>("employees");
  return (
    <Page title="Team & Resources" subtitle="Who works on what. Expertise is declared by employees and enriched from meetings and confirmed notes (see Organizational Knowledge → Find an expert).">
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by name, department or expertise…" className="mb-3 max-w-sm" aria-label="Filter people" />
      <Q q={res}>
        {(rows) => (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {rows.filter((e) => !dq || [e.name, e.title, e.department, ...e.expertise].join(" ").toLowerCase().includes(dq)).map((e) => (
              <Card key={e.id}>
                <div className="flex items-start gap-3">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-panel-2 text-[12px] font-semibold text-muted">{e.name.split(" ").map((x) => x[0]).join("").slice(0, 2)}</span>
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium">{e.name}</div>
                    <div className="text-[11.5px] text-muted">{e.title}</div>
                    <div className="text-[11px] text-faint">{ROLE_LABELS[e.department] ?? e.department} · {e.email}</div>
                    <div className="mt-1.5 flex flex-wrap gap-1">{e.expertise.map((x) => <Badge key={x}>{x}</Badge>)}</div>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )}
      </Q>
      <p className="mt-3 text-[11px] text-faint">Synthetic employees. Contact details are placeholders.</p>
    </Page>
  );
}
