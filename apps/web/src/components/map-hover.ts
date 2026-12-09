import maplibregl, { type Map as MLMap } from "maplibre-gl";

/** A coloured pill in the hover card: a dot plus a short label (status, source, type). */
export type HoverBadge = { label: string; color?: string; title?: string };
/** One map item as the hover card shows it. `key` dedupes the same item drawn by two layers. */
export type HoverItem = { key: string; title: string; accent?: string; value?: string; badges: HoverBadge[]; source?: HoverBadge };
export type Describe = (layerId: string, props: Record<string, unknown>) => HoverItem | null;

export const TONE = { ok: "#3fb950", warn: "#e3a33b", crit: "#f05252", blue: "#4f8cff", cyan: "#22c3d6", accent: "#8b7cf6", muted: "#8f9bb0" };

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const pill = (b: HoverBadge) =>
  `<span class="gx-pill"${b.title ? ` title="${esc(b.title)}"` : ""}><i style="background:${esc(b.color ?? TONE.muted)}"></i>${esc(b.label)}</span>`;

/** The card's HTML: the item under the cursor, then up to `more` others in the same spot, then "+N more". */
export function hoverHtml(items: HoverItem[], more = 3): string {
  const uniq = (bs: HoverBadge[]) => bs.filter((b, i) => bs.findIndex((x) => x.label === b.label) === i);
  const [first, ...rest] = items.map((i) => ({ ...i, badges: uniq(i.badges) }));
  const head = `<div class="gx-hover-head" style="border-color:${esc(first.accent ?? TONE.cyan)}">
    <div class="gx-hover-title">${esc(first.title)}${first.value ? `<span class="gx-hover-value">${esc(first.value)}</span>` : ""}</div>
    <div class="gx-pills">${[...first.badges, ...(first.source ? [first.source] : [])].map(pill).join("")}</div></div>`;
  const list = rest.slice(0, more).map((i) => `<div class="gx-hover-row">
    <div class="gx-hover-row-top"><span>${esc(i.title)}</span>${i.value ? `<b>${esc(i.value)}</b>` : ""}</div>
    <div class="gx-pills">${[...(i.source ? [i.source] : []), ...i.badges].map(pill).join("")}</div></div>`).join("");
  const tail = rest.length > more ? `<div class="gx-hover-more">+${rest.length - more} more</div>` : "";
  return head + (list ? `<div class="gx-hover-list">${list}${tail}</div>` : "");
}

/**
 * Show a hover card (OpenGridWorks style) for features of `layers` under the cursor, including the
 * other items clustered within `radius` px. Purely visual: clicks still go to the map's own handlers.
 * Touch screens have no hover, so there a tap opens the same card (a slightly larger radius suits a finger)
 * and a tap on empty map, a pan or a zoom closes it. Returns a function that removes the listeners.
 */
export function attachHover(m: MLMap, layers: string[] | (() => string[]), describe: Describe, radius = 10): () => void {
  const touch = typeof window !== "undefined" && window.matchMedia?.("(hover: none)").matches;
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "gx-hover", maxWidth: touch ? "calc(100vw - 24px)" : "360px", offset: 14 });
  let frame = 0;
  let last = "";
  const hide = () => { popup.remove(); last = ""; };
  const show = (point: maplibregl.Point, lngLat: maplibregl.LngLat) => {
    const ids = (typeof layers === "function" ? layers() : layers).filter((l) => m.getLayer(l) && m.getLayoutProperty(l, "visibility") !== "none");
    if (!ids.length) return hide();
    const r = touch ? Math.max(radius, 16) : radius;
    const { x, y } = point;
    const hits = m.queryRenderedFeatures([[x - r, y - r], [x + r, y + r]], { layers: ids });
    const seen = new Set<string>();
    const items: HoverItem[] = [];
    for (const f of hits) {
      const it = describe(f.layer.id, f.properties as Record<string, unknown>);
      if (!it || seen.has(it.key)) continue;
      seen.add(it.key);
      items.push(it);
    }
    if (!items.length) return hide();
    const sig = items.map((i) => i.key).join("|");
    if (sig !== last) { popup.setHTML(hoverHtml(items)); last = sig; }
    popup.setLngLat(lngLat);
    if (!popup.isOpen()) popup.addTo(m);
  };
  const onMove = (e: maplibregl.MapMouseEvent) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => show(e.point, e.lngLat));
  };
  const onTap = (e: maplibregl.MapMouseEvent) => show(e.point, e.lngLat);
  const canvas = m.getCanvasContainer();
  if (touch) m.on("click", onTap);
  else m.on("mousemove", onMove);
  m.on("dragstart", hide);
  m.on("zoomstart", hide);
  canvas.addEventListener("mouseleave", hide);
  return () => {
    m.off("mousemove", onMove); m.off("click", onTap); m.off("dragstart", hide); m.off("zoomstart", hide);
    canvas.removeEventListener("mouseleave", hide); hide();
  };
}

// --- Shared labels ----------------------------------------------------------------------------

/** Lifecycle status -> badge. Words stay close to the source: "mapped" data is not called verified. */
export function statusBadge(s: unknown): HoverBadge | null {
  const v = String(s ?? "");
  const map: Record<string, HoverBadge> = {
    in_service: { label: "In service", color: TONE.ok }, operating: { label: "Operating", color: TONE.ok },
    existing: { label: "Existing (mapped)", color: TONE.ok, title: "Mapped as existing in OpenStreetMap; not verified operational" },
    under_construction: { label: "Under construction", color: TONE.warn }, construction: { label: "Under construction", color: TONE.warn },
    planned: { label: "Planned", color: TONE.blue }, permitting: { label: "Permitting", color: TONE.blue }, design: { label: "Design", color: TONE.blue },
    consultation: { label: "Consultation", color: TONE.blue }, under_review: { label: "Under review", color: TONE.warn },
  };
  if (map[v]) return map[v];
  return v ? { label: v.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()), color: TONE.muted } : null;
}

/** Event verification status, as `intel/scoring.py::evidence` sets it. Unverified is always spelled out. */
export function evidenceBadge(s: unknown): HoverBadge | null {
  const v = String(s ?? "");
  if (!v) return null;
  const color = v === "confirmed" ? TONE.ok : v === "corroborated" ? TONE.cyan : v === "disputed" ? TONE.crit : TONE.warn;
  return { label: v === "unverified" ? "UNVERIFIED" : v.charAt(0).toUpperCase() + v.slice(1), color };
}

export function originBadge(o: unknown): HoverBadge | null {
  const v = String(o ?? "");
  const label: Record<string, string> = { live: "Live", synthetic: "Synthetic", replay: "Replay", public_reference: "Public ref.", user: "Org. input", model: "Model output" };
  return v ? { label: label[v] ?? v, color: v === "synthetic" || v === "replay" ? TONE.warn : TONE.muted } : null;
}

export const PRIORITY_TONE: Record<string, string> = { P0: TONE.crit, P1: TONE.warn, P2: TONE.blue, P3: TONE.muted };

export function mw(v: unknown): string | undefined {
  const n = Number(v);
  return v != null && v !== "" && Number.isFinite(n) && n > 0 ? `${n >= 100 ? Math.round(n).toLocaleString("en") : n.toLocaleString("en", { maximumFractionDigits: 1 })} MW` : undefined;
}
