"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { useApi } from "@/lib/api";
import { eurM, num } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import type { Layers, Toggle } from "@/components/intel-map";
import { Badge, ErrorState, OriginBadge, PriorityBadge, Select, StatusBadge } from "@/components/ui";

const IntelMap = dynamic(() => import("@/components/intel-map").then((m) => m.IntelMap), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-[12px] text-faint">Loading map…</div> });

const LAYERS: { key: keyof Toggle; label: string; swatch: string; note: string }[] = [
  { key: "events", label: "Events", swatch: "bg-crit", note: "Colour = priority, size = severity. Large faint circles = country/region-level location only. Nearby events cluster when zoomed out; click a cluster to zoom in." },
  { key: "companies", label: "Companies", swatch: "bg-blue", note: "Headquarters. Colour = relationship to us." },
  { key: "relationships", label: "Company relationships", swatch: "bg-accent", note: "Dashed lines between related companies' HQs." },
  { key: "projects", label: "Our projects", swatch: "bg-warn", note: "Ring colour = risk level (synthetic)." },
  { key: "assets", label: "Grid assets", swatch: "bg-cyan", note: "Synthetic substations, storage and generation." },
  { key: "lines", label: "Transmission lines", swatch: "bg-cyan", note: "Synthetic 380 kV model lines, not real routes." },
  { key: "plants", label: "Power plants (real)", swatch: "bg-warn", note: "Plants ≥ 50 MW in BE, DE and neighbours. WRI Global Power Plant Database, CC BY 4.0, data to 2021. Colour = fuel, size = capacity." },
];

export default function MapPage() {
  const { filters } = useShell();
  const [show, setShow] = useState<Toggle>({ events: true, companies: true, relationships: false, assets: true, lines: true, projects: true, plants: false });
  const [priority, setPriority] = useState("");
  const [status, setStatus] = useState("");
  const [sel, setSel] = useState<{ kind: string; p: Record<string, unknown> } | null>(null);
  const params = new URLSearchParams({ layers: "events,companies,relationships,assets,lines,projects", days: String(filters.days) });
  if (priority) params.set("priority", priority);
  if (status) params.set("status", status);
  const layers = useApi<Layers>(`map/layers?${params}`);
  const plants = useApi<GeoJSON.FeatureCollection & { attribution: string }>(show.plants ? "reference/power-plants" : null, { staleTime: Infinity });
  const data: Layers | undefined = layers.data ? { ...layers.data, plants: plants.data ?? { type: "FeatureCollection", features: [] } } : undefined;
  const q = { ...layers, data };
  const nEvents = q.data?.events?.features.length ?? 0;

  return (
    <div className="flex h-[calc(100vh-76px)]">
      <div className="w-[300px] shrink-0 overflow-y-auto border-r border-line bg-panel p-3.5">
        <h1 className="text-[15px] font-semibold">Global Intelligence Map</h1>
        <p className="mt-0.5 text-[11.5px] text-muted">{nEvents} events in the last {filters.days} days. Locations are only as precise as the source; nothing is placed more exactly than reported.</p>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Select label="Priority" value={priority} onChange={setPriority} options={[{ value: "", label: "Any priority" }, ...["P0", "P1", "P2", "P3"].map((p) => ({ value: p, label: p }))]} />
          <Select label="Evidence" value={status} onChange={setStatus} options={[{ value: "", label: "Any evidence" }, ...["confirmed", "corroborated", "unverified", "disputed"].map((p) => ({ value: p, label: p }))]} />
        </div>
        <h2 className="mb-1.5 mt-4 text-[11px] font-semibold uppercase tracking-wide text-faint">Layers</h2>
        <ul className="space-y-2">
          {LAYERS.map((l) => (
            <li key={l.key}>
              <label className="flex items-center gap-2 text-[12.5px]">
                <input type="checkbox" checked={show[l.key]} onChange={(e) => setShow({ ...show, [l.key]: e.target.checked })} />
                <span className={`h-2 w-2 rounded-full ${l.swatch}`} />{l.label}
                <span className="ml-auto tabular-nums text-faint">{q.data?.[l.key]?.features.length ?? 0}</span>
              </label>
              <p className="ml-6 text-[11px] text-faint">{l.note}</p>
            </li>
          ))}
        </ul>
        {q.error && <div className="mt-3"><ErrorState error={q.error} retry={q.refetch} /></div>}
        {sel && <Selected sel={sel} onClose={() => setSel(null)} />}
      </div>
      <div className="relative min-w-0 flex-1">
        <IntelMap data={q.data} show={show} onSelect={(kind, p) => setSel({ kind, p })} />
        <div className="pointer-events-none absolute bottom-3 left-3 rounded-md border border-line bg-panel/90 px-2.5 py-1.5 text-[11px] text-muted">
          <span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-crit" />P0</span><span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-warn" />P1</span><span className="mr-3"><span className="mr-1 inline-block h-2 w-2 rounded-full bg-blue" />P2</span><span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-muted" />P3</span>
        </div>
      </div>
    </div>
  );
}

function Selected({ sel, onClose }: { sel: { kind: string; p: Record<string, unknown> }; onClose: () => void }) {
  const p = sel.p as Record<string, string | number | boolean | null>;
  return (
    <div className="mt-4 rounded-md border border-line-strong bg-panel-2 p-3 text-[12.5px]">
      <div className="mb-1 flex items-center justify-between"><span className="text-[11px] uppercase tracking-wide text-faint">{sel.kind}</span><button onClick={onClose} className="text-[11px] text-faint hover:text-fg">close</button></div>
      {sel.kind === "events" && (<>
        <div className="flex flex-wrap gap-1"><PriorityBadge p={String(p.priority)} /><StatusBadge s={String(p.status)} /><Badge>{String(p.event_type)}</Badge><OriginBadge o={String(p.data_origin)} /></div>
        <Link href={`/events/${p.id}`} className="mt-1 block font-medium hover:text-blue">{String(p.title)}</Link>
        <p className="mt-1 text-[11.5px] text-faint">Location precision: {String(p.geo_precision)} · relevance {String(p.relevance)}</p>
        <Link href={`/scenario-builder?event=${p.id}`} className="mt-1.5 inline-block text-[12px] text-accent hover:underline">Build scenario from this event →</Link>
      </>)}
      {sel.kind === "companies" && (<><Link href={`/companies/${p.id}`} className="font-medium hover:text-blue">{String(p.name)}</Link><p className="text-[11.5px] text-muted">{String(p.company_type)} · relationship: {String(p.relationship)}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "projects" && (<><Link href={`/projects?focus=${p.id}`} className="font-medium hover:text-blue">{String(p.name)}</Link><p className="text-[11.5px] text-muted">{String(p.status)} · {String(p.risk_level)} risk · CAPEX {eurM(Number(p.capex_m_eur))}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "plants" && (<>
        <div className="font-medium">{String(p.name)}</div>
        <p className="text-[11.5px] text-muted">{String(p.fuel)} · {num(Number(p.capacity_mw))} MW · {String(p.country)}{p.commissioning_year ? ` · since ${p.commissioning_year}` : ""}</p>
        <p className="text-[11.5px] text-muted">Owner: {p.company_id ? <Link href={`/companies/${p.company_id}`} className="text-blue hover:underline">{String(p.company)}</Link> : String(p.owner ?? "not reported")}</p>
        <OriginBadge o="public_reference" /><p className="mt-1 text-[10.5px] text-faint">WRI Global Power Plant Database (2021), CC BY 4.0</p>
      </>)}
      {(sel.kind === "assets" || sel.kind === "lines") && (<><div className="font-medium">{String(p.name)}</div><p className="text-[11.5px] text-muted">{String(p.asset_type)}{p.voltage_kv ? ` · ${num(Number(p.voltage_kv))} kV` : ""}{p.capacity_mw ? ` · ${num(Number(p.capacity_mw))} MW` : ""} · {String(p.status)}</p><OriginBadge o={String(p.data_origin)} /></>)}
      {sel.kind === "relationships" && <p>{String(p.from)} → {String(p.to)} <span className="text-faint">({String(p.relation)})</span></p>}
    </div>
  );
}
