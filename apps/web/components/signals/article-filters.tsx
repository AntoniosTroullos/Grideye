"use client";

// The filter bar of the table of fetched items (/monitoring/signals). It is above the table and
// outside of it: a switch for the result of the noise filter, and selects for the rule, the language,
// the reliability tier and the source. The filters add up (AND). A filter that the next choice makes
// impossible is removed (a pass rule when the switch goes to "Skipped", a source of another tier).
import {
  type ArticleListResponse,
  LANGUAGES,
  PREFILTER_PASS_RULES,
  PREFILTER_SKIP_RULES,
  prefilterRuleSchema,
} from "@grideye/shared";
import { FilterSelect, FilterSwitch, type FilterSwitchOption } from "@/components/filter-controls";
import { SOURCE_TIER } from "@/components/source-tier";
import { Button } from "@/components/ui/button";
import { formatLanguage } from "@/lib/format";
import type { ArticleFilters } from "@/lib/queries/articles";
import { PREFILTER_RULE_LABELS } from "./prefilter";

type ResultView = NonNullable<ArticleFilters["result"]> | "all";

const RESULTS: FilterSwitchOption<ResultView>[] = [
  { value: "all", label: "All items", definition: "Every item that a source gave." },
  {
    value: "passed",
    label: "Passed",
    definition: "The items that the noise filter let go on to the events.",
  },
  {
    value: "skipped",
    label: "Skipped",
    definition: "The items that the noise filter stopped.",
  },
];

const TIERS = [1, 2, 3] as const;

const tierLabel = (tier: number) => `Tier ${tier}: ${SOURCE_TIER[tier]?.label ?? "unknown"}`;

/** EN, NL, FR and DE first (the order of CLAUDE.md), then the other languages by code. */
function orderLanguages(codes: string[]): string[] {
  const rank = (code: string) => {
    const index = (LANGUAGES as readonly string[]).indexOf(code);
    return index === -1 ? LANGUAGES.length : index;
  };
  return [...codes].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

const isPassRule = (rule: string) => (PREFILTER_PASS_RULES as readonly string[]).includes(rule);

export const hasArticleFilters = (filters: ArticleFilters) =>
  Boolean(filters.result || filters.rule || filters.language || filters.sourceId || filters.tier);

export function ArticleFilterBar({
  filters,
  options,
  onChange,
}: {
  filters: ArticleFilters;
  options: ArticleListResponse["options"];
  onChange: (filters: ArticleFilters) => void;
}) {
  const active = hasArticleFilters(filters);
  const sourceTier = (id: string | undefined) =>
    options.sources.find((option) => option.id === id)?.tier;
  const sources = filters.tier
    ? options.sources.filter((option) => option.tier === filters.tier)
    : options.sources;

  return (
    <form
      className="mt-6 flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:gap-2"
      aria-label="Filters of the table"
      onSubmit={(submit) => submit.preventDefault()}
    >
      <FilterSwitch
        name="result"
        label="Result of the noise filter"
        options={RESULTS}
        value={filters.result ?? "all"}
        onChange={(value) => {
          const result = value === "all" ? undefined : value;
          // A rule of the other result gives no item: remove it.
          const keepsRule =
            !filters.rule || !result || isPassRule(filters.rule) === (result === "passed");
          onChange({ ...filters, result, rule: keepsRule ? filters.rule : undefined });
        }}
      />

      {/* On a phone the selects are a grid of two columns below the switch. */}
      <div className="grid grid-cols-2 gap-2 sm:contents">
        <FilterSelect
          label="Rule of the noise filter"
          value={filters.rule ?? ""}
          onChange={(value) => {
            const rule = prefilterRuleSchema.safeParse(value);
            onChange({ ...filters, rule: rule.success ? rule.data : undefined });
          }}
        >
          <option value="">Any rule</option>
          {filters.result !== "skipped" ? (
            <optgroup label="Passed">
              {PREFILTER_PASS_RULES.map((rule) => (
                <option key={rule} value={rule}>
                  {PREFILTER_RULE_LABELS[rule]}
                </option>
              ))}
            </optgroup>
          ) : null}
          {filters.result !== "passed" ? (
            <optgroup label="Skipped">
              {PREFILTER_SKIP_RULES.map((rule) => (
                <option key={rule} value={rule}>
                  {PREFILTER_RULE_LABELS[rule]}
                </option>
              ))}
            </optgroup>
          ) : null}
        </FilterSelect>

        <FilterSelect
          label="Language"
          value={filters.language ?? ""}
          onChange={(value) => onChange({ ...filters, language: value || undefined })}
        >
          <option value="">All languages</option>
          {orderLanguages(options.languages).map((code) => (
            <option key={code} value={code}>
              {formatLanguage(code)}
            </option>
          ))}
        </FilterSelect>

        <FilterSelect
          label="Reliability tier of the source"
          value={filters.tier ? String(filters.tier) : ""}
          onChange={(value) => {
            const tier = value ? Number(value) : undefined;
            // A source of another tier gives no item: remove it.
            const keepsSource = !tier || !filters.sourceId || sourceTier(filters.sourceId) === tier;
            onChange({ ...filters, tier, sourceId: keepsSource ? filters.sourceId : undefined });
          }}
        >
          <option value="">Any tier</option>
          {TIERS.map((tier) => (
            <option key={tier} value={tier}>
              {tierLabel(tier)}
            </option>
          ))}
        </FilterSelect>

        <FilterSelect
          label="Source"
          value={filters.sourceId ?? ""}
          onChange={(value) => onChange({ ...filters, sourceId: value || undefined })}
        >
          <option value="">All sources</option>
          {TIERS.map((tier) => {
            const group = sources.filter((option) => option.tier === tier);
            return group.length > 0 ? (
              <optgroup key={tier} label={tierLabel(tier)}>
                {group.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.name}
                  </option>
                ))}
              </optgroup>
            ) : null;
          })}
        </FilterSelect>
      </div>

      {active ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="self-start sm:self-auto"
          onClick={() => onChange({})}
        >
          Clear
        </Button>
      ) : null}
    </form>
  );
}
