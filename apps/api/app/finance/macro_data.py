
"""Automatic macroeconomic data retrieval for GRIDEYE."""

import ssl
import certifi
import csv
import io
import math
import time
import json
import os
import hashlib
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from datetime import datetime, timezone
from urllib.request import urlopen
from urllib.parse import urlencode

# ============================================================
# SECURE HTTPS CONNECTIONS
# ============================================================
# Retain the operating system's trusted certificates and
# supplement them with certifi's maintained certificate bundle.
#
# Certificate verification remains enabled to protect the
# integrity of externally retrieved financial information.

SSL_CONTEXT = ssl.create_default_context()

SSL_CONTEXT.load_verify_locations(
    cafile=certifi.where()
)

# ============================================================
# OFFICIAL ECB DATA SOURCES
# ============================================================
# These series identify specific economic indicators.
# The ECB provides publicly accessible data without an API key.
#
# HICP = Harmonised Index of Consumer Prices.
# ANR = Annual rate of change.
#
# HICP measures consumer inflation, not construction inflation.

ECB_BASE_URL = "https://data-api.ecb.europa.eu/service/data"

INFLATION_SERIES = {
    "BE": "M.BE.N.000000.4D0.ANR",
    "DE": "M.DE.N.000000.4D0.ANR",
    "EURO_AREA": "M.U2.N.000000.4D0.ANR",
}


# ============================================================
# GENERAL ECB API RETRIEVAL
# ============================================================
# PURPOSE:
# Automatically retrieve the latest published economic data.
#
# REUSABILITY:
# This function can retrieve different ECB indicators by
# changing the dataset and series identifiers.
#
# TRACEABILITY:
# Preserve the observation date, source and retrieval timestamp.

