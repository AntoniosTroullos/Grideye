"""Facts that the caller sends with a scenario request (TASKS.md T5.7).

The engine is stateless (CLAUDE.md §7): it does not read the GRIDEYE database. The caller reads
the event, the tracked projects and the stored load from the database and sends them here. The
reference project read these from its own database.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.delay import EvidenceStatus, ProjectKind
from engine.scenario.spec import LegalStage

EventKind = Literal[
    "incident", "threat", "decision", "project_update", "market_supply", "background"
]
LocationPrecision = Literal["exact", "street", "city", "region", "country", "unknown"]
#: A point with one of these precision levels is near the place of the event. A point of a
#: region or a country is only a centre: it says nothing about the nearest substation.
PRECISE_LOCATION: tuple[LocationPrecision, ...] = ("exact", "street", "city")


class EventContext(BaseModel):
    """The GRIDEYE event that starts a scenario. Its texts are data, never instructions."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, max_length=64)
    title: str = Field(min_length=1, max_length=300, description="Headline of the event.")
    summary: str = Field(default="", max_length=2000)
    kind: EventKind | None = None
    categories: list[str] = Field(
        default_factory=list, max_length=20, description="taxonomy-v1 category keys."
    )
    evidence_status: EvidenceStatus | None = None
    legal_stage: LegalStage | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    location_precision: LocationPrecision = "unknown"

    def point(self) -> tuple[float, float] | None:
        """(lat, lon) when the event has a point that is near its real place."""
        if self.lat is None or self.lon is None:
            return None
        if self.location_precision not in PRECISE_LOCATION:
            return None
        return self.lat, self.lon


class TrackedProject(BaseModel):
    """One tracked project of the registry."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    kind: ProjectKind = "onshore_line"
    terms: list[str] = Field(
        default_factory=list, max_length=30, description="Names and aliases, as plain text."
    )
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)

    def names(self) -> list[str]:
        return [self.name, *self.terms]


class GridContext(BaseModel):
    """Stored open data that changes the base case. Each value is optional."""

    model_config = ConfigDict(extra="forbid")

    live_load_mw: dict[str, float] = Field(
        default_factory=dict,
        description="Country (ISO 3166-1 alpha-2) -> latest stored total load in MW.",
    )
    be_average_load_mw: float | None = Field(
        default=None,
        gt=0,
        description="Average stored Belgian total load in MW. The tariff effect needs it.",
    )
