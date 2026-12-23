// Parts of a calculated scenario that the dialogs of the scenario panel show: a fact row,
// the cost items with formula and source, and the ranked actions. Text to read, no stat tiles and no
// badges. Each item gives its facts as short named rows (formula and source; owner, time
// and reason), so the eye finds a fact without reading a run-on line. The page /operations/scenarios of
// T7.13 that showed the full result here is removed (user request, 2026-12-10).
import type { CostItem, RecommendedAction, ScenarioRunResponse } from "@grideye/engine-client";
import type { ReactNode } from "react";
import { formatEur, formatSigned } from "./scenario-text";

const LINK =
  "underline decoration-primary-border underline-offset-[3px] transition-colors duration-150 hover:text-primary hover:decoration-primary";

const COST_KIND: Record<CostItem["kind"], string> = {
  operating: "Operating cost",
  capex: "One-off capex",
  tariff: "Tariff effect",
};

/** One row of facts, as on an event: a short label, then the value. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="sm:grid sm:grid-cols-[9.5rem_minmax(0,1fr)] sm:gap-x-4">
      <dt className="text-[0.8125rem] leading-6 text-muted-foreground">{label}</dt>
      <dd className="text-sm leading-6 text-pretty text-foreground">{children}</dd>
    </div>
  );
}

/** The small named rows under a cost item or an action: `Formula`, `Source`, `Owner`, `When`. */
const DETAILS =
  "mt-1 grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-[0.8125rem] leading-5 [&_dt]:text-muted-foreground [&_dd]:text-pretty [&_dd]:text-foreground-soft";

export function CostItems({ items }: { items: CostItem[] }) {
  return (
    <ul className="divide-y">
      {items.map((item) => (
        <li key={`${item.kind}-${item.item}`} className="py-3 first:pt-0 last:pb-0">
          <div className="flex items-baseline justify-between gap-4 text-sm leading-6">
            <p className="min-w-0 font-medium text-pretty">{item.item}</p>
            <p className="shrink-0 tabular-nums">
              {item.unit === "EUR/MWh"
                ? `${formatSigned(item.value)} EUR/MWh`
                : formatEur(item.value)}
            </p>
          </div>
          <dl className={DETAILS}>
            <dt>Kind</dt>
            <dd>{COST_KIND[item.kind]}</dd>
            <dt>Formula</dt>
            {/* The engine writes "x" for a product: the multiplication sign reads better. */}
            <dd className="tabular-nums">{item.formula.replaceAll(" x ", " × ")}</dd>
            <dt>Source</dt>
            <dd>
              {item.url ? (
                <a href={item.url} target="_blank" rel="noopener noreferrer" className={LINK}>
                  {item.source}
                </a>
              ) : (
                item.source
              )}
            </dd>
          </dl>
        </li>
      ))}
    </ul>
  );
}

export function Actions({ result }: { result: ScenarioRunResponse }) {
  const { actions } = result;
  return (
    <div className="space-y-5">
      {actions.gated ? (
        <p className="text-sm leading-6 text-pretty">
          The event of this scenario is {actions.evidence_status ?? "not confirmed"}. The first
          action is to verify it. The other actions are to prepare, not to execute.
        </p>
      ) : null}
      <ol className="divide-y">
        {actions.actions.map((action: RecommendedAction) => (
          <li
            key={action.rank}
            className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-2 py-3.5 text-sm first:pt-0 last:pb-0"
          >
            <span className="leading-6 text-muted-foreground tabular-nums">{action.rank}.</span>
            <div>
              <p className="leading-6 text-pretty">{action.action}</p>
              <dl className={DETAILS}>
                <dt>Owner</dt>
                <dd>{action.owner}</dd>
                <dt>When</dt>
                <dd>{action.horizon_label}</dd>
                {action.eur_at_stake !== null ? (
                  <>
                    <dt>At stake</dt>
                    <dd>
                      {formatEur(action.eur_at_stake)} ({action.eur_basis})
                    </dd>
                  </>
                ) : null}
                {action.why.length > 0 ? (
                  <>
                    <dt>Why</dt>
                    <dd>{action.why.join(" ")}</dd>
                  </>
                ) : null}
              </dl>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
