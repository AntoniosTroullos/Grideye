// One chat of the Scenario Builder: `/operations/scenarios/<id>`. A stored chat
// (the API) opens as it was: the log, the scenarios, and the questions that still wait for an
// answer. A new id is a new chat: with `?event=<id>` ("Make scenarios" on an event, through `new/`), the
// first message about the event goes to the chat at once. The page is in the route group `(focus)`: no
// padding and no footer.
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";
import { z } from "zod";
import { replayChat } from "@/components/scenario-builder/chat-replay";
import { ScenarioStudio } from "@/components/scenario-builder/scenario-studio";
import { StudioSkeleton } from "@/components/scenario-builder/studio-skeleton";
import { scenarioChatEnabled } from "@/lib/server/scenario-chat";
import { getEventHeading, getScenarioChat } from "@/lib/server/scenario-chats";

export const metadata: Metadata = { title: "Scenarios" };

type Params = Promise<{ chatId: string }>;
type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default function ScenarioChatPage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams: SearchParams;
}) {
  return (
    <Suspense fallback={<StudioSkeleton chat />}>
      <Chat params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Chat({ params, searchParams }: { params: Params; searchParams: SearchParams }) {
  // The chat is read for each request; the key is a setting of the running server.
  await connection();
  const id = z.uuid().safeParse((await params).chatId);
  if (!id.success) notFound();
  const enabled = scenarioChatEnabled();

  const stored = await getScenarioChat(id.data);
  if (stored && stored.turns.length > 0) {
    return (
      <ScenarioStudio
        key={id.data}
        chatId={id.data}
        enabled={enabled}
        initial={replayChat(stored.turns)}
      />
    );
  }

  // A new chat. From an event, the first message goes at once (with the chat on).
  const query = await searchParams;
  const event = z.uuid().safeParse(query.event);
  // A first message from the map (a weather forecast): in the box, not sent.
  const prompt = z.string().trim().min(1).max(600).safeParse(query.prompt);
  const heading = event.success ? await getEventHeading(event.data) : null;
  const start = event.success && heading !== null ? { eventId: event.data, heading } : null;
  return (
    <ScenarioStudio
      key={id.data}
      chatId={id.data}
      enabled={enabled}
      autoStart={enabled ? start : null}
      initialEventId={!enabled && start ? start.eventId : null}
      initialText={start === null && prompt.success ? prompt.data : null}
    />
  );
}