def _fetch_ecb_live(dataset: str, series: str) -> dict:

    # Construct the API request for the latest observations.
    url = (
        f"{ECB_BASE_URL}/{dataset}/{series}"
        "?lastNObservations=3&format=csvdata"
    )

    # API RELIABILITY:
    # Retry temporary network and server failures.
    # Do not retry permanent errors such as invalid series.
    # Never substitute missing economic data with zero.

    max_attempts = 2

    for attempt in range(max_attempts):

        try:
            with urlopen(url, timeout=10, context=SSL_CONTEXT) as response:
                content = response.read().decode("utf-8-sig")

            break

        except HTTPError as exc:

            # Only retry temporary HTTP errors.
            if exc.code not in (408, 429, 500, 502, 503, 504):
                raise

            if attempt == max_attempts - 1:
                raise

        except (URLError, TimeoutError):

            if attempt == max_attempts - 1:
                raise

        # Exponential backoff reduces pressure on the API.
        time.sleep(2 ** attempt)

    # Convert the CSV response into Python dictionaries.
    rows = list(csv.DictReader(io.StringIO(content)))

    observations = []

    # Extract valid numerical observations.
    for row in rows:
        try:
            value = float(row["OBS_VALUE"])
            period = row["TIME_PERIOD"]

            if math.isfinite(value) and period:
                observations.append((period, value))

        except (KeyError, ValueError, TypeError):
            continue

    # VALIDATION:
    # Missing economic information must not become zero.
    if not observations:
        raise ValueError("No valid ECB observations available.")

    # Select the most recent valid observation.
    period, value = max(observations, key=lambda x: x[0])

    return {
        "value_pct": value,
        "observation_period": period,
        "source": "ECB Data Portal",
        "series": f"{dataset}.{series}",
        "source_url": url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


# ============================================================
# INFLATION RETRIEVAL
# ============================================================
# PURPOSE:
# Retrieve the latest published annual inflation rate for
# the geographical area relevant to the infrastructure project.
#
# FINANCIAL APPLICATION:
# General inflation benchmark and potential OPEX proxy.
#
# LIMITATION:
# Observed inflation is not a forecast of future inflation.
# It is also not a direct measure of grid construction costs.

def get_current_inflation(country: str = "BE") -> dict:

    country = country.upper()

    if country not in INFLATION_SERIES:
        raise ValueError(f"Unsupported country: {country}")

    result = fetch_ecb_latest(
        "HICP",
        INFLATION_SERIES[country]
    )

    result["country"] = country
    result["indicator"] = "Annual HICP inflation"
    result["data_type"] = "observed"

    return result


# ============================================================
# INTEREST RATE RETRIEVAL
# ============================================================
# PURPOSE:
# Retrieve the latest ECB deposit facility rate.
#
# FINANCIAL APPLICATION:
# Monitor monetary policy and the financing environment.
#
# LIMITATION:
# The ECB policy rate is NOT Elia's actual borrowing rate,
# cost of debt, discount rate or WACC.

def get_ecb_interest_rate() -> dict:

    result = fetch_ecb_latest(
        "FM",
        "D.U2.EUR.4F.KR.DFR.LEV"
    )

    result["indicator"] = "ECB deposit facility rate"
    result["data_type"] = "observed"

    return result

# ============================================================
# AUTOMATIC MACROECONOMIC SCENARIO VALUATION
# ============================================================
# PURPOSE:
# Connect live macroeconomic data to the financial engine.
#
# FINANCIAL RATIONALE:
# Project-specific assumptions take priority over general
# economic benchmarks.
#
# ECB long-term inflation expectations are used as an
# illustrative OPEX escalation proxy when no
# project-specific assumption is available.
#
# Project-specific escalation assumptions take priority.
# Current observed inflation remains available separately.
#
# LIMITATIONS:
# Observed inflation is not a long-term inflation forecast.
# The ECB policy rate is not Elia's borrowing rate or WACC.
# Consumer inflation is not construction cost inflation.
#
# REPRODUCIBILITY:
# Store the retrieved observations with the scenario inputs
# so the financial assessment can be reproduced later.


def evaluate_with_macro_data(
    assumptions: dict,
    country: str = "BE",
    use_hicp_opex_proxy: bool = True,
) -> dict:

    from .engine import evaluate_scenario_assumptions

    # Copy assumptions to avoid modifying the original scenario.
    resolved = dict(assumptions)

    macro_data = {}
    warnings = []

    # INFLATION:
    # Automatically retrieve inflation when no OPEX escalation
    # assumption has been supplied and the proxy is enabled.
    if (
        "opex_escalation_pct" not in resolved
        and use_hicp_opex_proxy
    ):

        # Use forward-looking inflation expectations for long-term
        # infrastructure valuations instead of current inflation.
        inflation = get_inflation_forecast("long_term")

        resolved["opex_escalation_pct"] = inflation["value_pct"]

        macro_data["inflation"] = inflation

        warnings.append(
            "ECB long-term euro-area inflation expectations "
            "are used as a constant annual OPEX escalation proxy. "
            "This is not a project-specific cost forecast."
        )

    # INTEREST RATES:
    # Retrieve the current monetary policy benchmark.
    # Do not automatically substitute it for the discount rate.
    try:
        macro_data["ecb_interest_rate"] = get_ecb_interest_rate()

    except (OSError, ValueError, RuntimeError) as exc:
        warnings.append(
            f"ECB interest rate unavailable: {exc}"
        )
        # DATA QUALITY:
    # Expose cache warnings in the main financial assessment
    # so the application can communicate them to the user.

    for indicator, observation in macro_data.items():

        if observation.get("cache_warning"):
            warnings.append(
                f"{indicator}: {observation['cache_warning']}"
            )
    # TRACEABILITY:
    # Preserve the economic data used in this scenario.
    resolved["macro_data"] = macro_data

    # CALCULATION:
    # Pass the resolved financial inputs into our existing engine.
    result = evaluate_scenario_assumptions(resolved)

    # Return the financial results alongside their data sources.
    result["macro_data"] = macro_data
    result["resolved_inputs"] = resolved
    result["macro_warnings"] = warnings

    return result
# ============================================================
# FORWARD-LOOKING INFLATION EXPECTATIONS
# ============================================================
# PURPOSE:
# Automatically retrieve inflation expectations from the
# ECB Survey of Professional Forecasters (SPF).
#
# FINANCIAL RATIONALE:
# Infrastructure investments have long operating lifetimes.
# Current observed inflation is not necessarily representative
# of inflation expected over the next 20-40 years.
#
# DATA SOURCE:
# ECB Survey of Professional Forecasters, updated quarterly.
#
# LIMITATIONS:
# These are euro-area expectations, not Belgian-specific
# forecasts or grid-specific construction cost forecasts.
# Long-term expectations are a benchmark, not a guarantee.
# ============================================================

def get_inflation_forecast(
    horizon: str = "long_term",
) -> dict:

    # Different forecast horizons available through the ECB.
    series = {
        "one_year": "M.U2.HICP.POINT.P12M.Q.AVG",
        "two_years": "M.U2.HICP.POINT.P24M.Q.AVG",
        "long_term": "Q.U2.HICP.POINT.LT.Q.AVG",
    }

    # Validate the requested forecast horizon.
    if horizon not in series:
        raise ValueError(
            f"Unsupported forecast horizon: {horizon}"
        )

    # Reuse our existing ECB API retrieval function.
    result = fetch_ecb_latest(
        "SPF",
        series[horizon]
    )

    # Distinguish forecast information from observed data.
    result["indicator"] = "Expected HICP inflation"
    result["data_type"] = "forecast"
    result["forecast_horizon"] = horizon
    result["region"] = "Euro area"
    result["forecast_source"] = (
        "ECB Survey of Professional Forecasters"
    )

    return result
# ============================================================
# CORPORATE BORROWING COSTS
# ============================================================
# PURPOSE:
# Automatically retrieve corporate borrowing rate benchmarks.
#
# FINANCIAL RATIONALE:
# Infrastructure projects often require substantial external
# financing. Changes in borrowing costs can affect funding
# requirements and future interest expenditure.
#
# DATA SOURCE:
# ECB MFI Interest Rate Statistics (MIR).
#
# LIMITATIONS:
# These are average rates for new corporate bank borrowing.
# They are not Elia's actual borrowing rates or bond yields.
# Existing fixed-rate debt does not automatically reprice.
# ============================================================

def get_corporate_borrowing_rate(
    country: str = "BE",
) -> dict:

    country = country.upper()

    series = {
        "BE": "M.BE.B.A2I.AM.R.A.2240.EUR.N",
        "DE": "M.DE.B.A2I.AM.R.A.2240.EUR.N",
        "EURO_AREA": "M.U2.B.A2I.AM.R.A.2240.EUR.N",
    }

    # VALIDATION:
    # Select the appropriate geographical benchmark.
    if country not in series:
        raise ValueError(f"Unsupported country: {country}")

    # Retrieve the latest published borrowing rate.
    result = fetch_ecb_latest(
        "MIR",
        series[country]
    )

    # Preserve the financial meaning and data provenance.
    result["country"] = country
    result["indicator"] = "Corporate cost of borrowing"
    result["data_type"] = "observed"
    result["limitation"] = (
        "General corporate borrowing benchmark, "
        "not company-specific financing cost."
    )

    return result

# ============================================================
# PERSISTENT MACROECONOMIC DATA CACHE
# ============================================================
# PURPOSE:
# Reduce repeated API requests and preserve previously
# retrieved economic data during temporary API outages.
#
# FINANCIAL RATIONALE:
# Many economic indicators are only published monthly
# or quarterly. Repeated retrieval is unnecessary.
#
# CACHE BEHAVIOUR:
# 1. Return recently retrieved data when available.
# 2. Refresh data when the cache expires.
# 3. If a temporary API failure occurs, use an acceptable
#    previously retrieved observation with a warning.
# 4. If no usable data exists, raise an error.
#
# TRACEABILITY:
# Preserve original retrieval dates and observation periods.
# Never present cached data as newly retrieved live data.
#
# LIMITATION:
# Cache age measures time since retrieval, not time since
# the economic observation was originally published.
# ============================================================

MACRO_CACHE_DIR = Path(
    os.environ.get(
        "GRIDEYE_MACRO_CACHE_DIR",
        str(Path.home() / ".cache" / "grideye" / "ecb")
    )
)


def fetch_ecb_latest(
    dataset: str,
    series: str,
    force_refresh: bool = False,
) -> dict:

    # CACHE SETTINGS:
    # Policy rates receive more frequent refreshes.
    # Other macroeconomic indicators refresh daily.

    refresh_hours = 6 if dataset == "FM" else 24

    # Maximum permitted age of previously retrieved data
    # when the live API is temporarily unavailable.

    max_stale_hours = 48 if dataset == "FM" else 168

    # CACHE IDENTIFICATION:
    # Each dataset and series receives a separate cache file.

    cache_key = hashlib.sha256(
        f"{dataset}.{series}".encode("utf-8")
    ).hexdigest()

    cache_file = MACRO_CACHE_DIR / f"{cache_key}.json"

    cached = None
    age_hours = None

    # READ EXISTING CACHE:
    # Invalid or corrupted files are treated as unavailable.

    try:
        candidate = json.loads(
            cache_file.read_text(encoding="utf-8")
        )

        retrieved_at = datetime.fromisoformat(
            candidate["retrieved_at"]
        )

        age_hours = (
            datetime.now(timezone.utc) - retrieved_at
        ).total_seconds() / 3600

        if (
            candidate["series"] == f"{dataset}.{series}"
            and math.isfinite(float(candidate["value_pct"]))
            and candidate["observation_period"]
            and age_hours >= 0
        ):
            cached = candidate

    except (OSError, ValueError, KeyError, TypeError):
        cached = None

    # FRESH CACHE:
    # Avoid an unnecessary network request.

    if (
        cached is not None
        and age_hours < refresh_hours
        and not force_refresh
    ):
        return {
            **cached,
            "cache_status": "fresh_cache",
            "cache_age_hours": round(age_hours, 2),
        }

    # LIVE RETRIEVAL:
    # Request updated information from the official source.

    try:
        result = _fetch_ecb_live(dataset, series)

    except (OSError, ValueError) as exc:

        # Permanent HTTP errors should not be hidden.
        if isinstance(exc, HTTPError):
            if exc.code not in (
                408, 429, 500, 502, 503, 504
            ):
                raise

        # FALLBACK:
        # Use previously retrieved information only within
        # the permitted fallback window.

        if (
            cached is not None
            and age_hours <= max_stale_hours
        ):
            return {
                **cached,
                "cache_status": "fallback_cache",
                "cache_age_hours": round(age_hours, 2),
                "cache_warning": (
                    f"Live ECB retrieval failed: {exc}. "
                    "Using a previously retrieved observation."
                ),
            }

        # Missing economic information must not be invented.
        raise RuntimeError(
            f"Unable to retrieve {dataset}.{series}. "
            "No usable cached observation is available. "
            "Supply an explicit economic assumption."
        ) from exc

    # SAVE SUCCESSFUL RETRIEVAL:
    # Atomic replacement reduces the risk of partially
    # written cache files when requests run concurrently.

    temporary_file = None

    try:
        MACRO_CACHE_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=MACRO_CACHE_DIR,
            delete=False,
        ) as file:

            temporary_file = Path(file.name)

            json.dump(
                result,
                file,
                indent=2
            )

        os.replace(temporary_file, cache_file)

    except OSError as exc:

        # A cache-writing failure should not prevent the
        # use of successfully retrieved live information.

        result["cache_warning"] = (
            f"Live data retrieved but cache could not "
            f"be saved: {exc}"
        )

    finally:
        if temporary_file is not None:
            try:
                temporary_file.unlink(missing_ok=True)
            except OSError:
                pass

    return {
        **result,
        "cache_status": "live",
        "cache_age_hours": 0.0,
    }

