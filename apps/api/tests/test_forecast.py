"""forecast-v1: calendar, GDELT parsing, no look-ahead in features, and the backtest on a synthetic series with known drivers."""

from datetime import date, timedelta

import numpy as np
import pytest

from app.forecast import calendar as cal
from app.forecast import data, model


def test_easter_and_holidays():
    assert cal.easter(2026) == date(2026, 4, 5)
    assert cal.easter(2025) == date(2025, 4, 20)
    be = cal.holidays("BE", 2026)
    assert date(2026, 7, 21) in be and date(2026, 4, 6) in be and date(2026, 5, 25) in be
    de = cal.holidays("DE", 2026)
    assert date(2026, 10, 3) in de and date(2026, 4, 3) in de
    f = cal.flags("BE", date(2025, 3, 31))
    assert f["strike_announced"] == 1.0
    assert cal.flags("DE", date(2025, 3, 31))["strike_announced"] == 0.0
    assert "European Council summit in Brussels" in cal.labels("BE", date(2026, 12, 17))


def _row(sql, root, base, code, cc, lat, lon, a1="BEL", fid="-1"):
    f = [""] * 58
    f[1], f[5], f[15], f[26], f[27], f[28], f[51], f[53], f[54], f[55] = sql, a1, "", code, base, root, cc, str(lat), str(lon), fid
    return f


def test_parse_gdelt_counts_areas_kinds_and_duplicates():
    d = date(2026, 12, 8)
    rows = [
        _row("20261208", "14", "141", "1411", "BE", 50.85, 4.35, fid="-1955538"),  # protest in Brussels
        _row("20261208", "14", "141", "1411", "BE", 50.85, 4.35, fid="-1955538"),  # duplicate: counted once
        _row("20261207", "14", "145", "145", "BE", 51.22, 4.40),  # riot in Antwerp (outside 20 km of Elia HQ)
        _row("20261208", "19", "190", "190", "GM", 52.52, 13.40),  # violence in Berlin
        _row("20261208", "14", "143", "143", "GM", 48.14, 11.58),  # strike in Munich
        _row("20250101", "14", "141", "141", "BE", 50.85, 4.35),  # old event mentioned again: ignored
        _row("20261208", "14", "141", "141", "FR", 48.85, 2.35),  # elsewhere: ignored
    ]
    c = data.parse_gdelt_rows(rows, d)
    assert c["BE"]["protest"] == 2 and c["BE"]["riot"] == 1 and c["BE"]["all"] == 2
    assert c["BRU"]["protest"] == 1 and c["BRU"]["riot"] == 0
    assert c["DE"]["violence"] == 1 and c["DE"]["strike"] == 1 and c["DE"]["protest"] == 1
    assert c["BER"]["violence"] == 1 and c["BER"]["strike"] == 0


def test_parse_load_local_days():
    # 2026-01-01 00:00 Brussels = 2025-12-31 23:00 UTC
    t0 = int(np.datetime64("2025-12-31T23:00:00").astype("datetime64[s]").astype(int))
    payload = {"unix_seconds": [t0, t0 + 900, t0 - 900], "production_types": [{"name": "Load", "data": [9000, 9100, None]}]}
    per = data.parse_load(payload, "BE")
    assert per[date(2026, 1, 1)] == [9000.0, 9100.0]


def _synthetic(days=900, seed=1):
    """Load driven by temperature and strikes; protests driven by weekday, rain and summits."""
    rng = np.random.default_rng(seed)
    start = date(2023, 1, 1)
    ds = [start + timedelta(days=i) for i in range(days)]
    temp = np.array([10 - 8 * np.cos(2 * np.pi * (d.timetuple().tm_yday - 15) / 365) for d in ds]) + rng.normal(0, 3, days)
    rain = rng.gamma(0.6, 4, days)
    load, gdelt, wx = {}, {}, {}
    for i, d in enumerate(ds):
        fl = cal.flags("BE", d)
        lv = 10.0 + 0.15 * max(0, 15 - temp[i]) - (1.2 if d.weekday() >= 5 else 0) - 0.8 * fl["holiday"] - 0.9 * fl["strike_announced"]
        load[d] = {"load_mean": lv + rng.normal(0, 0.1), "load_peak": lv * 1.25 + rng.normal(0, 0.15)}
        lam = 6 * (0.4 if d.weekday() >= 5 else 1) * (0.6 if rain[i] > 5 else 1) * (2.5 if fl["eu_summit"] else 1)
        p = rng.poisson(lam)
        gdelt[d] = {a: {"protest": p, "riot": 0, "violence": rng.poisson(2), "strike": rng.poisson(1), "all": 500 + rng.poisson(30)}
                    for a in data.AREAS}
        wx[d] = {"temperature_2m_mean": temp[i], "temperature_2m_max": temp[i] + 4, "temperature_2m_min": temp[i] - 4,
                 "precipitation_sum": rain[i], "wind_gusts_10m_max": 30.0, "shortwave_radiation_sum": 10.0}
    return start, ds[-1], gdelt, load, wx


def test_features_use_no_future_values():
    start, end, gdelt, load, wx = _synthetic(300)
    f = model.build_frame("BE", start, end, gdelt, load, wx)
    t = 200
    r1 = model.make_rows(f, "load_mean", [t])
    f.s["load_mean"][t + 1:] = 999.0  # change everything after the origin
    for k in data.EVENT_KINDS:
        f.s[k][t + 1:] = 999.0
    r2 = model.make_rows(f, "load_mean", [t])
    assert np.allclose(r1.X, r2.X, equal_nan=True)


@pytest.mark.filterwarnings("ignore")
def test_backtest_beats_baselines_on_synthetic_drivers():
    pytest.importorskip("sklearn")
    start, end, gdelt, load, wx = _synthetic(900)
    f = model.build_frame("BE", start, end, gdelt, load, wx)
    bt = model.backtest(f, "load_mean", months=4)
    assert bt["status"] == "ok" and bt["period"]["refits"] == 4
    assert bt["skill_vs_naive7"] > 0.3, bt
    stages = {s["stage"]: s["mae"] for s in bt["stages"]}
    assert stages["weather"] < stages["base"]  # temperature matters, and the backtest shows it
    fc = model.fit_and_forecast(model.extend(f, end + timedelta(days=7), wx), "load_mean", len(f.days) - 1)
    assert len(fc) == 7 and all(x["p10"] <= x["p50"] <= x["p90"] for x in fc)
    pb = model.backtest(f, "protest", months=4)
    assert pb["status"] == "ok" and pb["mae"] < pb["mae_naive7"]
    assert model.effect_checks({"BE": f})[0]["key"] == "strike_load_be"


def test_forecast_endpoint_reads_latest_stored_run(db, client, as_user):
    from app.core.models import MarketIngestRun

    r = client.get("/v1/risk/forecast", headers=as_user("pieter.claes")).json()
    assert r["status"] == "not_run" and r["data_origin"] == "model"
    db.add(MarketIngestRun(source="risk-forecast", status="success", points=7, detail=[{"version": "forecast-v1", "data_origin": "model", "areas": {}}]))
    db.add(MarketIngestRun(source="risk-forecast", status="failed", points=0, detail=[{}], error="boom"))
    db.commit()
    r = client.get("/v1/risk/forecast", headers=as_user("pieter.claes")).json()
    assert r["status"] == "ok" and r["version"] == "forecast-v1" and r["run"]["last_status"] == "failed"
