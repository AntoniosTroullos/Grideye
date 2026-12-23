"""Scenario engine of the web interface: draft, run, line flows and PDF report of a what-if.

Stateless Python functions on the public GridKit topology. The package never reads or writes the
database: `app/ui/scenarios.py` sends the event, the stored load and the forecast with each call and
stores the answers. All results are model output for screening (`data_origin: "model"`).

The zonal market model (`engine.grid.zonal`) needs PyPSA and HiGHS, which are not in the API image
(requirements-market.txt). Without them everything except the market model works.
"""
