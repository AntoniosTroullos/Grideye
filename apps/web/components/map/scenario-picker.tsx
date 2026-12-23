"use client";

// The scenario picker of the live map: a searchable list of the calculated scenarios
// (the engine runs of the Scenario Builder, /operations/scenarios), the newest first. It lists only the
// runs that the map can draw (user request, 2026-12-10). The search reads the name and the line under it.
import type { MapScenarioItem } from "@grideye/shared";
import { useQueryClient } from "@tanstack/react-query";
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxItem,
  ComboboxList,
  ComboboxSearch,
  ComboboxTrigger,
  ComboboxValue,
} from "@/components/ui/combobox";
import { queryKeys } from "@/lib/queries/keys";

interface ScenarioOption {
  value: string;
  label: string;
  detail: string;
}

const when = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

function toOption(item: MapScenarioItem): ScenarioOption {
  const time = item.finishedAt ? ` · ${when.format(new Date(item.finishedAt))} UTC` : "";
  return {
    value: item.runId,
    label: item.title,
    detail: `${item.typeLabel}${time}`,
  };
}

function matches(option: ScenarioOption, query: string): boolean {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const text = `${option.label} ${option.detail}`.toLowerCase();
  return words.every((word) => text.includes(word));
}

export function ScenarioPicker({
  scenarios,
  status,
  value,
  current,
  onSelect,
}: {
  scenarios: MapScenarioItem[];
  status: "pending" | "error" | "success";
  /** The run id of the chosen scenario. */
  value: string | null;
  /** The chosen scenario, for a run that is older than the runs of the list. */
  current: { id: string; title: string; typeLabel: string } | null;
  onSelect: (runId: string) => void;
}) {
  const queryClient = useQueryClient();
  const options = scenarios.map(toOption);
  if (current && !options.some((option) => option.value === current.id)) {
    options.push({
      value: current.id,
      label: current.title,
      detail: current.typeLabel,
    });
  }
  const selected = options.find((option) => option.value === value) ?? null;

  const placeholder =
    status === "pending"
      ? "Loading scenarios…"
      : status === "error"
        ? "The scenarios did not load"
        : "No scenario yet";

  return (
    <div className="flex items-center gap-1">
      <Combobox
        items={options}
        value={selected}
        onValueChange={(option) => {
          if (option) onSelect(option.value);
        }}
        isItemEqualToValue={(a, b) => a.value === b.value}
        filter={matches}
        disabled={options.length === 0}
      >
        <ComboboxTrigger
          aria-label="Scenario on the map"
          className="h-7 w-60 max-w-[60vw] rounded-md py-1 text-[11.5px] font-semibold max-sm:w-44"
        >
          <ComboboxValue placeholder={placeholder} />
        </ComboboxTrigger>
        <ComboboxContent aria-label="Scenarios" className="w-[24rem] max-w-[calc(100vw-1.5rem)]">
          <ComboboxSearch placeholder="Search scenarios" aria-label="Search scenarios" />
          <ComboboxEmpty>No scenario matches.</ComboboxEmpty>
          <ComboboxList>
            {(option: ScenarioOption) => (
              <ComboboxItem key={option.value} value={option}>
                <span className="flex min-w-0 flex-col">
                  <span className="truncate">{option.label}</span>
                  <span className="truncate text-xs text-muted-foreground">{option.detail}</span>
                </span>
              </ComboboxItem>
            )}
          </ComboboxList>
        </ComboboxContent>
      </Combobox>
      {status === "error" ? (
        <button
          type="button"
          onClick={() =>
            void queryClient.invalidateQueries({ queryKey: queryKeys.scenarios.mapList() })
          }
          className="cursor-pointer rounded-md px-1.5 py-1 text-[11px] font-medium text-primary hover:bg-primary-subtle"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}
