# Risk and load forecast: `forecast/` (`forecast-v1`)

1-7 day forecasts of protest activity, violent incidents and electricity load for Belgium, Germany and 20 km around
Elia HQ and 50Hertz HQ, each tested by a rolling-origin backtest against simple baselines.

| File | What it does |
|---|---|
| [`data.py`](data.py) | GDELT daily event counts per area, Energy-Charts load, Open-Meteo weather (archive + forecast), cached per day/month |
| [`calendar.py`](calendar.py) | Holidays (BE, DE/Berlin), European Council summits, announced Belgian national strikes (`calendar-v1`) |
| [`model.py`](model.py) | Features (no look-ahead), HistGradientBoosting median/P10/P90 + 'above normal' classifier, backtest, effect checks, weather flags |
| [`job.py`](job.py) | `python -m app.forecast.job --store`: build, backtest, forecast, store (GitHub Actions `risk-forecast.yml`, daily 04:40 UTC) |
| [`service.py`](service.py) | Reads the latest stored result for `GET /v1/risk/forecast` (no scikit-learn on Vercel) |

Run locally (needs network to the three sources):

```bash
cd apps/api
pip install -r requirements-forecast.txt
python -m app.forecast.job --since 2024-01-01 --months 6 --out /tmp/forecast.json
.venv/bin/pytest -q tests/test_forecast.py
```

Honesty rules: GDELT counts are news-reported events, not verified incidents; the backtest uses observed weather in
place of the forecast issued at the time; every number on the page comes from this code, with its backtest next to it.
