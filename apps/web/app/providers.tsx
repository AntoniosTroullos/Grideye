"use client";

// TanStack Query + the shared live simulation provider, so the scenario of the map stays when a person
// moves between the pages.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { SimulationProvider } from "@/components/map/simulation-context";

let browserQueryClient: QueryClient | undefined;

function getQueryClient() {
  if (typeof window === "undefined") return new QueryClient();
  browserQueryClient ??= new QueryClient();
  return browserQueryClient;
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={getQueryClient()}>
      <SimulationProvider>{children}</SimulationProvider>
    </QueryClientProvider>
  );
}
