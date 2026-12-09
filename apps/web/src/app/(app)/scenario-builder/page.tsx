"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { Page } from "@/components/ui";
import { ScenarioStudio } from "@/components/scenario-chat";

function ScenarioBuilder() {
  const sp = useSearchParams();
  const eventId = Number(sp.get("event")) || undefined;
  const prompt = sp.get("q") || undefined;
  const autoRun = sp.get("run") === "1";
  return (
    <Page title="Scenario Builder"
      subtitle="Ask in plain words or start from an event. Claude drafts three scenarios; the grid load flow and the PyPSA market model compute the cost for Elia, overloads, prices and more. Model output, not Elia measurements.">
      <ScenarioStudio key={`${eventId ?? ""}|${prompt ?? ""}|${autoRun}`} eventId={eventId} prompt={prompt} autoRun={autoRun} />
    </Page>
  );
}

export default function ScenarioBuilderPage() {
  return <Suspense><ScenarioBuilder /></Suspense>;
}
