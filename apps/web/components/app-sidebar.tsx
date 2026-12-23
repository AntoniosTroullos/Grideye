"use client";

// The app sidebar. One menu of collapsible sections, and each section opens
// the list of its pages. Each section opens and closes on its own, so several sections can be open at
// the same time (user request, 2026-12-10). The section of the current page opens when the page
// changes; the other sections keep their state. On desktop the sidebar collapses to icons, and only the
// button in the top bar does that: there is no rail on its edge and no keyboard shortcut. In the
// narrow sidebar a click on the icon of a section opens the sidebar and that section. On a phone the
// sidebar is a sheet. The signed-in person and the button to sign out are at its bottom.
// Add the entries of the later pages to NAV_SECTIONS. The path of a page starts with the path of its
// section (/monitoring, /operations, /administration), and the top bar makes its breadcrumb from the
// path: so name the last part of the path as the entry (`/monitoring/live-grid-map`: "Live Grid Map").
import { useQuery } from "@tanstack/react-query";
import { Activity, ChevronRight, LogOut, type LucideIcon, Settings, Zap } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { Logo } from "@/components/logo";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  useSidebar,
} from "@/components/ui/sidebar";
import { personQueries } from "@/lib/queries/person";

type NavSection = { label: string; icon: LucideIcon; items: { href: string; label: string }[] };

// The icon of a section is its only mark in the narrow sidebar, so the three shapes must differ and say
// what the section does (user review, 2026-12-10): a live signal line for Monitoring, the power bolt for
// the work on the grid in Operations, and the gear for Administration. The pages have no icons.

const NAV_SECTIONS: NavSection[] = [
  {
    label: "Monitoring",
    icon: Activity,
    items: [
      { href: "/monitoring/live-grid-map", label: "Live Grid Map" },
      { href: "/monitoring/signals", label: "Signals" },
      { href: "/monitoring/events", label: "Events" },
    ],
  },
  {
    label: "Operations",
    icon: Zap,
    // The Scenario Builder. It took the path of the page of T7.13, which is removed
    // (user request, 2026-12-10). The Grid Balancer page is removed too (user request, 2026-12-10):
    // the numbers of a scenario are in the scenario panel of the live map.
    items: [{ href: "/operations/scenarios", label: "Scenarios" }],
  },
  {
    label: "Administration",
    icon: Settings,
    // The Media Sources page is removed (user request, 2026-12-10): all of its content was typed in
    // the code. Settings has the channel switches of the alert bot, and Logs the messages that
    // GRIDEYE sent or recorded (user requests, 2026-12-11).
    items: [
      { href: "/administration/settings", label: "Settings" },
      { href: "/administration/logs", label: "Logs" },
    ],
  },
];

