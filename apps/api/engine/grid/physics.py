"""Physical rules of the load flow `dcflow-gridkit-v6`: market response, load cap, backfeed,
seasonal ratings and frequency after a loss of infeed.

Port of the rules of the GridEye API grid model (`apps/api/app/risk/redispatch.py`,
`redispatch-v2`, and `apps/api/app/risk/dynamics.py`, `freq-timeline-v1`) to the GridKit model
of this engine. The values are typical public values or illustrative screening defaults; each
one is listed with its source in the assumptions of a run. Model output, never Elia data.
"""

from __future__ import annotations

import numpy as np

from engine.grid.network import FloatArray

PHYSICS_VERSION = "grid-physics-v1"

# --- Market response (merit-order-response-v2) -------------------------------------------------

MERIT_ORDER_VERSION = "merit-order-response-v3"
#: Short-run marginal cost by WRI fuel (EUR/MWh), for the order in which units with free capacity
#: replace a lost output. Typical 2025-2026 values (fuel + CO2 at about 75 EUR/t); only the order
#: matters here, not the level.
MARGINAL_COST_EUR_MWH: dict[str, float] = {
    #: v3 (engine-0.11.0): a battery has no fuel cost and is the fastest reserve, so it answers
    #: first; its stored energy limits its mean output over the scenario (dcflow `_dispatch`).
    "Battery": 0.0,
    "Nuclear": 10.0,
    "Hydro": 15.0,
    "Waste": 20.0,
    "Biomass": 55.0,
    "Coal": 65.0,
    "Cogeneration": 75.0,
    "Gas": 85.0,
    "Other": 100.0,
    "Oil": 160.0,
}
#: v2 (user decision, 2026-12-10): the upper limit of the output of a unit is its nominal power.
#: v1 had 90 % of a capacity that the fleet calibration could multiply, and it raised every
#: running unit above its limit when no unit had free capacity.
MERIT_ORDER_SOURCE = (
    "Typical short-run marginal costs by fuel (fuel and CO2 at about 75 EUR/t); illustrative "
    "screening default. Units of the same country with free capacity replace a lost output, "
    "cheapest first, each up to its nominal power; what they cannot cover comes from neighbours, "
    "pro rata to their free capacity; what no unit can cover is load that is not supplied. "
    "Batteries answer first, each up to its stored energy / the hours of the scenario (v3)."
)

# --- Load cap (load-cap-v2) --------------------------------------------------------------------

#: v2 (engine-0.12.0): the units that the plant list does not name follow the load after the cap.
LOAD_CAP_VERSION = "load-cap-v2"
#: A substation cannot take more load than this share of the summed ratings of its branches
#: (the N-1 margin that planners keep). Load above it moves to the other substations of its
#: country, pro rata to their shares.
LOAD_CAP_SHARE = 0.7

# --- Backfeed (backfeed-v1) --------------------------------------------------------------------

BACKFEED_VERSION = "backfeed-v1"
#: Distance within which the 150/70 kV (Elia) or 110 kV (50Hertz) networks can carry the load of
#: a lost substation to another substation of the model.
BACKFEED_KM = 30.0
#: Extra load that a live substation can take through the sub-transmission network, as a share of
#: its own load (illustrative screening default).
BACKFEED_SHARE = 0.5

# --- Seasonal rating (seasonal-rating-v1) ------------------------------------------------------

SEASONAL_RATING_VERSION = "seasonal-rating-v1"
#: Overhead lines carry more current in cold air. Winter rating factor (November to March) against
#: the typical rating of the voltage level (CIGRE TB 601 / ENTSO-E seasonal ratings: 5-15 %).
WINTER_RATING_FACTOR = 1.10

# --- Materiality of a new overload (materiality-v1) --------------------------------------------

MATERIALITY_VERSION = "materiality-v1"
#: A line counts as newly overloaded only when it is at or above this loading in the risk case...
NEW_OVERLOAD_MIN_PCT = 105.0
#: ...its loading rises by at least this many percentage points...
NEW_OVERLOAD_MIN_RISE_PTS = 5.0
#: ...and its flow by at least this many MW. Lines at 99.9 % -> 100.1 % are artefacts of the
#: stylised base case, not findings.
NEW_OVERLOAD_MIN_DELTA_MW = 10.0

# --- Frequency after a loss of infeed (freq-timeline-v1) ---------------------------------------

