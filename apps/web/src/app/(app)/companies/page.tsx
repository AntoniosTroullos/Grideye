"use client";

import Link from "next/link";
import { useState } from "react";
import { Eye } from "lucide-react";
import { useApi } from "@/lib/api";
import type { Company } from "@/lib/types";
import { Badge, Card, Input, OriginBadge, Page, Q, Select, useDebounced } from "@/components/ui";

const TYPES = ["", "tso", "supplier", "developer", "investor", "startup", "utility", "regulator", "eu_body", "service_provider"];
const RELS = ["", "self", "supplier", "partner", "customer", "competitor", "watch", "none"];

export default function CompaniesPage() {
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [rel, setRel] = useState("");
  const dq = useDebounced(q);
  const params = new URLSearchParams();
  if (dq) params.set("q", dq);
  if (type) params.set("company_type", type);
  if (rel) params.set("relationship", rel);
  const res = useApi<Company[]>(`companies?${params}`);
  return (
    <Page title="Companies & Partners" subtitle="Suppliers, partners, competitors, investors and start-ups, with their relationship to the organization.">
      <Card bodyClass="p-0">
        <div className="flex flex-wrap gap-2 border-b border-line px-3.5 py-2.5">
          <Input placeholder="Search by name or alias…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-[260px]" aria-label="Search companies" />
          <Select label="Type" value={type} onChange={setType} options={TYPES.map((t) => ({ value: t, label: t ? t.replace("_", " ") : "All types" }))} />
          <Select label="Relationship" value={rel} onChange={setRel} options={RELS.map((t) => ({ value: t, label: t ? `Relationship: ${t}` : "Any relationship" }))} />
        </div>
        <div className="p-3.5">
          <Q q={res} empty="No companies match.">
            {(rows) => (
              <table className="w-full text-[12.5px]">
                <thead className="text-left text-[11px] text-faint"><tr className="border-b border-line"><th className="pb-2 font-medium">Company</th><th className="font-medium">Type</th><th className="font-medium">Relationship</th><th className="font-medium">HQ</th><th className="font-medium">Technologies</th><th className="text-right font-medium" title="Events in the last 30 days">Events 30d</th><th className="text-right font-medium">TRL</th></tr></thead>
                <tbody>
                  {rows.map((c) => (
                    <tr key={c.id} className="border-b border-line last:border-0 hover:bg-panel-2/50">
                      <td className="py-2"><Link href={`/companies/${c.id}`} className="font-medium hover:text-blue">{c.name}</Link> {c.followed && <Eye className="inline h-3 w-3 text-accent" aria-label="followed" />} <OriginBadge o={c.data_origin} />
                        <div className="max-w-md truncate text-[11.5px] text-faint">{c.description}</div></td>
                      <td>{c.company_type.replace("_", " ")}</td>
                      <td><Badge tone={c.org_relationship === "supplier" ? "blue" : c.org_relationship === "partner" ? "cyan" : c.org_relationship === "competitor" ? "warn" : "neutral"}>{c.org_relationship}</Badge></td>
                      <td className="text-muted">{[c.hq_city, c.hq_country].filter(Boolean).join(", ")}</td>
                      <td className="max-w-[200px] truncate text-muted">{c.technologies.join(", ") || "—"}</td>
                      <td className="text-right tabular-nums">{c.events_30d ?? 0}</td>
                      <td className="text-right tabular-nums">{c.technology_readiness ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Q>
        </div>
      </Card>
    </Page>
  );
}
