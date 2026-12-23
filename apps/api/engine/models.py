"""Shared response models (CLAUDE.md §7).

Every simulation response contains `engine_version`, `assumptions` (each value with its
source) and `data_origin: "model"`. Simulation response models subclass `EngineResponse`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.version import ENGINE_VERSION

# Source label for engine defaults. They are not Elia data (CLAUDE.md §7, "Defaults").
ILLUSTRATIVE_SCREENING_DEFAULT = "illustrative_screening_default"
# Source label for a value that the caller sent in the request.
SOURCE_REQUEST = "request"


class Assumption(BaseModel):
    """One input value that a result depends on, with the place it comes from."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, description="Name of the input, for example delay_months.")
    value: bool | int | float | str = Field(description="The value that the engine used.")
    unit: str | None = Field(
        default=None, description="Unit of the value, for example months or EUR. Null: no unit."
    )
    source: str = Field(
        min_length=1,
        description=(
            'Where the value comes from: "request" (the caller sent it), '
            '"illustrative_screening_default" (an engine default, not Elia data), '
            "or a citation of a public source."
        ),
    )


class EngineResponse(BaseModel):
    """Base of every simulation response."""

    model_config = ConfigDict(extra="forbid")

    engine_version: str = Field(
        default=ENGINE_VERSION, description="Version of the engine that made this result."
    )
    data_origin: Literal["model"] = Field(
        default="model",
        description="Engine results are model output, never live or reference data.",
    )
    assumptions: list[Assumption] = Field(
        description="Every input value that the result depends on, each with its source."
    )


class HealthResponse(BaseModel):
    """Answer of GET /health."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    engine_version: str
