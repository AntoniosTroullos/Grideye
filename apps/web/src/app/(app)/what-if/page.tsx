import { redirect } from "next/navigation";

/** Old address of the Scenario Builder, kept so shared links still work. */
export default async function WhatIfRedirect({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(await searchParams)) if (typeof v === "string") sp.set(k, v);
  const q = sp.toString();
  redirect(`/scenario-builder${q ? `?${q}` : ""}`);
}