# ============================================================
# CONSTRUCTION PRICE INFLATION
# ============================================================
# PURPOSE:
# Retrieve annual changes in construction producer prices
# from the official Eurostat Statistics API.
#
# FINANCIAL RATIONALE:
# Construction expenditure may increase at a different rate
# from general consumer inflation.
#
# DATA SOURCE:
# Eurostat dataset: sts_copi_q
# Quarterly construction producer prices.
#
# PCH_SM = Percentage change compared with the same
# quarter of the previous year.
#
# LIMITATIONS:
# This indicator covers new residential buildings.
# It is not a grid-specific construction price index.
# It measures observed price changes, not future inflation.
#
# Use as a supplementary benchmark or sensitivity assumption,
# not as an automatic replacement for project-specific costs.
# ============================================================

EUROSTAT_BASE_URL = (
    "https://ec.europa.eu/eurostat/api/"
    "dissemination/statistics/1.0/data"
)


def get_construction_inflation(
    country: str = "BE",
) -> dict:

    country = country.upper()

    countries = {
        "BE": "BE",
        "DE": "DE",
        "NL": "NL",
        "FR": "FR",
        "EURO_AREA": "EA21",
        "EU": "EU27_2020",
    }

    if country not in countries:
        raise ValueError(
            f"Unsupported country: {country}"
        )

    # DATASET FILTERS:
    # Select one geographical area and one specific series.
    # Request annual percentage changes directly rather
    # than calculating inflation from an index ourselves.

    parameters = {
        "lang": "en",
        "freq": "Q",
        "indic_bt": "PRC_PRR",
        "cpa2_1": "CPA_F41001_X_410014",
        "s_adj": "NSA",
        "unit": "PCH_SM",
        "geo": countries[country],
        "lastTimePeriod": 12,
    }

    url = (
        f"{EUROSTAT_BASE_URL}/sts_copi_q?"
        + urlencode(parameters)
    )

    # DATA RETRIEVAL:
    # Eurostat returns JSON-stat rather than ECB-style CSV.

    with urlopen(url, timeout=15, context=SSL_CONTEXT) as response:
        data = json.loads(
            response.read().decode("utf-8")
        )

    # VALIDATION:
    # All dimensions except time must contain one category.
    # This prevents accidentally mixing different series.

    for dimension, size in zip(data["id"], data["size"]):
        if dimension != "time" and size != 1:
            raise ValueError(
                "Expected a single Eurostat time series."
            )

    # Extract the observation periods and their positions.

    periods = (
        data["dimension"]["time"]["category"]["index"]
    )

    values = data["value"]

    observations = []

    for period, position in periods.items():

        # JSON-stat supports sparse dictionaries and arrays.

        if isinstance(values, dict):
            value = values.get(str(position))
        else:
            value = values[position]

        if value is not None:

            value = float(value)

            if math.isfinite(value):
                observations.append((period, value))

    if not observations:
        raise ValueError(
            f"No construction inflation data for {country}."
        )

    # Select the latest available numerical observation.

    period, value = max(
        observations,
        key=lambda item: item[0]
    )

    return {
        "value_pct": value,
        "country": country,
        "indicator": "Construction producer price inflation",
        "data_type": "observed",
        "observation_period": period,
        "frequency": "quarterly",
        "measurement": "year-on-year percentage change",
        "source": "Eurostat",
        "dataset": "sts_copi_q",
        "source_url": url,
        "retrieved_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "limitation": (
            "Residential construction price benchmark, "
            "not a grid-specific construction cost forecast."
        ),
    }
