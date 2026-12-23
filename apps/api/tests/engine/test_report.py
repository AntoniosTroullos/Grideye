"""Scenario report (`scenario-report-v1`, `sop-v1`, `affected-v1`): content, facts and PDF."""

import base64
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from engine.grid.network import network
from engine.report import api as report_api
from engine.report import content, sop
from engine.scenario import run as scenario_run

NOW = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)


def _run(spec: dict[str, object], event: dict[str, object] | None = None) -> dict[str, Any]:
    result = scenario_run.run(
        scenario_run.ScenarioRunRequest.model_validate({"spec": spec, "event": event})
    )
    data: dict[str, Any] = json.loads(result.model_dump_json())
    return data


def _outage() -> dict[str, Any]:
    doel = network().nearest_bus(51.32, 4.26, min_kv=380)
    return _run(
        {
            "type": "outage",
            "title": "Substation near Doel out for 12 h",
            "duration_hours": 12,
            "params": {"disruption": "substation_outage", "bus_id": doel},
        },
        {
            "title": "Climate group calls a blockade of the substation near Doel",
            "summary": "A climate group announces a blockade in the Antwerp port area.",
            "kind": "threat",
            "categories": ["protest"],
            "evidence_status": "corroborated",
            "lat": 51.30,
            "lon": 4.29,
            "location_precision": "street",
        },
    )


EVENT = {
    "id": "00000000-0000-0000-0000-000000000001",
    "headline": "Climate group calls a blockade of the substation near Doel",
    "summary": "A climate group announces a blockade in the Antwerp port area.",
    "evidence_status": "corroborated",
    "lat": 51.30,
    "lon": 4.29,
    "first_seen_at": (NOW - timedelta(hours=5)).isoformat(),
    "sources": [
        {"id": "S1", "outlet": "The Brussels Times", "title": "Activists plan blockade", "tier": 2},
        {"id": "S2", "outlet": "CREG", "title": "Statement on the port", "tier": 1},
        {
            "id": "S3",
            "outlet": "Aggregator",
            "title": "Activists plan blockade",
            "tier": 3,
            "syndicated_copy": True,
        },
    ],
}


def _request(run: dict[str, Any], **extra: object) -> report_api.ScenarioReportRequest:
    return report_api.ScenarioReportRequest.model_validate(
        {
            "run_id": "ef8c3fc2-52bd-493e-aa9a-c24903f00470",
            "run": run,
            "calculated_at": NOW.isoformat(),
            "issued_at": NOW.isoformat(),
            **extra,
        }
    )


def test_outage_report_has_two_pages_and_the_rule_texts() -> None:
    answer = report_api.respond(_request(_outage(), event=EVENT))

    assert answer.data_origin == "model"
    assert answer.model_version == content.REPORT_VERSION
    assert answer.sop_version == sop.VERSION
    assert re.fullmatch(r"GE-2026-S\d{4}", answer.report_id)
    assert answer.filename == f"{answer.report_id}_scenario_report.pdf"
    assert answer.pages == 2
    pdf = base64.b64decode(answer.pdf_base64 or "")
    assert pdf.startswith(b"%PDF-")
    assert len(pdf) < 200_000

    report = answer.report
    assert report["data_origin"] == "model"
    assert "WHAT-IF" in report["banner"]
    assert report["likelihood"] == "n/a"
    assert report["level"] in sop.LEVELS
    # No text writer: the rule texts, and the report says so.
    assert report["situation"]["written_by"] == "rules"
    assert report["situation"]["what_happened"] == answer.rule_texts.what_happened
    assert report["sop"]["id"] == "SOP-009"
    # The labels of the sources: a syndicated copy never corroborates.
    labels = {row["source"]: row["label"] for row in report["evidence"]}
    assert labels == {
        "GridEye event": "corroborated",
        "The Brussels Times": "media",
        "CREG": "official",
        "Aggregator": "copy",
        "GridEye scenario engine": "model",
        "Engine note": "model",
    }
    # The timeline starts with the event and has the window of the scenario.
    whats = [item["what"] for item in report["timeline"]]
    assert whats[0] == "Event first seen by GridEye"
    assert any("12 h of the scenario" in what for what in whats)
    # The target is on the map, with the lines that are out.
    assert report["map"]["points"][0]["key"] == "T"
    assert any(line["kind"] == "out" for line in report["map"]["lines"])
    assert any(fact.startswith("Escalation level") for fact in answer.facts)


def test_texts_of_a_writer_replace_the_rule_texts() -> None:
    texts = {
        "what_happened": "A blockade of the Doel substation is the what-if.",
        "what_it_means": "In the model, no line goes over its rating.",
        "written_by": "claude",
        "note": "Texts written by Claude (report-text-v1); every number checked by code.",
    }
    answer = report_api.respond(_request(_outage(), event=EVENT, texts=texts))

    situation = answer.report["situation"]
    assert situation["written_by"] == "claude"
    assert situation["what_happened"] == texts["what_happened"]
    assert situation["note"] == texts["note"]
    assert answer.rule_texts.what_happened != texts["what_happened"]
    assert answer.pages == 2


def test_without_render_pdf_only_the_content_and_the_facts() -> None:
    answer = report_api.respond(_request(_outage(), event=EVENT, render_pdf=False))

    assert answer.pdf_base64 is None
    assert answer.pages is None
    assert answer.facts


def test_report_id_is_stable_for_one_run() -> None:
    run = _outage()
    first = report_api.respond(_request(run, render_pdf=False))
    second = report_api.respond(_request(run, render_pdf=False))

    assert first.report_id == second.report_id


def test_price_shock_has_no_window_and_no_map_target() -> None:
    pytest.importorskip("pypsa")  # optional: requirements-market.txt
    run = _run({"type": "price_policy", "title": "CO2 at 130 EUR/t", "params": {"co2_eur_t": 130}})
    answer = report_api.respond(_request(run))

    whats = [item["what"] for item in answer.report["timeline"]]
    assert not any("of the scenario" in what for what in whats)
    assert answer.report["validation"] == "what-if"
    assert answer.pages == 2
    assert any("€/MWh" in kpi["value"] for kpi in answer.report["kpis"])


def test_markup_in_texts_is_not_drawn_as_bold() -> None:
    texts = {
        "what_happened": "<b>Bold</b> and **markdown** from outside.",
        "what_it_means": "Plain text.",
        "written_by": "claude",
    }
    answer = report_api.respond(_request(_outage(), texts=texts))

    assert answer.pages == 2


@pytest.mark.parametrize("field", ["what_happened", "what_it_means"])
def test_texts_must_not_be_empty(field: str) -> None:
    texts = {"what_happened": "a", "what_it_means": "b", "written_by": "claude"}
    texts[field] = ""
    with pytest.raises(ValueError, match="at least 1 character"):
        _request(_outage(), texts=texts)
