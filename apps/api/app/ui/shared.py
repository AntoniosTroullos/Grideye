"""One copy of the event list and of the map for all visitors, so that the database sends the rows once and not once per person.

Before a copy is used, the database is asked for a short fingerprint of the data behind it (one line, not the rows). A copy
with another fingerprint is never shown, so a page is as new as without the copy. A copy belongs to one organization and one role,
and holds nothing of a person: the scenarios of the person are added to each answer (ui/events.py).

The copies are in the memory of the server process. A new process starts empty and reads the rows once.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable
from threading import Lock

from sqlalchemy import String, cast, column, func, literal_column, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from ..core.models import Event, Source, SourceDocument

MAX_COPIES = 64

_copies: OrderedDict[Hashable, tuple[str, dict]] = OrderedDict()
_lock = Lock()


def _digest(*parts, order):
    return func.md5(func.coalesce(func.string_agg(func.concat_ws(":", *parts), aggregate_order_by(literal_column("','"), order)), ""))


def fingerprint(db: Session, org_id: int, in_window) -> str:
    """Changes with every insert, update or delete of an event or an item (xmin is the last transaction that wrote the row),
    when an event leaves the time window, and when a source is renamed or switched. The fetch times of a source do not count."""
    events = select(_digest(Event.id, cast(column("xmin", _selectable=Event.__table__), String), in_window, order=Event.id)).where(Event.org_id == org_id)
    documents = select(_digest(SourceDocument.id, cast(column("xmin", _selectable=SourceDocument.__table__), String), order=SourceDocument.id)).where(
        SourceDocument.org_id == org_id)
    sources = select(_digest(Source.id, Source.name, Source.adapter, Source.is_active, order=Source.id)).where(Source.org_id == org_id)
    return "|".join(db.execute(select(events.scalar_subquery(), documents.scalar_subquery(), sources.scalar_subquery())).one())


def shared(key: Hashable, version: str, build: Callable[[], dict]) -> dict:
    """The copy of ``key`` when it still has this version, else a new one. The caller must not change the result."""
    with _lock:
        found = _copies.get(key)
        if found and found[0] == version:
            _copies.move_to_end(key)
            return found[1]
    value = build()
    with _lock:
        _copies[key] = (version, value)
        _copies.move_to_end(key)
        while len(_copies) > MAX_COPIES:
            _copies.popitem(last=False)
    return value


def clear() -> None:
    with _lock:
        _copies.clear()
