"use client";

import Link from "next/link";
import { forwardRef, useEffect, useState } from "react";
import { AlertTriangle, Info, Loader2, X } from "lucide-react";
import { cn } from "@/lib/cn";

/* ------------------------------------------------------------------ layout */

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[1600px] px-3 py-4 md:px-5 md:py-5">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[18px] font-semibold tracking-tight">{title}</h1>
          {subtitle && <div className="mt-0.5 text-[12.5px] text-muted">{subtitle}</div>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}

export function Card({ title, actions, children, className, bodyClass, subtitle }: { title?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cn("min-w-0 rounded-lg border border-line bg-panel", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3.5 py-2.5">
          <div className="min-w-0">
            {title && <h2 className="truncate text-[12.5px] font-semibold uppercase tracking-wide text-muted">{title}</h2>}
            {subtitle && <div className="text-[11.5px] text-faint">{subtitle}</div>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
        </header>
      )}
      <div className={cn("p-3.5", bodyClass)}>{children}</div>
    </section>
  );
}

/* ------------------------------------------------------------------ controls */

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "default" | "ghost" | "danger"; size?: "sm" | "md"; loading?: boolean };
export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button({ variant = "default", size = "md", loading, className, children, disabled, ...rest }, ref) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-blue",
        size === "sm" ? "h-7 px-2.5 text-[12px]" : "h-8 px-3 text-[12.5px]",
        variant === "primary" && "border-accent/60 bg-accent/90 text-white hover:bg-accent",
        variant === "default" && "border-line-strong bg-panel-2 text-fg hover:border-faint",
        variant === "ghost" && "border-transparent text-muted hover:bg-panel-2 hover:text-fg",
        variant === "danger" && "border-crit/50 bg-crit/10 text-crit hover:bg-crit/20",
        className,
      )}
      {...rest}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
});

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn("h-8 w-full rounded-md border border-line-strong bg-bg px-2.5 text-[12.5px] text-fg placeholder:text-faint focus:border-blue focus:outline-none", props.className)} />;
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cn("w-full rounded-md border border-line-strong bg-bg px-2.5 py-2 text-[12.5px] text-fg placeholder:text-faint focus:border-blue focus:outline-none", props.className)} />;
}

export function Select({ value, onChange, options, className, label }: { value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; className?: string; label?: string }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn("h-8 rounded-md border border-line-strong bg-bg px-2 text-[12.5px] text-fg focus:border-blue focus:outline-none", className)}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11.5px] font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-faint">{hint}</span>}
    </label>
  );
}

