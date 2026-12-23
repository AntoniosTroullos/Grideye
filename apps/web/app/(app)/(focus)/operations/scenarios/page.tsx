// The Scenario Builder at `/operations/scenarios`: it took the path of the page of T7.13,
// which is removed (user request, 2026-12-10). Designed again from zero on 2026-12-10 (user request). It starts
// with the title "Create your own scenarios" and one text box in the centre of the page; the first message
// moves the box to the bottom left and the page becomes a chat with the chat, with the generated scenarios in
// a column at the right. Each visit is a new chat with a new id: after the first message, the address is
// the page of the chat (`[chatId]/page.tsx`), which opens the stored chat later. Below the box, the
// history lists the earlier chats. The page says one time that each result is model output. It is in
// the route group `(focus)`: no padding and no footer.
import { randomUUID } from "node:crypto";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { ScenarioStudio } from "@/components/scenario-builder/scenario-studio";
import { StudioSkeleton } from "@/components/scenario-builder/studio-skeleton";
import { scenarioChatEnabled } from "@/lib/server/scenario-chat";
import { listScenarioChats } from "@/lib/server/scenario-chats";

export const metadata: Metadata = { title: "Scenarios" };

/** The newest chats that the history below the box shows; "See full history" shows all. */
const RECENT_CHATS = 5;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default function ScenariosPage({ searchParams }: { searchParams: SearchParams }) {
  // The chat reads the address (`?event=<id>`) and the server settings.
  return (
    <Suspense fallback={<StudioSkeleton />}>
      <Studio searchParams={searchParams} />
    </Suspense>
  );
}

async function Studio({ searchParams }: { searchParams: SearchParams }) {
  // The key is a setting of the running server, not of the build.
  await connection();
  const value = (await searchParams).event;
  const eventId = typeof value === "string" && UUID.test(value) ? value : null;
  // A new chat id for each visit: the key starts a new chat when the sidebar opens this page again
  // (Next.js keeps the state of a page that comes back with Back).
  const chatId = randomUUID();
  const recent = await listScenarioChats(RECENT_CHATS);
  return (
    <ScenarioStudio
      key={chatId}
      chatId={chatId}
      enabled={scenarioChatEnabled()}
      initialEventId={eventId}
      recent={recent}
    />
  );
}
