"""actions-v1: ranked recommended actions from engine outputs, euros only from the cost engine."""

from __future__ import annotations

from app.scenarios import actions, engine
from app.scenarios import spec as S


def _card(breakdown, unserved=0, over=None, stype="outage", params=None):
    return {"spec": {"type": stype, "params": params or {"disruption": "line_outage"}},
            "outputs": {"elia_cost_eur": {"breakdown": breakdown}, "unserved_mwh": {"value": unserved},
                        "overloaded_lines": {"value": over or []}, "curtailment_mwh": {"value": None}}, "extra": {}}


def test_outage_actions_take_euros_from_the_cost_breakdown_and_rank_now_first():
    over = [{"name": "Gramme - Lixhe", "kv": 380, "loading_pct": 124}]
    bd = [{"item": "Redispatch", "value": 250_000, "formula": "x"}, {"item": "Unserved energy (BE)", "value": 3_200_000, "formula": "y"}]
    c = _card(bd, unserved=200, over=over)
    out = actions.recommend(c["spec"], c)
    a = out["actions"]
    assert out["version"] == "actions-v1" and not out["gated"]
    assert a[0]["eur_at_stake"] == 3_200_000 and a[0]["owner"] == "National Control Centre"
    assert a[1]["eur_at_stake"] == 250_000 and "Gramme - Lixhe" in a[1]["action"]
    assert [x["rank"] for x in a] == list(range(1, len(a) + 1)) and len(a) <= actions.MAX_ACTIONS


def test_unverified_event_puts_verification_first_and_marks_the_rest_conditional():
    c = _card([{"item": "Redispatch", "value": 10_000, "formula": "x"}], over=[{"name": "L", "kv": 220, "loading_pct": 110}])
    out = actions.recommend(c["spec"], c, {"status": "unverified", "event_type": "security_threat", "title": "Arson at substation"})
    a = out["actions"]
    assert out["gated"] and a[0]["kind"] == "verify" and "UNVERIFIED" in a[0]["action"]
    assert all(x["conditional"] for x in a[1:]) and a[1]["action"].startswith("Prepare (do not execute yet)")
    assert any(x["owner"] == "Corporate Security" and x["kind"] == "operate" for x in a[1:])


def test_no_rule_fired_gives_monitor_without_invented_euros():
    c = _card([])
    a = actions.recommend(c["spec"], c)["actions"]
    assert len(a) == 1 and a[0]["kind"] == "monitor" and a[0]["eur_at_stake"] is None


def test_price_shock_in_consultation_asks_regulatory_response():
    c = _card([{"item": "Grid-loss purchases (26-70 kV)", "value": 22_000_000, "formula": "z"}], stype="price_policy",
              params={"co2_eur_t": 130, "legal_stage": "consultation"})
    a = actions.recommend(c["spec"], c)["actions"]
    owners = {x["owner"] for x in a}
    assert {"Energy Procurement", "Regulatory Affairs"} <= owners


def test_engine_card_carries_actions():
    r = engine.run(S.validate_spec({"type": "price_policy", "title": "CO2 130", "params": {"co2_eur_t": 130}}))
    assert r["actions"]["version"] == "actions-v1" and r["actions"]["actions"]