function isCurrent(href: string, pathname: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

function sectionOf(pathname: string | null): string | null {
  if (pathname === null) return null;
  return (
    NAV_SECTIONS.find((section) => section.items.some((item) => isCurrent(item.href, pathname)))
      ?.label ?? null
  );
}

/** The sections. `pathname` is null in the static shell: then no page is marked, and all sections
 *  are closed. */
function SidebarNavMenu({ pathname }: { pathname: string | null }) {
  const { isMobile, setOpenMobile, state, setOpen: setSidebarOpen } = useSidebar();
  // The sheet on a phone always has its full width.
  const expanded = isMobile || state === "expanded";
  const currentSection = sectionOf(pathname);
  // The open sections, and the page for which they were last adjusted. When the page changes, the
  // section of the new page opens and the others keep their state. This is set while rendering (the
  // React pattern for state that follows a prop), not in an effect, so no closed frame shows first.
  const [openState, setOpenState] = useState(() => ({
    pathname,
    sections: currentSection === null ? [] : [currentSection],
  }));
  let openSections = openState.sections;
  if (openState.pathname !== pathname) {
    if (currentSection !== null && !openSections.includes(currentSection)) {
      openSections = [...openSections, currentSection];
    }
    setOpenState({ pathname, sections: openSections });
  }

  return (
    <SidebarMenu>
      {NAV_SECTIONS.map((section) => {
        // In the narrow sidebar all sections are closed; they keep their state for the wide one.
        const open = expanded && openSections.includes(section.label);
        return (
          <Collapsible
            key={section.label}
            open={open}
            onOpenChange={(next) => {
              // A click on an icon of the narrow sidebar opens the sidebar and that section.
              const show = next || !expanded;
              if (!expanded) setSidebarOpen(true);
              setOpenState({
                pathname,
                sections: show
                  ? [...openSections.filter((label) => label !== section.label), section.label]
                  : openSections.filter((label) => label !== section.label),
              });
            }}
            render={<SidebarMenuItem />}
          >
            {/* A closed section that holds the current page is marked as the current entry, so the
                place stays visible: in the narrow sidebar it is a white square with a blue icon. */}
            <CollapsibleTrigger
              render={
                <SidebarMenuButton
                  isActive={!open && currentSection === section.label}
                  tooltip={section.label}
                />
              }
            >
              <section.icon />
              <span className="flex min-w-0 flex-1 items-center gap-2">
                <span className="truncate">{section.label}</span>
                <ChevronRight className="ml-auto group-data-panel-open/menu-button:rotate-90" />
              </span>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <SidebarMenuSub className="mt-0.5">
                {section.items.map((item) => {
                  const current = pathname !== null && isCurrent(item.href, pathname);
                  return (
                    <SidebarMenuSubItem key={item.href}>
                      <SidebarMenuSubButton
                        render={<Link href={item.href} />}
                        isActive={current}
                        aria-current={current ? "page" : undefined}
                        onClick={() => {
                          if (isMobile) setOpenMobile(false);
                        }}
                      >
                        <span className="flex-1 truncate">{item.label}</span>
                      </SidebarMenuSubButton>
                    </SidebarMenuSubItem>
                  );
                })}
              </SidebarMenuSub>
            </CollapsibleContent>
          </Collapsible>
        );
      })}
    </SidebarMenu>
  );
}

function CurrentSidebarNavMenu() {
  return <SidebarNavMenu pathname={usePathname()} />;
}

/** Who is signed in, and the button to sign out. In the narrow sidebar only its icon stays. */
function SignOut() {
  const { data: person } = useQuery(personQueries.current());
  const [busy, setBusy] = useState(false);

  async function signOut() {
    setBusy(true);
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => null);
    // A full page load: nothing of this account stays in the memory of the browser.
    window.location.assign("/login");
  }

  return (
    <SidebarMenu>
      {person ? (
        <li className="px-2 pt-1 pb-0.5 text-xs leading-5 group-data-[collapsible=icon]:hidden">
          <span className="block truncate font-medium text-sidebar-foreground">{person.name}</span>
          <span className="block truncate text-sidebar-muted-foreground">{person.title}</span>
        </li>
      ) : null}
      <SidebarMenuItem>
        <SidebarMenuButton tooltip="Sign out" disabled={busy} onClick={() => void signOut()}>
          <LogOut />
          <span>Sign out</span>
        </SidebarMenuButton>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

export function AppSidebar() {
  const { isMobile, setOpenMobile } = useSidebar();

  return (
    <Sidebar collapsible="icon" className="border-sidebar-border">
      {/* The same height as the top bar, so that the two lower borders make one line. */}
      <SidebarHeader className="h-12 justify-center overflow-hidden border-b border-sidebar-border px-2 py-0">
        <Link
          href="/monitoring/live-grid-map"
          onClick={() => {
            if (isMobile) setOpenMobile(false);
          }}
          className="flex h-8 items-center rounded-md px-px whitespace-nowrap text-sidebar-foreground outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
        >
          <Logo className="[&>span]:transition-opacity [&>span]:delay-50 [&>span]:duration-200 [&>span]:ease-out-strong group-data-[collapsible=icon]:[&>span]:opacity-0 group-data-[collapsible=icon]:[&>span]:delay-0 group-data-[collapsible=icon]:[&>span]:duration-100" />
        </Link>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <nav aria-label="Main">
            <Suspense fallback={<SidebarNavMenu pathname={null} />}>
              <CurrentSidebarNavMenu />
            </Suspense>
          </nav>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="border-t border-sidebar-border">
        <SignOut />
      </SidebarFooter>
    </Sidebar>
  );
}
