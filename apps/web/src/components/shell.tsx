"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, Bell, Bot, CalendarClock, BookOpen, Building2, CalendarDays, ChevronsLeft, ChevronsRight, FileText, Gauge, Globe2, Landmark, LayoutDashboard,
  FolderOpen, Lightbulb, LogOut, Menu, Network, Newspaper, Radar, Search, Settings, ShieldAlert, Siren, Sparkles, Target, TrendingUp, Users, FolderKanban, X, Zap,
} from "lucide-react";
import { api, useAction, useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago } from "@/lib/format";
import type { Me, Notification } from "@/lib/types";
import { ShellCtx, useShell, type AssistantCtx, type Filters } from "./shell-context";
import { Badge, Loading, PriorityBadge, Select } from "./ui";
import { LiveTicker } from "./live-ticker";
import { ChatDock } from "./floating-assistant";
import { SearchPalette } from "./search-palette";

export const NAV = [
  { href: "/", label: "Home", icon: LayoutDashboard },
  { href: "/threat-brief", label: "Daily Threat Brief", icon: Newspaper },
  { href: "/cases", label: "Case Tracking", icon: FolderOpen },
  { href: "/demonstrations", label: "Demonstration Forecast", icon: CalendarClock },
  { href: "/event-alerts", label: "Event Alerts", icon: Siren },
  { href: "/forecast", label: "Risk Forecast", icon: TrendingUp },
  { href: "/bot", label: "Alert Bot", icon: Bot },
  { href: "/risk", label: "Project Risk Radar", icon: Gauge },
  { href: "/scenario-builder", label: "Scenario Builder", icon: Zap },
  { href: "/market", label: "Market Intelligence", icon: Radar },
  { href: "/map", label: "Global Intelligence Map", icon: Globe2 },
  { href: "/companies", label: "Companies & Partners", icon: Building2 },
  { href: "/strategy", label: "Strategy Profile", icon: Target },
  { href: "/research", label: "AI Research", icon: Sparkles },
  { href: "/scenarios", label: "Strategic Scenarios", icon: TrendingUp },
  { href: "/live-grid", label: "Live Grid", icon: Zap },
  { href: "/simulation", label: "Market Simulation", icon: Activity },
  { href: "/infrastructure", label: "Infrastructure & Grid", icon: Network },
  { href: "/regulatory", label: "Regulatory & Policy", icon: Landmark },
  { href: "/projects", label: "Projects & Portfolio", icon: FolderKanban },
  { href: "/innovation", label: "Innovation & Technology", icon: Lightbulb },
  { href: "/knowledge", label: "Organizational Knowledge", icon: BookOpen },
  { href: "/meetings", label: "Meetings & Calendar", icon: CalendarDays },
  { href: "/team", label: "Team & Resources", icon: Users },
  { href: "/alerts", label: "Risks & Alerts", icon: ShieldAlert },
  { href: "/reports", label: "Reports", icon: FileText },
  { href: "/settings", label: "Settings", icon: Settings },
];

function assistantContextFromPath(path: string): AssistantCtx {
  const m = path.match(/^\/(companies|events)\/(\d+)/);
  if (!m) return null;
  return { type: m[1] === "companies" ? "company" : "event", id: Number(m[2]) };
}

