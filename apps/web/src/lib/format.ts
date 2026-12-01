export function fmtDate(s?: string | null, withTime = false) {
  if (!s) return "—";
  const d = new Date(s);
  if (isNaN(+d)) return s;
  return d.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}) });
}

export function ago(s?: string | null) {
  if (!s) return "never";
  const diff = (Date.now() - new Date(s).getTime()) / 1000;
  const fut = diff < 0;
  const a = Math.abs(diff);
  const v = a < 60 ? `${Math.round(a)}s` : a < 3600 ? `${Math.round(a / 60)}m` : a < 86400 ? `${Math.round(a / 3600)}h` : `${Math.round(a / 86400)}d`;
  return fut ? `in ${v}` : `${v} ago`;
}

export function num(v?: number | null, digits = 0) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-GB", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function eurM(v?: number | null) {
  if (v === null || v === undefined) return "—";
  return v >= 1000 ? `€${num(v / 1000, 2)} bn` : `€${num(v, v < 10 ? 1 : 0)} m`;
}

export const ROLE_LABELS: Record<string, string> = {
  market_intel: "Market Intelligence & Partnerships",
  strategy_finance: "Strategy, M&A & Finance",
  grid_engineering: "Grid Engineering, Procurement & Operations",
  regulatory: "Regulatory & Policy",
  executive: "Executive & Project Management",
  innovation: "Innovation & Technology",
};

export const COUNTRY: Record<string, string> = { BE: "Belgium", DE: "Germany", NL: "Netherlands", FR: "France", GB: "United Kingdom", DK: "Denmark", NO: "Norway", LU: "Luxembourg", EU: "EU-wide" };
