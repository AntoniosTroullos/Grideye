"""Cost of a scenario for Elia (`elia-cost-v3`). Fixed rules: no LLM makes these numbers.

Port of the reference project's `scenarios/costs.py` (TASKS.md T5.7). Changes against it: the
caller sends the average Belgian load for the tariff effect (the reference read it from its
database), and since v3 the grid-loss purchases of a price shock use the hourly price change of
the market model over the duration of the scenario (v2: a rule-of-thumb price change over one
year, whatever duration the person gave).

Items, each with its formula, its inputs and its source:

* Redispatch: for each line that the scenario newly overloads, the MW above its typical rating
  x the hours of the scenario = energy to re-dispatch, at an average redispatch cost for each
  MWh. Until a Belgian value has a source, the rule uses the German average of 2025.
* Unserved energy: unserved MWh x the official value of lost load (Belgium only).
* Reinforcement (one-off capex): straight-line length of each newly overloaded line x the ACER
  unit cost for its voltage.
* Grid connection (one-off capex, large loads): one new GIS substation (0 to 5 bays) for each
  site, ACER median.
* Grid-loss purchases (price shocks): Elia buys about 500 GWh a year to offset the losses on
  its 26-70 kV grid, spread evenly here over the 8,760 hours of a year. For each hour of the
  scenario: the change of the Belgian day-ahead price in the market model (`zonal-pypsa-v2`) x
  the loss energy of one hour. The model solves at most one week; a longer scenario uses the
  average change of the solved hours for its other hours, and a note says so.
* Tariff effect: annuity of the one-off capex at the regulated return over the asset life,
  divided by the Belgian offtake of one year.

`elia_cost_eur` = redispatch + unserved energy + grid-loss purchases over the cost period. The
one-off capex is shown next to it and enters only through the tariff effect. Operating costs and
capital costs are never added together.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from engine.grid.dcflow import LoadFlowResult
from engine.grid.network import km, network
from engine.models import ILLUSTRATIVE_SCREENING_DEFAULT, SOURCE_REQUEST, Assumption
from engine.scenario import unit_costs

COST_VERSION = "elia-cost-v3"

LOSSES_MWH_YEAR = 500_000.0
LOSSES_SOURCE = (
    "Elia buys about 500 GWh a year to offset the losses on its 26-70 kV grid "
    "(Elia, 'Offsetting grid losses')"
)
LOSSES_URL = "https://elia.be/en/suppliers/supplier/energy-purchases/offsetting-grid-losses"
#: The loss energy of one hour: the yearly volume spread evenly (no hourly loss profile yet).
LOSSES_MWH_HOUR = LOSSES_MWH_YEAR / 8760

REDISPATCH_EUR_MWH = 3_071_000_000 / 30_319_000  # about 101 EUR/MWh
REDISPATCH_SOURCE = (
    "German congestion management 2025: EUR 3,071m for 30,319 GWh (Bundesnetzagentur, "
    "provisional). Used until a Belgian value has a source."
)
REDISPATCH_URL = (
    "https://www.renewable-energy-industry.com/news/world/article-7332-grid-congestion-"
    "management-2025-power-grid-stable-costs-slightly-up-amid-strong-renewable-expansion"
)
#: Regulated return and asset life of the tariff annuity (assumptions, shown with the result).
RETURN_RATE = 0.072
RETURN_SOURCE = (
    "About 7.2 %: the return on equity that CREG allows, as a proxy for the regulated return"
)
ASSET_LIFE_YEARS = 40
ACER = f"{unit_costs.ACER_SOURCE}. {unit_costs.CHECKED}"

CostKind = Literal["operating", "capex", "tariff"]


class CostItem(BaseModel):
    """One cost item with its formula and its source."""

    model_config = ConfigDict(extra="forbid")

    item: str
    kind: CostKind
    value: float
    unit: Literal["EUR", "EUR/MWh"] = "EUR"
    formula: str
    source: str
    url: str | None = None


class LossPriceChange(BaseModel):
    """The change of the Belgian day-ahead price in each solved hour of the market model."""

    model_config = ConfigDict(extra="forbid")

    hourly_eur_mwh: list[float]
    model: str


class CostResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    elia_cost_eur: float | None
    period_hours: float
    one_off_capex_eur: float | None
    tariff_eur_mwh: float | None
    breakdown: list[CostItem]
    notes: list[str]


def annuity(capex: float, rate: float = RETURN_RATE, years: int = ASSET_LIFE_YEARS) -> float:
    return capex * rate / (1 - (1 + rate) ** -years)


def compute(
    flow: LoadFlowResult | None,
    hours: float,
    *,
    connections: int = 0,
    loss_price: LossPriceChange | None = None,
    be_average_load_mw: float | None = None,
) -> CostResult:
    """`flow`: a load-flow result, or None when no load flow ran. `hours`: the duration of the
    scenario. `connections`: the number of new large-load sites. `loss_price`: the hourly change
    of the Belgian day-ahead price from the market model (price shocks). `be_average_load_mw`:
    the average stored Belgian load."""
    net = network()
    items: list[CostItem] = []
    notes: list[str] = []
    lines = flow.new_overloads if flow is not None else []

    redispatch_mwh = 0.0
    for ln in lines:
        loading = abs(ln.risk_loading_pct) / 100
        if loading <= 1:
            continue
        rating = abs(ln.risk_mw) / loading
        redispatch_mwh += (abs(ln.risk_mw) - rating) * hours
    if flow is not None:
        items.append(
            CostItem(
                item="Redispatch",
                kind="operating",
                value=round(redispatch_mwh * REDISPATCH_EUR_MWH),
                formula=(
                    f"{redispatch_mwh:,.0f} MWh above typical ratings ({len(lines)} newly "
                    f"overloaded lines x {hours:g} h) x {REDISPATCH_EUR_MWH:,.0f} EUR/MWh"
                ),
                source=REDISPATCH_SOURCE,
                url=REDISPATCH_URL,
            )
        )
        items.extend(
            CostItem(
                item=f"Unserved energy ({v.country})",
                kind="operating",
                value=v.eur,
                formula=f"{v.unserved_mwh:,.0f} MWh x {v.voll_eur_mwh:,.0f} EUR/MWh VoLL",
                source=v.source,
                url=v.url,
            )
            for v in flow.value_of_lost_load
        )

    capex: float | None = None
    if lines:
        capex, km_total = 0.0, 0.0
        for ln in lines:
            a, b = net.buses.get(ln.from_bus), net.buses.get(ln.to_bus)
            if a is None or b is None:
                continue
            length = km(a["lat"], a["lon"], b["lat"], b["lon"])
            km_total += length
            capex += unit_costs.line_cost_eur(length, ln.kv, 1)
        items.append(
            CostItem(
                item="Reinforcement (one-off capex)",
                kind="capex",
                value=round(capex),
                formula=(
                    f"{km_total:,.0f} km of newly overloaded lines (straight line) x the unit "
                    "cost for each km at their voltage (ACER median, 1 circuit)"
                ),
                source=ACER,
                url=unit_costs.ACER_TABLE,
            )
        )
        if any(set(ln.countries) - {"BE", "DE"} for ln in lines):
            notes.append(
                "The cost rules count each newly overloaded line of the model, also lines "
                "outside Belgium and Germany. The model has no operator cost for those lines."
            )

    if connections > 0:
        each = unit_costs.substation_cost_eur()
        conn = each * connections
        capex = (capex or 0.0) + conn
        items.append(
            CostItem(
                item="Grid connection (one-off capex)",
                kind="capex",
                value=round(conn),
                formula=(
                    f"{connections} site{'s' if connections > 1 else ''} x 1 new GIS substation "
                    f"(0-5 bays) x EUR {each / 1e6:,.1f}m (ACER median)"
                ),
                source=ACER,
                url=unit_costs.ACER_TABLE,
            )
        )

    if loss_price is not None and loss_price.hourly_eur_mwh:
        changes = loss_price.hourly_eur_mwh
        solved = len(changes)
        # Each hour of the scenario counts once; the last part hour counts for its share.
        in_model = sum(c * min(1.0, max(0.0, hours - i)) for i, c in enumerate(changes))
        after = max(0.0, hours - solved)
        average = sum(changes) / solved
        value = LOSSES_MWH_HOUR * (in_model + after * average)
        formula = (
            f"{LOSSES_MWH_HOUR:,.1f} MWh/h of grid losses ({LOSSES_MWH_YEAR / 1e3:,.0f} GWh/yr / "
            f"8,760 h) x the change of the Belgian day-ahead price in each hour of the market "
            f"model ({loss_price.model}), summed over {min(hours, solved):g} h"
        )
        if after > 0:
            formula += (
                f", + {after:,.0f} h after them x their average change {average:+.1f} EUR/MWh"
            )
            notes.append(
                f"The market model solves the first {solved} h of the scenario. For the other "
                f"{after:,.0f} h, the grid-loss cost uses the average price change of the solved "
                "hours."
            )
        items.append(
            CostItem(
                item="Grid-loss purchases (26-70 kV)",
                kind="operating",
                value=round(value),
                formula=formula,
                source=LOSSES_SOURCE,
                url=LOSSES_URL,
            )
        )

    tariff: float | None = None
    if capex:
        if be_average_load_mw:
            offtake = be_average_load_mw * 8760
            yearly = annuity(capex)
            tariff = yearly / offtake
            items.append(
                CostItem(
                    item="Tariff effect",
                    kind="tariff",
                    value=round(tariff, 3),
                    unit="EUR/MWh",
                    formula=(
                        f"annuity {yearly:,.0f} EUR/yr ({RETURN_RATE:.1%}, {ASSET_LIFE_YEARS} y) / "
                        f"{offtake / 1e6:,.1f} TWh (average stored Belgian load "
                        f"{be_average_load_mw:,.0f} MW x 8,760 h)"
                    ),
                    source=RETURN_SOURCE,
                )
            )
        else:
            notes.append("Tariff effect left out: the request has no average stored Belgian load.")
    operating = [i for i in items if i.kind == "operating"]
    total = sum(i.value for i in operating) if (flow is not None or operating) else None
    notes.append("Model estimate to compare scenarios. It is not a forecast of Elia's accounts.")
    return CostResult(
        elia_cost_eur=total,
        period_hours=hours,
        one_off_capex_eur=capex,
        tariff_eur_mwh=tariff,
        breakdown=items,
        notes=notes,
    )


def assumptions(result: CostResult, be_average_load_mw: float | None) -> list[Assumption]:
    """The input values of the cost items that a result contains."""
    used = {i.item.split(" (")[0] for i in result.breakdown}
    out: list[Assumption] = []
    if "Redispatch" in used:
        out.append(
            Assumption(
                name="redispatch_cost",
                value=round(REDISPATCH_EUR_MWH, 2),
                unit="EUR/MWh",
                source=REDISPATCH_SOURCE,
            )
        )
    if "Reinforcement" in used:
        for band in ("220", "380-400"):
            median, sample = unit_costs.ACER_2023_MEDIAN[("overhead_line", band, 1)]
            out.append(
                Assumption(
                    name=f"overhead_line_cost_{band.replace('-', '_')}_kv",
                    value=median,
                    unit=f"million EUR/km (median of {sample} assets)",
                    source=ACER,
                )
            )
    if "Grid connection" in used:
        median, sample = unit_costs.ACER_2023_MEDIAN[("substation_gis_new", "0-5 bays", 0)]
        out.append(
            Assumption(
                name="new_gis_substation_cost",
                value=median,
                unit=f"million EUR (median of {sample} assets)",
                source=ACER,
            )
        )
    if "Grid-loss purchases" in used:
        out.append(
            Assumption(
                name="grid_loss_purchases",
                value=LOSSES_MWH_YEAR,
                unit="MWh/year",
                source=LOSSES_SOURCE,
            )
        )
    if "Tariff effect" in used and be_average_load_mw:
        out.extend(
            [
                Assumption(
                    name="regulated_return", value=RETURN_RATE, unit="share", source=RETURN_SOURCE
                ),
                Assumption(
                    name="asset_life",
                    value=ASSET_LIFE_YEARS,
                    unit="years",
                    source=ILLUSTRATIVE_SCREENING_DEFAULT,
                ),
                Assumption(
                    name="be_average_load",
                    value=be_average_load_mw,
                    unit="MW",
                    source=SOURCE_REQUEST,
                ),
            ]
        )
    return out