export function Shell({ children }: { children: React.ReactNode }) {
  const me = useApi<Me>("auth/me", { refetchInterval: 30_000 });
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [filters, setFiltersState] = useState<Filters>({ days: 30, geo: "all" });
  const [assistant, setAssistant] = useState<{ open: boolean; ctx: AssistantCtx }>({ open: false, ctx: null });
  const [searchOpen, setSearchOpen] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  // The phone drawer closes whenever the page changes.
  useEffect(() => setMobileNav(false), [path]);

  useEffect(() => {
    try {
      const s = JSON.parse(localStorage.getItem("gx.filters") || "null");
      if (s?.days) setFiltersState(s);
      setCollapsed(localStorage.getItem("gx.nav") === "1");
    } catch {}
  }, []);
  const setFilters = (f: Filters) => {
    setFiltersState(f);
    try { localStorage.setItem("gx.filters", JSON.stringify(f)); } catch {}
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearchOpen(true); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const closeAssistant = useCallback(() => setAssistant((a) => ({ open: false, ctx: a.ctx })), []);
  const ctx = useMemo(() => me.data && {
    me: me.data, filters, setFilters,
    openAssistant: (c?: AssistantCtx) => setAssistant({ open: true, ctx: c ?? assistantContextFromPath(path) }),
  }, [me.data, filters, path]);

  if (me.isLoading || !ctx) {
    return <div className="flex min-h-screen items-center justify-center"><div className="w-64"><Loading label="Signing in" /></div></div>;
  }

  return (
    <ShellCtx.Provider value={ctx}>
      <div className="flex min-h-screen">
        <aside className={cn("sticky top-0 hidden h-screen shrink-0 flex-col border-r border-line bg-panel transition-[width] md:flex", collapsed ? "w-[52px]" : "w-[228px]")}>
          <div className="flex h-12 items-center gap-2 border-b border-line px-3">
            <Gauge className="h-5 w-5 shrink-0 text-accent" />
            {!collapsed && <span className="text-[14px] font-semibold tracking-[0.18em]">GRIDEYE</span>}
          </div>
          <nav aria-label="Main" className="flex-1 overflow-y-auto py-2">
            <NavLinks path={path} collapsed={collapsed} critical={ctx.me.open_critical_alerts} />
          </nav>
          <div className="border-t border-line p-2">
            {!collapsed && <p className="mb-2 px-1 text-[10.5px] leading-snug text-faint">Synthetic demo tenant. Not a replacement for operational emergency systems.</p>}
            <button onClick={() => { setCollapsed(!collapsed); try { localStorage.setItem("gx.nav", collapsed ? "0" : "1"); } catch {} }}
              className="flex w-full items-center justify-center rounded-md py-1.5 text-faint hover:bg-panel-2 hover:text-fg" aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
              {collapsed ? <ChevronsRight className="h-4 w-4" /> : <ChevronsLeft className="h-4 w-4" />}
            </button>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar onSearch={() => setSearchOpen(true)} onMenu={() => setMobileNav(true)} />
          <LiveTicker />
          <main className="min-w-0 flex-1 pb-28">{children}</main>
        </div>

      </div>
      {mobileNav && <MobileNav path={path} onClose={() => setMobileNav(false)} />}
      <SearchPalette open={searchOpen} onClose={() => setSearchOpen(false)} />
      <ChatDock open={assistant.open} ctx={assistant.ctx} navWidth={collapsed ? 52 : 228} onOpen={(c) => (c === null ? setAssistant((a) => ({ open: true, ctx: a.ctx })) : ctx.openAssistant(c))} onClose={closeAssistant} />
    </ShellCtx.Provider>
  );
}

function NavLinks({ path, collapsed = false, critical }: { path: string; collapsed?: boolean; critical: number }) {
  return <>
    {NAV.map((n) => {
      const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
      const Icon = n.icon;
      return (
        <Link key={n.href} href={n.href} title={collapsed ? n.label : undefined}
          className={cn("mx-2 my-0.5 flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[12.5px] max-md:py-2.5 max-md:text-[14px]", active ? "bg-accent/12 text-fg" : "text-muted hover:bg-panel-2 hover:text-fg")}>
          <Icon className={cn("h-4 w-4 shrink-0", active && "text-accent")} />
          {!collapsed && <span className="truncate">{n.label}</span>}
          {!collapsed && n.href === "/alerts" && critical > 0 && <span className="ml-auto rounded bg-crit/15 px-1.5 text-[10.5px] font-semibold text-crit">{critical}</span>}
        </Link>
      );
    })}
  </>;
}

/** Phones: the side navigation, global filters, role and sign-out in a drawer opened from the top bar. */
function MobileNav({ path, onClose }: { path: string; onClose: () => void }) {
  const { me, filters, setFilters } = useShell();
  const router = useRouter();
  const setRole = useAction((role: string) => api("auth/role", { body: { role } }));
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", h); document.body.style.overflow = prev; };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[60] md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
      <button aria-label="Close navigation" onClick={onClose} className="absolute inset-0 bg-black/60" />
      <div className="absolute inset-y-0 left-0 flex w-[86vw] max-w-[320px] flex-col border-r border-line bg-panel shadow-2xl">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-3">
          <Gauge className="h-5 w-5 text-accent" />
          <span className="text-[14px] font-semibold tracking-[0.18em]">GRIDEYE</span>
          <button onClick={onClose} aria-label="Close navigation" className="ml-auto flex h-9 w-9 items-center justify-center rounded-md text-muted hover:bg-panel-2 hover:text-fg"><X className="h-5 w-5" /></button>
        </div>
        <div className="space-y-2 border-b border-line p-3">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0 leading-tight">
              <div className="truncate text-[13px] font-medium">{me.name}</div>
              <div className="text-[11px] text-faint">clearance: {me.clearance}</div>
            </div>
            <button title="Sign out" aria-label="Sign out" onClick={async () => { await api("auth/logout", { body: {} }).catch(() => {}); router.push("/login"); }}
              className="flex h-9 items-center gap-1.5 rounded-md border border-line px-2.5 text-[12px] text-muted hover:text-fg"><LogOut className="h-4 w-4" />Sign out</button>
          </div>
          <Select label="Active role" className="h-9 w-full" value={me.active_role} onChange={(v) => setRole.mutate(v)}
            options={me.allowed_roles.map((r) => ({ value: r.key, label: r.label }))} />
          <div className="grid grid-cols-2 gap-2">
            <Select label="Time window" className="h-9 w-full" value={String(filters.days)} onChange={(v) => setFilters({ ...filters, days: Number(v) })} options={TIME_OPTIONS} />
            <Select label="Geography" className="h-9 w-full" value={filters.geo} onChange={(v) => setFilters({ ...filters, geo: v })} options={GEO_OPTIONS} />
          </div>
        </div>
        <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto py-2">
          <NavLinks path={path} critical={me.open_critical_alerts} />
        </nav>
        <p className="border-t border-line p-3 text-[10.5px] leading-snug text-faint">Synthetic demo tenant. Not a replacement for operational emergency systems.</p>
      </div>
    </div>
  );
}

