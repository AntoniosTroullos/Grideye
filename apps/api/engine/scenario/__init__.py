"""Scenario builder: draft a what-if scenario from an event or a request, then calculate it.

Port of the reference project's `scenarios/` and `risk/builder.py` (TASKS.md T5.7). A scenario
is one `ScenarioSpec` (inputs only). The engines calculate every number of the result: the DC
load flow (`dcflow-gridkit-v5`), the zonal market model of a price shock (`zonal-pypsa-v2`), the
cost rules (`elia-cost-v3`) and the delay finance model (`delay-cost-v1`). No LLM runs in the
engine: a Claude draft comes from `packages/ai` and passes the same spec validation as a rule
draft.
"""
