"""Tender and timeline scenarios for grid procurement (scenario-v1).

A scenario is a set of dials (material views, lead-time factor, tender markup, extra tender months, project delay).
The model never assigns probabilities: optional scenario weights are team inputs and are reported as such.

Timeline per project item, in months from today:

    T_order-by = T_need - LT_supplier - T_tender - T_transport - buffer
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import cost_model as cm

MODEL_VERSION = "scenario-v1"


@dataclass(frozen=True)
class Scenario:
    key: str
    label: str
    shocks_pct: dict[str, float] = field(default_factory=dict)  # material views, e.g. {"copper": 20}
    lead_time_factor: float = 1.0  # multiplies today's quoted supplier lead time
    tender_markup: float = 1.0  # award price / cost-v1 price (market multiplier M relative to today)
    extra_tender_months: float = 0.0  # failed tender / re-tender
    project_delay_months: float = 0.0  # permit appeals, grid-connection slippage
    reason: str = ""
    data_origin: str = "assumption"


SCENARIOS: dict[str, Scenario] = {s.key: s for s in [
    Scenario("base", "Base", reason="Today's prices and quoted lead times hold."),
    Scenario("tight_market", "Tight market", lead_time_factor=1.3, tender_markup=1.10,
             reason="Fewer bidders and fuller factories: lead time +30 %, award 10 % over should-cost (dials, assumption)."),
    Scenario("project_delay", "Project delay", project_delay_months=12,
             reason="Permit appeals push energisation 12 months (e.g. Ventilus, Boucle du Hainaut; dial, assumption)."),
    Scenario("failed_tender", "Failed tender", extra_tender_months=12, tender_markup=1.15,
             reason="No acceptable bid; re-tender adds 12 months and re-prices 15 % higher (cf. Princess Elisabeth HVDC, 2025; dials, assumption)."),
    Scenario("copper_spike", "Copper +20 %", shocks_pct={"copper": 20},
             reason="User view: copper +20 % over 12 months (data_origin user when set by a person)."),
]}


@dataclass(frozen=True)
class ProjectItem:
    product_key: str
    quantity: float


@dataclass(frozen=True)
class Project:
    key: str
    name: str
    tso: str
    need_month: str  # YYYY-MM the equipment must be on site
    items: tuple[ProjectItem, ...]
    hub: str  # stock location key
    delay_cost_eur_per_month: float
    delay_cost_source: str
    notes: str
    data_origin: str = "assumption"


# Illustrative demo projects. Dates and quantities are placeholders for the team to replace with Elia's own plan.
PROJECTS: dict[str, Project] = {p.key: p for p in [
    Project("ventilus", "Ventilus (380 kV, West Flanders)", "Elia Transmission Belgium", "2029-06",
            (ProjectItem("power_transformer_400mva", 2), ProjectItem("gis_bay_380kv", 6), ProjectItem("ohl_conductor_acsr_zebra", 1200),
             ProjectItem("ohl_tower_380kv_lattice", 200)),
            "antwerp_bruges", 1_000_000, "Placeholder; team to supply the cost of a month's delay (assumption)",
            "Permit granted 27/4/2026, appeals pending (benchmarks doc). Quantities illustrative."),
    Project("boucle_du_hainaut", "Boucle du Hainaut (380 kV, Hainaut)", "Elia Transmission Belgium", "2031-06",
            (ProjectItem("power_transformer_400mva", 2), ProjectItem("gis_bay_380kv", 6), ProjectItem("ohl_conductor_acsr_zebra", 1500),
             ProjectItem("ohl_tower_380kv_lattice", 250)),
            "belgium_spares", 1_000_000, "Placeholder; team to supply the cost of a month's delay (assumption)",
            "Delayed by permitting. Quantities illustrative."),
    Project("pei_hvac", "Princess Elisabeth Island, HVAC (2.1 GW)", "Elia Transmission Belgium", "2030-06",
            (ProjectItem("power_transformer_400mva", 4), ProjectItem("gis_bay_380kv", 8)),
            "ostend_zeebrugge", 30_000_000,
            "User market report (Dec 2026): 1-2 months' delay of a 2 GW offshore link is about USD 45-67m",
            "HVDC leg dropped in 2025 on converter prices; HVAC leg proceeds. Quantities illustrative."),
    Project("dc_connection", "Data-centre grid connection (150 kV)", "Elia Transmission Belgium", "2028-06",
            (ProjectItem("cable_150kv_al1600_land", 12), ProjectItem("power_transformer_400mva", 1), ProjectItem("gis_bay_380kv", 2)),
            "belgium_spares", 500_000, "Placeholder; lost connection revenue per month (assumption)",
            "Connection queue pain point. Illustrative."),
]}

# Candidate stock locations. Elia's own warehouses are not public: the team replaces these.
HUBS: dict[str, dict] = {
    "antwerp_bruges": {"label": "Port of Antwerp-Bruges", "serves": "ETB onshore projects, imports from Asia", "data_origin": "assumption"},
    "ostend_zeebrugge": {"label": "Ostend / Zeebrugge", "serves": "Princess Elisabeth Island and offshore spares", "data_origin": "assumption"},
    "belgium_spares": {"label": "Central Belgian spares depot (location to be supplied)", "serves": "Connection queue, standard 380/150 kV units", "data_origin": "assumption"},
    "north_germany": {"label": "Northern Germany (e.g. Rostock)", "serves": "50Hertz and Baltic offshore", "data_origin": "assumption"},
}

# Planning constants (assumption unless the team overrides them in the request).
TENDER_MONTHS = 9.0
TRANSPORT_MONTHS = 2.0
BUFFER_MONTHS = 3.0
STORAGE_EUR_PER_UNIT_MONTH = {
    "power_transformer_400mva": 5_000, "gis_bay_380kv": 1_000, "cable_220kv_cu2500_land": 500, "cable_150kv_al1600_land": 400,
    "cable_525kv_hvdc_cu2500_sub": 600, "ohl_conductor_acsr_zebra": 20, "ohl_tower_380kv_lattice": 100,
}


def lead_time(product_key: str, scenario: Scenario) -> float:
    p = cm.PRODUCTS[product_key]
    return (p.current_lead_time_months or p.lead_time_months) * scenario.lead_time_factor


def timeline(project: Project, item: ProjectItem, scenario: Scenario, now: str, *, tender_months: float = TENDER_MONTHS,
             transport_months: float = TRANSPORT_MONTHS, buffer_months: float = BUFFER_MONTHS) -> dict:
    """Months from ``now``: the planner's order-by date (base lead time, no delay) and this scenario's arrival and need."""
    from .forecast import months_between

    base = SCENARIOS["base"]
    need_base = months_between(now, project.need_month)
    need = need_base + scenario.project_delay_months
    lt_base, lt = lead_time(item.product_key, base), lead_time(item.product_key, scenario)
    tender = tender_months + scenario.extra_tender_months
    order_by = need_base - lt_base - tender_months - transport_months - buffer_months
    return {
        "need_in_months": need, "lead_time_months": round(lt, 1), "tender_months": tender,
        "order_by_in_months": round(order_by, 1),
        "arrival_if_wait": round(max(order_by, 0) + tender + lt + transport_months, 1),
        "arrival_if_now": round(tender + lt + transport_months, 1),
        "formula": f"T_order-by = need {need_base:g} - lead time {lt_base:g} - tender {tender_months:g} - transport {transport_months:g} - buffer {buffer_months:g}",
    }