const TIME_OPTIONS = [{ value: "7", label: "Last 7 days" }, { value: "30", label: "Last 30 days" }, { value: "90", label: "Last 90 days" }, { value: "365", label: "Last 12 months" }];
const GEO_OPTIONS = [{ value: "all", label: "All geographies" }, { value: "home", label: "Home markets (BE, DE)" }, { value: "BE", label: "Belgium" }, { value: "DE", label: "Germany" }, { value: "neighbours", label: "Neighbouring markets" }];

function TopBar({ onSearch, onMenu }: { onSearch: () => void; onMenu: () => void }) {
  const { me, filters, setFilters } = useShell();
  const router = useRouter();
  const setRole = useAction((role: string) => api("auth/role", { body: { role } }));
  return (
    <header className="sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-line bg-bg/95 px-2 backdrop-blur md:px-4">
      <button onClick={onMenu} aria-label="Open navigation" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-muted hover:bg-panel-2 hover:text-fg md:hidden"><Menu className="h-5 w-5" /></button>
      <Link href="/" className="flex items-center gap-1.5 md:hidden" aria-label="GRIDEYE home"><Gauge className="h-5 w-5 text-accent" /><span className="text-[13px] font-semibold tracking-[0.18em]">GRIDEYE</span></Link>
      <button onClick={onSearch} aria-label="Search" className="flex h-9 w-9 shrink-0 items-center justify-center gap-2 rounded-md border-line-strong text-[12.5px] text-faint hover:border-faint max-md:order-last md:h-8 md:w-[300px] md:justify-start md:border md:bg-panel md:px-2.5">
        <Search className="h-4 w-4 md:h-3.5 md:w-3.5" /><span className="hidden md:inline">Search events, companies, projects…</span>
        <kbd className="ml-auto hidden rounded border border-line-strong px-1 text-[10px] md:inline">⌘K</kbd>
      </button>
      <Select label="Time window" className="hidden md:block" value={String(filters.days)} onChange={(v) => setFilters({ ...filters, days: Number(v) })} options={TIME_OPTIONS} />
      <Select label="Geography" className="hidden md:block" value={filters.geo} onChange={(v) => setFilters({ ...filters, geo: v })} options={GEO_OPTIONS} />
      <div className="flex-1" />
      {me.open_critical_alerts > 0 && (
        <Link href="/alerts" className="flex h-8 items-center gap-1.5 rounded-md border border-crit/50 bg-crit/10 px-2 text-[12px] font-semibold text-crit md:px-2.5" title="Open P0 alerts that need acknowledgement">
          <ShieldAlert className="h-3.5 w-3.5" /> {me.open_critical_alerts}<span className="hidden sm:inline"> critical</span>
        </Link>
      )}
      <NotificationBell unread={me.unread_notifications} />
      <Select label="Active role" className="hidden max-w-[230px] md:block" value={me.active_role} onChange={(v) => setRole.mutate(v)}
        options={me.allowed_roles.map((r) => ({ value: r.key, label: r.label }))} />
      <div className="hidden items-center gap-2 pl-1 md:flex">
        <div className="text-right leading-tight">
          <div className="text-[12.5px] font-medium">{me.name}</div>
          <div className="text-[10.5px] text-faint">clearance: {me.clearance}</div>
        </div>
        <button title="Sign out" aria-label="Sign out" onClick={async () => { await api("auth/logout", { body: {} }).catch(() => {}); router.push("/login"); }}
          className="rounded-md p-1.5 text-faint hover:bg-panel-2 hover:text-fg"><LogOut className="h-4 w-4" /></button>
      </div>
    </header>
  );
}