FREQUENCY_VERSION = "freq-timeline-v1"
F0 = 50.0
#: Inertia constant H (s, on rated MVA) by WRI fuel (Kundur 1994, table 3.2; ENTSO-E "Future
#: system inertia" 2017). Converter-connected wind, solar and storage give no synchronous inertia.
INERTIA_H_S: dict[str, float] = {
    "Nuclear": 6.0,
    "Coal": 5.0,
    "Gas": 4.5,
    "Cogeneration": 4.5,
    "Oil": 4.0,
    "Biomass": 4.0,
    "Waste": 4.0,
    "Hydro": 3.0,
    "Other": 3.0,
}
ONLINE_LOADING = 0.85
#: Continental Europe load used to scale the modelled countries to the whole synchronous area.
CE_LOAD_MW = 330_000.0
FCR_MW = 3000.0
FCR_FULL_HZ = 0.2
FCR_TAU_S = 10.0
LOAD_SELF_REG_PER_HZ = 0.01
AFRR_DELAY_S = 30.0
AFRR_FAT_S = 300.0
#: Under-frequency load shedding starts at 49.0 Hz in CE (Commission Regulation (EU) 2017/2196).
UFLS_HZ = 49.0
FREQUENCY_SOURCE = (
    "One aggregated machine for Continental Europe: 2HS/f0 d(df)/dt = FCR + aFRR - loss - D df. "
    "H by fuel (Kundur; ENTSO-E Future System Inertia 2017), FCR 3,000 MW at 200 mHz with a 10 s "
    "lag (SOGL), aFRR over 5 min after 30 s, load self-regulation 1 %/Hz, CE load 330 GW."
)


def kinetic_energy_mws(fuels: list[str], output_mw: FloatArray) -> float:
    """Kinetic energy (MWs) of the synchronous units online: sum of H x rating online."""
    h = np.array([INERTIA_H_S.get(f, 0.0) for f in fuels], dtype=np.float64)
    return float((h * np.maximum(output_mw, 0.0) / ONLINE_LOADING).sum())


def _simulate(
    loss_mw: float, ek_model_mws: float, model_load_mw: float, horizon_s: float
) -> tuple[float, list[tuple[float, float]]]:
    """Frequency deviation (Hz) every 0.1 s up to `horizon_s`. It returns the scaled kinetic
    energy of Continental Europe and the series (time s, deviation Hz)."""
    ek = max(ek_model_mws * CE_LOAD_MW / max(model_load_mw, 1.0), 1.0)
    d = LOAD_SELF_REG_PER_HZ * CE_LOAD_MW
    dt = 0.1
    n = round(horizon_s / dt) + 1
    df = fcr = 0.0
    out = [(0.0, 0.0)]
    for i in range(1, n):
        t = i * dt
        target = float(np.clip(-df / FCR_FULL_HZ * FCR_MW, -FCR_MW, FCR_MW))
        fcr += (target - fcr) * dt / FCR_TAU_S
        afrr = loss_mw * min(1.0, max(0.0, (t - AFRR_DELAY_S) / AFRR_FAT_S))
        df += (fcr + afrr - loss_mw - d * df) * F0 / (2.0 * ek) * dt
        out.append((round(t, 1), df))
    return ek, out


def frequency(loss_mw: float, ek_model_mws: float, model_load_mw: float) -> dict[str, float]:
    """Nadir, its time and the initial RoCoF after a sudden loss of `loss_mw` (positive = infeed
    lost). Solved every 0.1 s for 120 s, which covers the nadir of any CE incident."""
    ek, series = _simulate(loss_mw, ek_model_mws, model_load_mw, 120.0)
    nadir_t, nadir = min(series, key=lambda p: p[1])
    return {
        "nadir_hz": F0 + nadir,
        "nadir_at_s": nadir_t if nadir < 0 else 0.0,
        "rocof_hz_s": -loss_mw * F0 / (2.0 * ek),
        "system_inertia_h_s": ek / CE_LOAD_MW,
    }


#: Times (s) of the frequency timeline: dense in the first minute (inertia and FCR), then every
#: 30 s up to 15 minutes (aFRR has replaced the loss after 5.5 min).
TIMELINE_S: tuple[float, ...] = (0, 1, 2, 3, 5, 7, 10, 15, 20, 30, 45, 60, *range(90, 901, 30))


def frequency_timeline(
    loss_mw: float, ek_model_mws: float, model_load_mw: float
) -> list[tuple[float, float]]:
    """(time s, frequency Hz) at TIMELINE_S after a sudden loss of `loss_mw`, for 15 minutes."""
    _, series = _simulate(loss_mw, ek_model_mws, model_load_mw, 900.0)
    at = dict(series)
    return [(float(t), round(F0 + at[round(float(t), 1)], 4)) for t in TIMELINE_S]


# --- Grid risk outputs (grid-risk-v1) ----------------------------------------------------------

GRID_RISK_VERSION = "grid-risk-v1"
#: A line at or above this loading in the risk case leaves no room for the next contingency
#: (the planning margin of load-cap-v1): the N-1 watch list.
N1_WATCH_PCT = 70.0
#: A line joins the watch list as new only when its loading rises by at least this many points.
N1_WATCH_MIN_RISE_PTS = 5.0
N1_SOURCE = (
    "Proxy of the N-1 criterion: lines at 70 % or more of their rating in the risk case cannot "
    "take the flow of a parallel line that trips (load-cap-v1 margin). Not a full N-1 contingency "
    "analysis; illustrative screening default."
)

