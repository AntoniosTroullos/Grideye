"use client";

// Opens the scenario of the link `/monitoring/live-grid-map?scenario=<runId>` (the button "View
// simulation in live map" of a scenario result) and starts it. It only sets the choice
// of the simulation context: the context loads the run with TanStack Query.
import { useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { z } from "zod";
import { useSimulation } from "./simulation-context";

const runIdSchema = z.uuid();

export function ScenarioFromUrl() {
  const runId = useSearchParams().get("scenario");
  const { selectScenario } = useSimulation();
  // Each link starts the scenario one time, also when the page comes back from the hidden state.
  const applied = useRef<string | null>(null);

  useEffect(() => {
    if (!runId || applied.current === runId || !runIdSchema.safeParse(runId).success) return;
    applied.current = runId;
    selectScenario(runId, true);
  }, [runId, selectScenario]);

  return null;
}