function NotificationBell({ unread }: { unread: number }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const q = useApi<{ unread: number; items: Notification[] }>(open ? "notifications?limit=20" : null);
  const readAll = useAction(() => api("notifications/read-all", { body: {} }));
  const ack = useAction((id: number) => api(`notifications/${id}/ack`, { body: {} }));
  const router = useRouter();
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  return (
    <div className="relative" ref={ref}>
      <button aria-label={`Notifications, ${unread} unread`} onClick={() => setOpen(!open)} className="relative flex h-8 w-8 items-center justify-center rounded-md text-muted hover:bg-panel-2 hover:text-fg">
        <Bell className="h-4 w-4" />
        {unread > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-[16px] rounded-full bg-accent px-1 text-center text-[10px] font-semibold leading-4 text-white">{unread}</span>}
      </button>
      {open && (
        <div className="z-50 rounded-lg border border-line-strong bg-panel shadow-2xl max-md:fixed max-md:inset-x-2 max-md:top-14 md:absolute md:right-0 md:top-10 md:w-[420px]">
          <div className="flex items-center justify-between border-b border-line px-3 py-2">
            <span className="text-[12.5px] font-semibold">Notifications</span>
            <div className="flex gap-2 text-[11.5px]">
              <button className="text-blue hover:underline" onClick={() => readAll.mutate(undefined)}>Mark all read</button>
              <Link className="text-blue hover:underline" href="/alerts" onClick={() => setOpen(false)}>All alerts</Link>
            </div>
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            {q.isLoading && <div className="p-3"><Loading /></div>}
            {q.data?.items.length === 0 && <div className="p-6 text-center text-[12px] text-faint">No notifications.</div>}
            {q.data?.items.map((n) => (
              <div key={n.id} className={cn("border-b border-line px-3 py-2.5", !n.read_at && "bg-accent/[0.04]")}>
                <div className="flex items-start gap-2">
                  <PriorityBadge p={n.priority} />
                  <button className="flex-1 text-left text-[12.5px] font-medium hover:text-blue" onClick={() => { if (n.link) router.push(n.link); setOpen(false); api(`notifications/${n.id}/read`, { body: {} }); }}>{n.title}</button>
                  {!n.read_at && <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-accent" aria-label="unread" />}
                </div>
                {n.body && <p className="mt-1 text-[11.5px] text-muted">{n.body}</p>}
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10.5px] text-faint">
                  <span>{ago(n.created_at)}</span>·<span title="Why you received this">{n.routing_reason}</span>
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-1">
                  {n.deliveries.map((d) => (
                    <Badge key={d.channel} tone={d.status === "delivered" ? "ok" : d.status === "failed" ? "crit" : "neutral"} title={d.detail}>{d.channel}: {d.status}</Badge>
                  ))}
                  {n.alert_id && !n.acknowledged_at && <button onClick={() => ack.mutate(n.id)} className="ml-auto text-[11px] font-medium text-blue hover:underline">Acknowledge</button>}
                  {n.acknowledged_at && <span className="ml-auto text-[10.5px] text-ok">acknowledged</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

