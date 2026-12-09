"""Calendar, political and regulatory days known in advance (``forecast-v1`` inputs).

Everything here is known before the forecast day, so it can be used for the 7 days ahead without leakage.

* Public holidays: Belgium (national) and Germany (national + Berlin), computed from the Easter date.
* European Council meetings in Brussels: dates from the Council's published meeting calendar
  (https://www.consilium.europa.eu/en/meetings/future-euco-meetings/ and its half-year planning notices).
  Summits draw demonstrations to the European quarter near Elia HQ.
* Belgian national strike and union action days: announced days from public news reports (sources below).
  Announced days are public 1-6 weeks ahead, so they are legitimate forecast inputs.
"""

from __future__ import annotations

from datetime import date, timedelta

VERSION = "calendar-v1"


def easter(year: int) -> date:
    """Gregorian Easter Sunday (Anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def holidays(country: str, year: int) -> dict[date, str]:
    e = easter(year)
    if country == "BE":
        return {date(year, 1, 1): "New Year", e + timedelta(days=1): "Easter Monday", date(year, 5, 1): "Labour Day",
                e + timedelta(days=39): "Ascension", e + timedelta(days=50): "Whit Monday", date(year, 7, 21): "National Day",
                date(year, 8, 15): "Assumption", date(year, 11, 1): "All Saints", date(year, 11, 11): "Armistice",
                date(year, 12, 25): "Christmas"}
    if country == "DE":  # national holidays + Berlin's International Women's Day (since 2019)
        return {date(year, 1, 1): "Neujahr", date(year, 3, 8): "Frauentag (Berlin)", e - timedelta(days=2): "Karfreitag",
                e + timedelta(days=1): "Ostermontag", date(year, 5, 1): "Tag der Arbeit", e + timedelta(days=39): "Christi Himmelfahrt",
                e + timedelta(days=50): "Pfingstmontag", date(year, 10, 3): "Tag der Deutschen Einheit", date(year, 12, 25): "1. Weihnachtstag",
                date(year, 12, 26): "2. Weihnachtstag"}
    raise ValueError(country)


def _span(a: str, b: str | None = None) -> list[date]:
    s = date.fromisoformat(a)
    e = date.fromisoformat(b) if b else s
    return [s + timedelta(days=i) for i in range((e - s).days + 1)]


#: European Council meetings held or planned in Brussels (formal and special meetings).
EU_SUMMITS: list[date] = [
    *_span("2022-02-24"), *_span("2022-03-24", "2022-03-25"), *_span("2022-05-30", "2022-05-31"), *_span("2022-06-23", "2022-06-24"),
    *_span("2022-10-20", "2022-10-21"), *_span("2022-12-15"),
    *_span("2023-02-09", "2023-02-10"), *_span("2023-03-23", "2023-03-24"), *_span("2023-06-29", "2023-06-30"),
    *_span("2023-10-26", "2023-10-27"), *_span("2023-12-14", "2023-12-15"),
    *_span("2024-02-01"), *_span("2024-03-21", "2024-03-22"), *_span("2024-04-17", "2024-04-18"), *_span("2024-06-27", "2024-06-28"),
    *_span("2024-10-17", "2024-10-18"), *_span("2024-12-19", "2024-12-20"),
    *_span("2025-03-06"), *_span("2025-03-20", "2025-03-21"), *_span("2025-06-26", "2025-06-27"), *_span("2025-10-23", "2025-10-24"),
    *_span("2025-12-18", "2025-12-19"),
    *_span("2026-03-19", "2026-03-20"), *_span("2026-06-18", "2026-06-19"), *_span("2026-10-15", "2026-10-16"),
    *_span("2026-12-17", "2026-12-18"),
]
SUMMIT_SET = frozenset(EU_SUMMITS)
EU_SUMMIT_SOURCE = "European Council meeting calendar, consilium.europa.eu (planned dates; special meetings added when held)"

#: Belgian national strike / national union action days (general strikes, national demonstrations in Brussels).
BE_STRIKES: dict[date, str] = {
    date(2022, 6, 20): "national union demonstration, Brussels",
    date(2022, 11, 9): "general strike",
    date(2022, 12, 16): "national union action day",
    date(2025, 1, 13): "national demonstration against pension reform, Brussels",
    date(2025, 2, 13): "national demonstration and public-service strike, Brussels",
    date(2025, 3, 31): "general strike",
    date(2025, 4, 29): "general strike",
    date(2025, 10, 14): "national demonstration, Brussels",
    **{d: "rail, public-service and general strike (24-26 Nov)" for d in _span("2025-11-24", "2025-11-26")},
    date(2025, 12, 15): "general strike and demonstration called by the united union front",
    date(2026, 3, 12): "24-hour general strike",
    date(2026, 5, 12): "national demonstration and strike, Brussels",
}
BE_STRIKE_SOURCE = ("Public news reports (Brussels Times, Euronews, union notices via WageIndicator); 2023-2024 days not yet curated, "
                    "so the model also uses GDELT strike counts as a data-driven signal")


def flags(country: str, d: date) -> dict[str, float]:
    """Calendar inputs for one day and one country (BE or DE)."""
    hol = holidays(country, d.year)
    xmas = (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 1)
    return {
        "holiday": float(d in hol),
        "xmas_break": float(xmas),
        "bridge": float(d.weekday() in (0, 4) and ((d - timedelta(days=1)) in hol or (d + timedelta(days=1)) in hol)),
        "eu_summit": float(country == "BE" and d in SUMMIT_SET),
        "strike_announced": float(country == "BE" and d in BE_STRIKES),
    }


def labels(country: str, d: date) -> list[str]:
    """Human-readable reasons for the flags set on a day."""
    out = []
    hol = holidays(country, d.year)
    if d in hol:
        out.append(f"public holiday: {hol[d]}")
    if country == "BE" and d in SUMMIT_SET:
        out.append("European Council summit in Brussels")
    if country == "BE" and d in BE_STRIKES:
        out.append(f"announced: {BE_STRIKES[d]}")
    return out
