import type { ReactNode } from "react";
import { AppSidebar } from "@/components/app-sidebar";
import { DataRefresh } from "@/components/data-refresh";
import { TopBar } from "@/components/top-bar";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Providers } from "../providers";

/** The frame of every page after the login: a sidebar, and a top bar over the page. */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <TooltipProvider>
        <Providers>
          <DataRefresh />
          <SidebarProvider>
            <AppSidebar />
            <SidebarInset className="min-w-0">
              <TopBar />
              {/* No padding here: the live grid map fills this area. The other pages get the
                  page width and the padding from (pages)/layout.tsx. */}
              <main className="flex min-w-0 flex-1 flex-col">{children}</main>
            </SidebarInset>
          </SidebarProvider>
        </Providers>
      </TooltipProvider>
      {/* One toast area for the pages (Sonner): the live map shows a new Emergency here. */}
      <Toaster />
    </>
  );
}
