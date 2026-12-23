"""Stored conversations of the Scenario Builder: one row for each page ``/operations/scenarios/<id>``, private to its author."""

from __future__ import annotations

from sqlalchemy import cast, delete, desc, func, select
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import EngineRun, ScenarioChat
from .events import get_event
from .ids import encode, is_uuid

MAX_TURNS = 150
TITLE_MAX = 200


def _own(p: Principal):
    return (ScenarioChat.org_id == p.org_id, ScenarioChat.author_id == p.employee_id)


def _get(db: Session, p: Principal, chat_id: str) -> ScenarioChat | None:
    return db.scalar(select(ScenarioChat).where(*_own(p), ScenarioChat.id == chat_id.lower()))


def _z(dt) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _lines(turns: list) -> list[dict]:
    return [x for t in turns or [] if isinstance(t, dict) for x in t.get("events") or [] if isinstance(x, dict) and x.get("type") == "scenario"]


def _run_ids(turns: list) -> set[str]:
    return {x["answer"]["runId"] for x in _lines(turns) if isinstance(x.get("answer"), dict) and isinstance(x["answer"].get("runId"), str)}


def list_chats(db: Session, p: Principal, limit: int) -> dict:
    # Count the scenarios in the database: a turn holds whole results, so the lists do not load them.
    path = '$[*].events[*] ? (@.type == "scenario" && @.action == "created").id'
    created = func.jsonb_array_length(func.jsonb_path_query_array(ScenarioChat.turns, cast(path, JSONPATH)))
    heading = ScenarioChat.turns[0]["eventHeading"].astext
    rows = db.execute(select(ScenarioChat.id, ScenarioChat.title, heading, created, ScenarioChat.updated_at).where(*_own(p))
                      .order_by(desc(ScenarioChat.updated_at)).limit(limit)).all()
    return {"items": [{"id": i, "title": h or t, "fromEvent": h is not None, "scenarios": n, "updatedAt": _z(at)} for i, t, h, n, at in rows]}


def get_chat(db: Session, p: Principal, chat_id: str) -> dict | None:
    c = _get(db, p, chat_id)
    return {"id": c.id, "title": c.title, "eventId": encode("event", c.event_id) if c.event_id else None, "turns": c.turns} if c else None


def add_turn(db: Session, p: Principal, chat_id: str, turn: dict, event_id: str | None) -> bool:
    """Adds a turn; the first one makes the chat. False: the id is not a UUID or belongs to someone else."""
    if not is_uuid(chat_id):
        return False
    taken = db.scalar(select(ScenarioChat).where(ScenarioChat.id == chat_id.lower()).with_for_update())
    if taken and (taken.author_id != p.employee_id or taken.org_id != p.org_id):
        return False
    if taken:
        if len(taken.turns) < MAX_TURNS:
            taken.turns.append(turn)
            flag_modified(taken, "turns")
        taken.updated_at = utcnow()
    else:
        message = str(turn.get("message") or "") or "Scenario chat"
        e = get_event(db, p, event_id)
        db.add(ScenarioChat(id=chat_id.lower(), org_id=p.org_id, author_id=p.employee_id, event_id=e.id if e else None, turns=[turn],
                            title=message if len(message) <= TITLE_MAX else message[: TITLE_MAX - 1].rstrip() + "…"))
    db.commit()
    return True


def delete_chat(db: Session, p: Principal, chat_id: str) -> dict | None:
    """Deletes a chat with the runs that only this chat shows (their flows, market model and report go with them)."""
    c = _get(db, p, chat_id)
    if c is None:
        return None
    ids = _run_ids(c.turns)
    db.delete(c)
    db.flush()
    if ids:
        for turns in db.scalars(select(ScenarioChat.turns).where(*_own(p))):
            ids -= _run_ids(turns)
    n = db.execute(delete(EngineRun).where(EngineRun.org_id == p.org_id, EngineRun.author_id == p.employee_id, EngineRun.kind == "scenario_run",
                                           EngineRun.id.in_(ids))).rowcount if ids else 0
    db.commit()
    return {"runs": n}
