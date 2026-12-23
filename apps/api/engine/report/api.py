"""`POST /v1/report/scenario`: the report of one stored scenario run (`scenario-report-v1`).

The engine stays stateless: the caller sends the stored run response, the event of the run with its
sources, and the two texts of "State and situation" (or none: then the rule texts are used). The
answer has the report content (the dict that the PDF is drawn from), the facts that a text writer
may use, the rule texts, and the PDF as base64 when `render_pdf` is true.

The web app calls it two times for a new report: first without the PDF, to get the facts for
Claude (`report-text-v1`, packages/ai), then with Claude's texts, to get the PDF. Code checks
each number of Claude's texts against the facts before the second call.
"""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.models import Assumption, EngineResponse
from engine.report import content, pdf, sop

EvidenceStatus = Literal["confirmed", "corroborated", "unverified", "disputed"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportSource(_Model):
    """One article of the event: only the outlet and the title are shown (CLAUDE.md §8)."""

    id: str = Field(min_length=1, max_length=20, description="ID of the source in the prompt.")
    outlet: str = Field(max_length=200)
    title: str = Field(max_length=500)
    tier: Annotated[int, Field(ge=1, le=3)] | None = Field(
        default=None, description="Reliability tier of the source: 1 official, 2 media, 3 other."
    )
    syndicated_copy: bool = Field(
        default=False, description="A syndicated copy never corroborates (CLAUDE.md §11)."
    )


class ReportEvent(_Model):
    """The event that the scenario was made from."""

    id: str | None = None
    headline: str = Field(max_length=500)
    summary: str = Field(default="", max_length=4000)
    evidence_status: EvidenceStatus | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    first_seen_at: datetime | None = None
    sources: list[ReportSource] = Field(default_factory=list, max_length=20)


class ReportTexts(_Model):
    """The two texts of "State and situation" and who wrote them."""

    what_happened: str = Field(min_length=1, max_length=1200)
    what_it_means: str = Field(min_length=1, max_length=1500)
    written_by: Literal["claude", "rules"]
    note: str | None = Field(
        default=None, max_length=300, description="One line under the texts: who wrote them, how."
    )


class RuleTexts(_Model):
    what_happened: str
    what_it_means: str


class ScenarioReportRequest(_Model):
    """Input of POST /v1/report/scenario."""

    run_id: str = Field(min_length=1, max_length=100, description="ID of the stored run.")
    run: dict[str, Any] = Field(
        description="The stored response of POST /v1/scenario/run, as the engine returned it."
    )
    calculated_at: datetime = Field(description="When the engine calculated the run.")
    issued_at: datetime = Field(description="When the report is issued.")
    event: ReportEvent | None = None
    texts: ReportTexts | None = Field(
        default=None, description='The texts of "State and situation". Null: the rule texts.'
    )
    render_pdf: bool = Field(default=True, description="False: only the content and the facts.")


class ScenarioReportResponse(EngineResponse):
    """Response of POST /v1/report/scenario."""

    model_version: str = content.REPORT_VERSION
    sop_version: str = sop.VERSION
    report_id: str = Field(description="GE-<year>-S<4 digits>, stable for one run.")
    filename: str
    report: dict[str, Any] = Field(description="The content of the report that the PDF shows.")
    facts: list[str] = Field(
        description="The facts that a text writer may use, each number as the report writes it."
    )
    rule_texts: RuleTexts
    pdf_base64: str | None = Field(description="The PDF (A4), base64. Null without render_pdf.")
    pages: int | None = None


def respond(body: ScenarioReportRequest) -> ScenarioReportResponse:
    event = body.event.model_dump() if body.event else None
    texts = body.texts.model_dump() if body.texts else None
    report, facts, rules = content.build(
        run_id=body.run_id,
        run=body.run,
        event=event,
        calculated_at=body.calculated_at,
        issued_at=body.issued_at,
        texts=texts,
    )
    encoded: str | None = None
    pages: int | None = None
    if body.render_pdf:
        data, pages = pdf.render(report)
        encoded = base64.b64encode(data).decode("ascii")
    return ScenarioReportResponse(
        assumptions=[
            Assumption(
                name="likelihood",
                value="none: a what-if is assumed to happen",
                source="sop-v1 escalation logic",
            ),
            Assumption(
                name="ics_rule",
                value="10,000 MWh unserved = ICS 3, any unserved = 2, overloads only = 1",
                source="scenario-report-v1 (rule of the reference app)",
            ),
            Assumption(
                name="sop_rulebook",
                value="GridEye_SOP_Rulebook.xlsx, draft: starting assumptions",
                source="team rulebook, not an approved Elia or 50Hertz procedure",
            ),
            Assumption(
                name="fire_spread_kmh",
                value=content.FIRE_SPREAD_KMH,
                unit="km/h",
                source="planning assumption (affected-v1)",
            ),
        ],
        report_id=str(report["id"]),
        filename=str(report["filename"]),
        report=report,
        facts=facts,
        rule_texts=RuleTexts(**rules),
        pdf_base64=encoded,
        pages=pages,
    )
