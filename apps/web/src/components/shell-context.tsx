"use client";

import { createContext, useContext } from "react";
import type { Me } from "@/lib/types";

export type Filters = { days: number; geo: string };
export type AssistantCtx = { type?: "company" | "event"; id?: number; label?: string; prompt?: string } | null;

export const ShellCtx = createContext<{
  me: Me;
  filters: Filters;
  setFilters: (f: Filters) => void;
  openAssistant: (ctx?: AssistantCtx) => void;
}>(null as never);

export const useShell = () => useContext(ShellCtx);

/** Countries matching the global geography filter, or undefined for all. */
export function geoCountries(geo: string): string[] | undefined {
  return { all: undefined, home: ["BE", "DE"], BE: ["BE"], DE: ["DE"], neighbours: ["NL", "FR", "LU", "DK", "GB", "NO"] }[geo];
}
