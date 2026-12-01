"use client";

import { useRouter } from "next/navigation";

type Node = { id: number; name: string; type: string; relationship: string; center?: boolean };
type Edge = { from: number; to: number; relation: string; event_id?: number };
const COLOR: Record<string, string> = { self: "#8b7cf6", supplier: "#4f8cff", partner: "#22c3d6", competitor: "#e3a33b", customer: "#3fb950", watch: "#8f9bb0", none: "#5f6b80" };

/** Radial ego-network: the profiled company in the middle, related companies around it. */
export function RelationshipGraph({ nodes, edges, height = 300 }: { nodes: Node[]; edges: Edge[]; height?: number }) {
  const router = useRouter();
  const w = 560, h = height, cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 46;
  const center = nodes.find((n) => n.center) ?? nodes[0];
  const others = nodes.filter((n) => n !== center);
  const pos = new Map<number, { x: number; y: number }>([[center.id, { x: cx, y: cy }]]);
  others.forEach((n, i) => { const a = (2 * Math.PI * i) / Math.max(1, others.length) - Math.PI / 2; pos.set(n.id, { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) }); });
  const seen = new Set<string>();
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label="Company relationship graph">
      {edges.map((e, i) => {
        const a = pos.get(e.from), b = pos.get(e.to);
        const key = `${Math.min(e.from, e.to)}-${Math.max(e.from, e.to)}-${e.relation}`;
        if (!a || !b || seen.has(key)) return null;
        seen.add(key);
        const ev = e.relation.startsWith("event");
        return (
          <g key={i}>
            <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={ev ? "#e3a33b" : "#2a3650"} strokeWidth={1.3} strokeDasharray={ev ? "4 3" : undefined} />
            <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 3} fill="#5f6b80" fontSize={9.5} textAnchor="middle">{e.relation.replace("event: ", "")}</text>
          </g>
        );
      })}
      {nodes.map((n) => {
        const p = pos.get(n.id)!;
        return (
          <g key={n.id} className="cursor-pointer" onClick={() => !n.center && router.push(`/companies/${n.id}`)}>
            <circle cx={p.x} cy={p.y} r={n.center ? 9 : 6} fill={COLOR[n.relationship] ?? "#5f6b80"} stroke="#070b14" strokeWidth={2} />
            <text x={p.x} y={p.y + (n.center ? 22 : 18)} fill={n.center ? "#e5eaf2" : "#8f9bb0"} fontSize={n.center ? 12 : 10.5} fontWeight={n.center ? 600 : 400} textAnchor="middle">{n.name}</text>
          </g>
        );
      })}
    </svg>
  );
}

export const GRAPH_LEGEND = COLOR;
