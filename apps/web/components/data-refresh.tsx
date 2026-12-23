"use client";

// Asks the API to refresh the public data (news, weather, market series, outages) while a page is open.
// The API decides what is due: each source has its own interval. So the browser asks every 10 minutes,
// and one time for all pages of the tab.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { z } from "zod";

const ASK_MS = 10 * 60_000;
const KEY = "grideye-refresh-asked";
const answerSchema = z.object({ refreshed: z.boolean() });

export function DataRefresh() {
  const queryClient = useQueryClient();
  useEffect(() => {
    const ask = async () => {
      try {
        if (Date.now() - Number(sessionStorage.getItem(KEY) ?? 0) < ASK_MS) return;
        sessionStorage.setItem(KEY, String(Date.now()));
      } catch {
        // No storage in this browser: ask anyway.
      }
      const response = await fetch("/api/refresh", { method: "POST" }).catch(() => null);
      if (!response?.ok) return;
      const answer = answerSchema.safeParse(await response.json().catch(() => null));
      if (answer.success && answer.data.refreshed) await queryClient.invalidateQueries();
    };
    void ask();
    const timer = setInterval(() => void ask(), ASK_MS + 5_000);
    return () => clearInterval(timer);
  }, [queryClient]);
  return null;
}
