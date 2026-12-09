"""Risk and load forecast (``forecast-v1``): 1-7 day forecasts of protest activity, violent incidents and electricity
load for Belgium, Germany and the areas around Elia HQ and 50Hertz HQ, tested by rolling-origin backtests.

Training and backtesting run in GitHub Actions (``python -m app.forecast.job``); the API only reads the stored result
(``service.py``), so scikit-learn is not needed on Vercel.
"""