export function Tabs<T extends string>({ value, onChange, tabs }: { value: T; onChange: (v: T) => void; tabs: { value: T; label: React.ReactNode }[] }) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-line [scrollbar-width:none]">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} onClick={() => onChange(t.value)}
          className={cn("-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-[12.5px] font-medium", value === t.value ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 p-4 pt-[8vh]" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()} className={cn("w-full rounded-lg border border-line-strong bg-panel shadow-2xl", wide ? "max-w-3xl" : "max-w-lg")}>
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 className="text-[14px] font-semibold">{title}</h2>
          <button aria-label="Close" onClick={onClose} className="text-faint hover:text-fg"><X className="h-4 w-4" /></button>
        </div>
        <div className="max-h-[75vh] overflow-y-auto p-4">{children}</div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ badges */

export function Badge({ children, tone = "neutral", className, title }: { children: React.ReactNode; tone?: "neutral" | "ok" | "warn" | "crit" | "accent" | "blue" | "cyan"; className?: string; title?: string }) {
  const tones = {
    neutral: "border-line-strong text-muted",
    ok: "border-ok/40 text-ok bg-ok/5",
    warn: "border-warn/40 text-warn bg-warn/5",
    crit: "border-crit/50 text-crit bg-crit/10",
    accent: "border-accent/40 text-accent bg-accent/5",
    blue: "border-blue/40 text-blue bg-blue/5",
    cyan: "border-cyan/40 text-cyan bg-cyan/5",
  };
  return <span title={title} className={cn("inline-flex h-[18px] items-center gap-1 whitespace-nowrap rounded border px-1.5 text-[10.5px] font-medium leading-none", tones[tone], className)}>{children}</span>;
}

export function PriorityBadge({ p }: { p?: string | null }) {
  if (!p) return null;
  const tone = p === "P0" ? "crit" : p === "P1" ? "warn" : p === "P2" ? "blue" : "neutral";
  const title = { P0: "Critical: immediate attention", P1: "High: same-day review", P2: "Medium: include in daily brief", P3: "Low: weekly digest" }[p];
  return <Badge tone={tone} title={title}>{p}</Badge>;
}

export const STATUS_HELP: Record<string, string> = {
  confirmed: "Confirmed: reported by an official or primary source (company, regulator, EU institution).",
  corroborated: "Corroborated: reported by at least two independent, non-syndicated sources.",
  unverified: "Unverified: a single non-primary source. Treat as a lead, not a fact.",
  disputed: "Disputed: sources contradict each other or the subject denied it.",
  superseded: "Superseded: replaced by a later development.",
};

export function StatusBadge({ s }: { s?: string | null }) {
  if (!s) return null;
  const tone = s === "confirmed" ? "ok" : s === "corroborated" ? "cyan" : s === "unverified" ? "warn" : s === "disputed" ? "crit" : "neutral";
  return <Badge tone={tone} title={STATUS_HELP[s]}>{s}</Badge>;
}

export function OriginBadge({ o }: { o?: string | null }) {
  if (!o || o === "live") return o === "live" ? <Badge tone="ok" title="Retrieved from a live external source">live</Badge> : null;
  const label = { synthetic: "synthetic", replay: "replay", public_reference: "public ref.", historical: "historical", simulated: "simulated", model: "model output", user: "org. input" }[o] ?? o;
  const help = {
    synthetic: "Synthetic demo data. Not a real company record or Elia measurement.",
    replay: "Replayed from a fixed fixture for the demo.",
    public_reference: "Publicly known organization, used as reference context only.",
    user: "Entered by the organization (e.g. its strategy brief). Its own assessment, not independently verified.",
  }[o];
  return <Badge tone="neutral" className="border-dashed" title={help}>{label}</Badge>;
}

export function SensitivityBadge({ s }: { s?: string | null }) {
  if (!s || s === "public") return null;
  return <Badge tone={s === "restricted" ? "crit" : s === "confidential" ? "warn" : "neutral"} title={`Access level: ${s}`}>{s}</Badge>;
}

/* ------------------------------------------------------------------ states */

export function Loading({ label = "Loading", rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div aria-busy="true" aria-label={label} className="space-y-2">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-4 animate-pulse rounded bg-panel-2" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

export function Empty({ children, icon }: { children: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1.5 py-6 text-center text-[12.5px] text-faint">
      {icon ?? <Info className="h-4 w-4" />}
      <div>{children}</div>
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div className="flex items-center gap-2 rounded-md border border-crit/40 bg-crit/5 px-3 py-2 text-[12.5px] text-crit">
      <AlertTriangle className="h-4 w-4 shrink-0" />
      <span className="flex-1">{msg}</span>
      {retry && <Button size="sm" variant="ghost" onClick={retry}>Retry</Button>}
    </div>
  );
}

/** Render loading / error / empty / content for a TanStack query result. */
export function Q<T>({ q, children, empty, isEmpty, rows }: { q: { data?: T; isLoading: boolean; error: unknown; refetch: () => unknown }; children: (d: T) => React.ReactNode; empty?: React.ReactNode; isEmpty?: (d: T) => boolean; rows?: number }) {
  if (q.isLoading) return <Loading rows={rows} />;
  if (q.error) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  if (q.data === undefined) return null;
  if (isEmpty?.(q.data) || (Array.isArray(q.data) && q.data.length === 0)) return <Empty>{empty ?? "Nothing to show yet."}</Empty>;
  return <>{children(q.data)}</>;
}

export function Kpi({ label, value, unit, definition, href, tone }: { label: string; value: React.ReactNode; unit?: string; definition?: string; href?: string | null; tone?: string | null }) {
  const body = (
    <div className={cn("group h-full rounded-lg border border-line bg-panel px-3.5 py-3 transition-colors", href && "hover:border-line-strong")}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11.5px] font-medium text-muted">{label}</div>
        {definition && <span title={definition} className="cursor-help text-faint"><Info className="h-3.5 w-3.5" /></span>}
      </div>
      <div className={cn("mt-1.5 text-[22px] font-semibold tabular-nums leading-none", tone === "crit" && "text-crit", tone === "warn" && "text-warn", tone === "ok" && "text-ok")}>
        {value ?? "—"}
      </div>
      {unit && <div className="mt-1 text-[11px] text-faint">{unit}</div>}
    </div>
  );
  return href ? <Link href={href} className="block h-full">{body}</Link> : body;
}

export function Meter({ value, max = 100, tone = "cyan" }: { value: number; max?: number; tone?: "cyan" | "warn" | "crit" | "ok" }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const c = { cyan: "bg-cyan", warn: "bg-warn", crit: "bg-crit", ok: "bg-ok" }[tone];
  return <div className="h-1.5 w-full rounded bg-panel-2"><div className={cn("h-1.5 rounded", c)} style={{ width: `${pct}%` }} /></div>;
}

export function useDebounced<T>(v: T, ms = 250) {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}
