"""Ids of the web app. Its pages use UUIDs in their addresses; the database has integer ids. An integer id becomes a UUID
with a prefix for its type, and back, so a document id never opens an event."""

from __future__ import annotations

import re
from uuid import UUID

PREFIX = {"event": "e0000001", "document": "d0000001", "source": "50000001", "alert": "a0000001", "delivery": "d0000002"}
_SHAPE = re.compile(r"^([0-9a-f]{8})-0000-4000-8000-([0-9a-f]{12})$")


def encode(kind: str, value: int) -> str:
    return f"{PREFIX[kind]}-0000-4000-8000-{value:012x}"


def decode(kind: str, value: str | None) -> int | None:
    """The integer id, or None when the text is not an id of this type."""
    m = _SHAPE.match((value or "").lower())
    if not m or m.group(1) != PREFIX[kind]:
        return None
    n = int(m.group(2), 16)
    return n if 0 < n <= 2_147_483_647 else None


def is_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value.lower()
    except ValueError:
        return False
