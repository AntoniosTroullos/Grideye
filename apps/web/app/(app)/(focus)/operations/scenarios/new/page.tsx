// A new chat of the Scenario Builder: a new id, then the page of that chat. "Make
// scenarios" on an event links here with the event (`?event=<id>`); the chat page then sends the first
// message at once. A forecast on the map links here with a first message (`?prompt=<text>`): the box of
// the chat has it, not sent. Each visit gives a new id, so the link has no prefetch.
import { randomUUID } from "node:crypto";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";
import { z } from "zod";
import { StudioSkeleton } from "@/components/scenario-builder/studio-skeleton";

export const metadata: Metadata = { title: "Scenarios" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default function NewScenarioChatPage({ searchParams }: { searchParams: SearchParams }) {
  return (
    <Suspense fallback={<StudioSkeleton chat />}>
      <NewChat searchParams={searchParams} />
    </Suspense>
  );
}

async function NewChat({ searchParams }: { searchParams: SearchParams }): Promise<never> {
  // A new id for each request, not one for the build.
  await connection();
  const params = await searchParams;
  const event = z.uuid().safeParse(params.event);
  const prompt = z.string().trim().min(1).max(600).safeParse(params.prompt);
  const query = event.success
    ? `?event=${event.data}`
    : prompt.success
      ? `?prompt=${encodeURIComponent(prompt.data)}`
      : "";
  redirect(`/operations/scenarios/${randomUUID()}${query}`);
}
