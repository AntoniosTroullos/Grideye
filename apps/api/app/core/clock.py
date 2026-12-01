from __future__ import annotations

import os
from datetime import UTC, datetime


def utcnow() -> datetime:
    """Wall clock, overridable for replayable demos and tests (GRIDEYE_FROZEN_NOW=ISO time)."""
    frozen = os.environ.get("GRIDEYE_FROZEN_NOW")
    if frozen:
        return datetime.fromisoformat(frozen).astimezone(UTC)
    return datetime.now(UTC)
