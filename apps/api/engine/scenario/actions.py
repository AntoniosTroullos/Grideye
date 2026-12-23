"""Recommended actions for a scenario result (`actions-v2`). Fixed rules: no LLM selects or
ranks them.

Port of the reference project's `scenarios/actions.py` (TASKS.md T5.7). v2: the grid-loss action
of a price shock is for the period of the shock, not for "the coming year", because the cost
is for the duration that the person gave (`elia-cost-v3`).

Each action says what to do, which team owns it, how soon, why (the engine numbers that started
it) and the euros at stake. Euros are only copied from the `elia-cost-v3` breakdown of the same
result. An action with no engine value shows none and says so.

Rules, in this order:

1. Evidence gate. When the event that started the scenario is `unverified` or `disputed`, the
   first action is to verify it. Each other action is `conditional` (prepare, do not execute).
2. Type rules. Each scenario type has rules that start on engine outputs (unserved energy, new
   overloads, a generation trip above the reference incident, one-off capex, a legal stage).
3. Threat context. A security event or a weather event adds an action to protect the asset.
4. Ranking. Actions that are due now come first, then the largest euros at stake. At most
   `MAX_ACTIONS` remain after the evidence gate. When no rule starts, one "monitor" action
   says why no other action is necessary.

Changes against the reference:
* The threat context reads the taxonomy-v1 categories of the GRIDEYE event. The reference
  searched the event type and the title for parts of words (for example "ice" in "price").
* The Natura 2000 rule for a new load is not here: the engine has no land data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict

from engine.delay import EvidenceStatus
from engine.grid.dcflow import GenerationTrip
from engine.scenario.context import EventContext
from engine.scenario.costs import CostItem
from engine.scenario.spec import ScenarioSpec

ACTIONS_VERSION = "actions-v2"
MAX_ACTIONS = 3

Horizon = Literal["now", "24h", "weeks", "months"]
ActionKind = Literal["operate", "plan", "verify", "monitor"]
HORIZON_ORDER: dict[Horizon, int] = {"now": 0, "24h": 1, "weeks": 2, "months": 3}
HORIZON_LABELS: dict[Horizon, str] = {
    "now": "Now (within the hour)",
    "24h": "Within 24 h",
    "weeks": "Within weeks",
    "months": "Within months",
}
SECURITY_CATEGORIES = ("sabotage_physical", "cyber_hybrid")
WEATHER_CATEGORIES = ("weather_climate",)
WEAK_EVIDENCE: tuple[EvidenceStatus, ...] = ("unverified", "disputed")
NO_FIGURE = "No engine value for this action."

DEFINITION = (
    "Ranked actions from fixed rules (actions-v2) on the engine outputs of this scenario. Euros "
    "at stake are copied from the elia-cost-v3 breakdown. An action without an engine value "
    "shows none. Screening advice from a model, not an operating instruction."
)


class RecommendedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    action: str
    owner: str
    horizon: Horizon
    horizon_label: str
    why: list[str]
    kind: ActionKind
    conditional: bool
    eur_at_stake: float | None
    eur_basis: str


class ScenarioActions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_version: str = ACTIONS_VERSION
    definition: str = DEFINITION
    evidence_status: EvidenceStatus | None
    gated: bool
    actions: list[RecommendedAction]
    eur_at_stake_total: float | None


@dataclass(frozen=True)
class OverloadName:
    """What an action text needs of an overloaded line."""

    name: str
    kv: int | None
    loading_pct: float


@dataclass(frozen=True)
class ActionInputs:
    """The engine outputs that the rules read."""

    breakdown: list[CostItem]
    overloads: list[OverloadName]
    unserved_mwh: float
    trip: GenerationTrip | None


@dataclass
class _Act:
    action: str
    owner: str
    horizon: Horizon
    why: list[str]
    eur: float | None = None
    basis: str | None = None
    kind: ActionKind = "operate"
    conditional: bool = field(default=False)


def _eur(inputs: ActionInputs, prefix: str) -> tuple[float | None, str | None]:
    for item in inputs.breakdown:
        if item.item.startswith(prefix) and item.value:
            return float(item.value), f"{item.item}: {item.formula}"
    return None, None


def _names(rows: list[OverloadName], n: int = 2) -> str:
    out = [f"{r.name} ({r.kv} kV, {r.loading_pct:.0f}%)" for r in rows[:n]]
    more = f" and {len(rows) - n} more" if len(rows) > n else ""
    return ", ".join(out) + more


def _lines(count: int) -> str:
    return f"{count} line{'s' if count != 1 else ''} newly above typical rating"


def _outage(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    acts: list[_Act] = []
    over = inputs.overloads
    if inputs.unserved_mwh > 0:
        acts.append(
            _Act(
                "Prepare restoration and load relief for the cut-off area; alert the "
                "distribution operators concerned.",
                "National Control Centre",
                "now",
                [f"{inputs.unserved_mwh:,.0f} MWh of load is cut off in the model"],
                *_eur(inputs, "Unserved energy"),
            )
        )
    if over:
        acts.append(
            _Act(
                f"Pre-arrange redispatch or a topology change to relieve {_names(over)}.",
                "National Control Centre",
                "now",
                [_lines(len(over))],
                *_eur(inputs, "Redispatch"),
            )
        )
    if inputs.trip is not None and inputs.trip.exceeds_reference_incident:
        acts.append(
            _Act(
                "Raise the loss with ENTSO-E Regional Group Continental Europe and review the "
                "frequency-reserve sizing for this event type.",
                "System Operations",
                "24h",
                [inputs.trip.reason],
            )
        )
    asset_out = spec.type == "outage" and spec.params.disruption in (
        "line_outage",
        "substation_outage",
        "line_derate",
    )
    if asset_out and (over or inputs.unserved_mwh > 0):
        acts.append(
            _Act(
                "Check spare parts and repair crew availability for the affected asset and "
                "agree a return-to-service date.",
                "Asset Management",
                "24h",
                ["The outage changes flows; its duration drives the cost"],
            )
        )
    return acts


def _large_load(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    acts: list[_Act] = []
    over = inputs.overloads
    if over:
        acts.append(
            _Act(
                "Flag reinforcement in the connection study and offer a flexible (curtailable) "
                f"connection until it is built; lines: {_names(over)}.",
                "Grid Development",
                "weeks",
                [_lines(len(over))],
                *_eur(inputs, "Reinforcement"),
                kind="plan",
            )
        )
    eur, basis = _eur(inputs, "Grid connection")
    if eur:
        acts.append(
            _Act(
                "Reserve substation bays and start the connection agreement for the new site(s).",
                "Customer Connections",
                "weeks",
                ["New GIS substation for each site"],
                eur,
                basis,
                kind="plan",
            )
        )
    return acts


def _price_policy(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    acts: list[_Act] = []
    eur, basis = _eur(inputs, "Grid-loss purchases")
    if eur:
        acts.append(
            _Act(
                "Review the hedge on grid-loss energy purchases for the period of the price shock.",
                "Energy Procurement",
                "weeks",
                [
                    "Day-ahead price change of the market model applied to the grid-loss "
                    "purchases (about 500 GWh/yr) over the duration of the scenario"
                ],
                eur,
                basis,
                kind="plan",
            )
        )
    stage = spec.params.legal_stage if spec.type == "price_policy" else None
    if stage in ("draft_proposal", "consultation"):
        acts.append(
            _Act(
                "Prepare Elia's consultation response before the deadline.",
                "Regulatory Affairs",
                "weeks",
                [f"Legal stage: {stage.replace('_', ' ')} (not yet adopted)"],
                kind="plan",
            )
        )
    elif stage in ("adopted", "in_force"):
        acts.append(
            _Act(
                "Update tariff and investment-plan assumptions to the adopted rule.",
                "Regulatory Affairs",
                "months",
                [f"Legal stage: {stage.replace('_', ' ')}"],
                kind="plan",
            )
        )
    return acts


def _project_delay(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    years = spec.params.delay_years if spec.type == "project_delay" else 0.0
    return [
        _Act(
            "Escalate to the project steering committee with a recovery plan and a revised "
            "milestone date.",
            "Project Management",
            "24h",
            [f"Modelled delay of {years:g} year{'s' if years != 1 else ''}"],
            kind="plan",
        ),
        _Act(
            "Prepare the legal response to the appeal or suspension and check the "
            "protected-species file.",
            "Permitting & Legal",
            "weeks",
            ["Permit and court risk drives the delay"],
            kind="plan",
        ),
        _Act(
            "Meet the municipalities and residents' groups concerned before the next decision "
            "date.",
            "Stakeholder Management",
            "weeks",
            ["Local opposition raises appeal risk"],
            kind="plan",
        ),
    ]


def _winter(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    return [
        *_outage(spec, inputs),
        _Act(
            "Check adequacy margins with neighbouring TSOs and prepare the strategic-reserve "
            "call procedure.",
            "System Operations",
            "weeks",
            ["Winter stress case: high demand, low wind, units out"],
            kind="plan",
        ),
    ]


def _solar(spec: ScenarioSpec, inputs: ActionInputs) -> list[_Act]:
    return [
        *_outage(spec, inputs),
        _Act(
            "Prepare curtailment and export instructions for midday hours with negative prices.",
            "National Control Centre",
            "24h",
            ["High solar output against low demand"],
        ),
    ]


_RULES = {
    "outage": _outage,
    "large_load": _large_load,
    "price_policy": _price_policy,
    "project_delay": _project_delay,
    "winter_stress": _winter,
    "solar_surplus": _solar,
}


def recommend(
    spec: ScenarioSpec, inputs: ActionInputs, event: EventContext | None = None
) -> ScenarioActions:
    """Ranked actions for one scenario result. `event`: the event that started the scenario."""
    acts = _RULES[spec.type](spec, inputs)
    categories = set(event.categories) if event is not None else set()
    if categories & set(SECURITY_CATEGORIES):
        acts.append(
            _Act(
                "Raise physical security at the asset and at similar sites nearby; share the "
                "incident with the authorities.",
                "Corporate Security",
                "now",
                ["The event that started the scenario is a security incident"],
            )
        )
    elif categories & set(WEATHER_CATEGORIES):
        acts.append(
            _Act(
                "Pre-position repair crews and spares near the exposed assets for the weather "
                "window.",
                "Asset Management",
                "24h",
                ["The event that started the scenario is a weather hazard"],
            )
        )
    acts.sort(key=lambda a: (HORIZON_ORDER[a.horizon], -(a.eur or 0.0)))
    acts = acts[:MAX_ACTIONS]
    if not acts:
        acts = [
            _Act(
                "Keep watching: no modelled overload, cut-off load or cost for this case.",
                "Risk Analyst",
                "weeks",
                ["No rule started on the engine outputs"],
                kind="monitor",
            )
        ]
    status = event.evidence_status if event is not None else None
    gated = status in WEAK_EVIDENCE
    if gated and status is not None:
        for a in acts:
            a.conditional = True
            a.action = "Prepare (do not execute yet): " + a.action[0].lower() + a.action[1:]
        acts.insert(
            0,
            _Act(
                f"Verify the event first: it is {status.upper()}. Get a second independent "
                "source or a field check from the asset owner.",
                "Corporate Security",
                "now",
                [f"Evidence status: {status}"],
                kind="verify",
            ),
        )
    total = sum(a.eur or 0.0 for a in acts)
    return ScenarioActions(
        evidence_status=status,
        gated=gated,
        actions=[
            RecommendedAction(
                rank=rank,
                action=a.action,
                owner=a.owner,
                horizon=a.horizon,
                horizon_label=HORIZON_LABELS[a.horizon],
                why=a.why,
                kind=a.kind,
                conditional=a.conditional,
                eur_at_stake=round(a.eur) if a.eur is not None else None,
                eur_basis=a.basis or NO_FIGURE,
            )
            for rank, a in enumerate(acts, 1)
        ],
        eur_at_stake_total=total or None,
    )