#: The control areas of the TSOs. 50Hertz covers Berlin, Brandenburg, Hamburg,
#: Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt and Thuringia: east of about 10.5 deg E and
#: north of about 50.2 deg N, plus Hamburg.
TSO_BY_COUNTRY = {
    "BE": "Elia",
    "NL": "TenneT NL",
    "FR": "RTE",
    "LU": "Creos",
    "AT": "APG",
    "CH": "Swissgrid",
    "CZ": "CEPS",
    "PL": "PSE",
    "DK": "Energinet",
}
TSO_AREA_SOURCE = (
    "Control areas: Elia (Belgium); 50Hertz = Berlin, Brandenburg, Hamburg, "
    "Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt, Thuringia (approximated by a bounding rule); "
    "the rest of Germany = TenneT DE, Amprion and TransnetBW together."
)


def tso_of(country: str | None, lat: float, lon: float) -> str:
    """The TSO whose control area holds a point of the given country."""
    if country == "DE":
        hamburg = abs(lat - 53.55) < 0.25 and abs(lon - 10.0) < 0.4
        return "50Hertz" if hamburg or (lon >= 10.5 and lat >= 50.2) else "Other German TSOs"
    return TSO_BY_COUNTRY.get(country or "", f"Other ({country or '?'})")


#: Average German redispatch cost 2024 (BNetzA/SMARD: EUR 3.071 bn for 30.3 TWh), the cost basis of
#: elia-cost-v3; used for each TSO, because Elia and 50Hertz publish no per-MWh value.
REDISPATCH_EUR_MWH = 3_071_000_000 / 30_319_000

# --- Interconnector outage (interconnector-outage-v1) -------------------------------------------

INTERCONNECTOR_VERSION = "interconnector-outage-v1"
#: HVDC links of the Elia Group area and their landing points. GridKit has no HVDC, so a link
#: outage is a loss of import at its landing substation. Links to Great Britain connect another
#: synchronous area, so their loss is also a loss of infeed for the frequency of Continental Europe.
#: Key -> (name, landing country, landing lat, lon, far country, far lat, far lon or None when the
#: far end is outside the model, capacity MW).
HVDC_LINKS: dict[str, tuple[str, str, float, float, str, float | None, float | None, float]] = {
    "BE-GB": ("Nemo Link (BE-GB HVDC)", "BE", 51.32, 3.21, "GB", None, None, 1000.0),
    "BE-DE": ("ALEGrO (BE-DE HVDC)", "BE", 50.67, 5.57, "DE", 50.86, 6.43, 1000.0),
    "NL-GB": ("BritNed (NL-GB HVDC)", "NL", 51.96, 4.03, "GB", None, None, 1000.0),
    "FR-GB": ("IFA, IFA2 and ElecLink (FR-GB HVDC)", "FR", 50.90, 1.80, "GB", None, None, 4000.0),
}
#: AC borders: every cross-border line between the two countries is opened.
AC_BORDERS: dict[str, tuple[str, str, str]] = {
    "BE-NL": ("Belgium-Netherlands AC border", "BE", "NL"),
    "BE-FR": ("Belgium-France AC border", "BE", "FR"),
    "BE-LU": ("Belgium-Luxembourg AC border", "BE", "LU"),
    "DE-NL": ("Germany-Netherlands AC border", "DE", "NL"),
    "DE-FR": ("Germany-France AC border", "DE", "FR"),
    "DE-PL": ("Germany-Poland AC border", "DE", "PL"),
    "DE-CZ": ("Germany-Czech Republic AC border", "DE", "CZ"),
}
INTERCONNECTOR_ALIASES = {
    "nemo": "BE-GB",
    "nemo link": "BE-GB",
    "alegro": "BE-DE",
    "britned": "NL-GB",
    "ifa": "FR-GB",
    "ifa2": "FR-GB",
    "eleclink": "FR-GB",
}
#: Import over an HVDC link when the request gives no MW: this share of its capacity, towards the
#: landing country (typical winter import of Belgium over Nemo and ALEGrO; illustrative default).
HVDC_TYPICAL_IMPORT_SHARE = 0.7
INTERCONNECTOR_SOURCE = (
    "Rounded public capacities (TSO and project pages). Without a MW in the request, the link "
    "imported 70 % of its capacity (illustrative screening default)."
)


def interconnector_key(name: str | None) -> str | None:
    """The key of a link or border from a key ("BE-GB") or a common name ("Nemo")."""
    if not name:
        return None
    low = name.strip().lower()
    up = low.upper()
    if up in HVDC_LINKS or up in AC_BORDERS:
        return up
    a, _, b = up.partition("-")
    if f"{b}-{a}" in HVDC_LINKS or f"{b}-{a}" in AC_BORDERS:
        return f"{b}-{a}"
    return INTERCONNECTOR_ALIASES.get(low)
