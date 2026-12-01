"""Organizational memory: meetings, notes (extract -> review -> confirm), knowledge requests, experts."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from ..ai.tools import CitationRegistry, ToolContext, get_employee_expertise
from ..alerts.engine import notify
from ..auth.access import Principal, record_filter
from ..auth.service import audit, get_principal, principal_from_employee
from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import (
    Company,
    Employee,
    FollowUpTask,
    KnowledgeEntry,
    KnowledgeRequest,
    Meeting,
    MeetingNote,
    MeetingParticipant,
    Notification,
    Watchlist,
    WatchlistItem,
)
from ..knowledge.extract import ENTRY_TYPES, extract
from .common import employee_summary, iso, meeting_summary

router = APIRouter(tags=["knowledge"])


def _meeting_access(db: Session, p: Principal, m: Meeting) -> bool:
    part = {mp.employee_id for mp in m.participants if mp.employee_id}
    return m.org_id == p.org_id and p.can_read(m.sensitivity, m.allowed_departments, participant_ids=part)


@router.get("/meetings")
def list_meetings(scope: str = "mine", days_back: int = 120, days_ahead: int = 30, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("meetings:read")
    now = utcnow()
    stmt = select(Meeting).where(Meeting.org_id == p.org_id, Meeting.starts_at >= now - timedelta(days=days_back), Meeting.starts_at <= now + timedelta(days=days_ahead))
    if scope == "mine":
        stmt = stmt.where(Meeting.id.in_(select(MeetingParticipant.meeting_id).where(MeetingParticipant.employee_id == p.employee_id)))
    out = []
    for m in db.scalars(stmt.order_by(Meeting.starts_at)):
        if not _meeting_access(db, p, m):
            continue
        notes = db.scalars(select(MeetingNote).where(MeetingNote.meeting_id == m.id)).all()
        needs_note = m.ends_at < now and p.employee_id in {mp.employee_id for mp in m.participants} and not any(n.status == "confirmed" for n in notes)
        out.append(meeting_summary(db, m) | {"note_status": [n.status for n in notes], "needs_note": needs_note})
    return out


@router.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    m = db.get(Meeting, meeting_id)
    if not m or not _meeting_access(db, p, m):
        raise HTTPException(404, "Meeting not found")
    part = {mp.employee_id for mp in m.participants if mp.employee_id}
    notes = [{"id": n.id, "author": db.get(Employee, n.author_id).name, "author_id": n.author_id, "raw_text": n.raw_text, "extracted": n.extracted, "status": n.status, "created_at": iso(n.created_at), "input_mode": n.input_mode}
             for n in db.scalars(select(MeetingNote).where(MeetingNote.meeting_id == m.id).order_by(MeetingNote.created_at)) if p.can_read(n.sensitivity, None, author_id=n.author_id, participant_ids=part)]
    return meeting_summary(db, m) | {"notes": notes, "is_participant": p.employee_id in part}


@router.post("/meetings/{meeting_id}/complete")
def complete_meeting(meeting_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Mark a meeting completed and prompt participants for a knowledge-capture note."""
    m = db.get(Meeting, meeting_id)
    if not m or not _meeting_access(db, p, m):
        raise HTTPException(404, "Meeting not found")
    m.status = "completed"
    for mp in m.participants:
        if mp.employee_id:
            notify(db, org_id=p.org_id, employee_id=mp.employee_id, kind="meeting_followup", title=f"Capture notes: {m.title}", body="Add a text or voice note; GRIDEYE will extract findings for you to confirm.", link=f"/meetings/{m.id}", reason="meeting participant")
    audit(db, p, "meeting.complete", "meeting", m.id)
    db.commit()
    return {"ok": True}


class NoteIn(BaseModel):
    text: str
    input_mode: str = "text"


@router.post("/meetings/{meeting_id}/notes")
def submit_note(meeting_id: int, body: NoteIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("knowledge:contribute")
    m = db.get(Meeting, meeting_id)
    if not m or not _meeting_access(db, p, m):
        raise HTTPException(404, "Meeting not found")
    if len(body.text.strip()) < 10:
        raise HTTPException(422, "Note is too short")
    names = [db.get(Employee, mp.employee_id).name for mp in m.participants if mp.employee_id]
    ex = extract(db, p.org_id, body.text[:20000], names)
    if not ex["company_id"] and m.company_id:
        c = db.get(Company, m.company_id)
        ex["company"], ex["company_id"] = c.name, c.id
    n = MeetingNote(meeting_id=m.id, author_id=p.employee_id, raw_text=body.text[:20000], input_mode=body.input_mode, extracted=ex, status="pending_review", sensitivity=m.sensitivity, data_origin="user")
    db.add(n)
    audit(db, p, "note.submit", "meeting", m.id)
    db.commit()
    return {"id": n.id, "extracted": ex, "status": n.status}


class NoteUpdate(BaseModel):
    extracted: dict


@router.put("/notes/{note_id}")
def edit_note(note_id: int, body: NoteUpdate, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    n = db.get(MeetingNote, note_id)
    if not n or n.author_id != p.employee_id or n.status != "pending_review":
        raise HTTPException(404, "Editable note not found")
    n.extracted = body.extracted | {"edited_by_author": True}
    db.commit()
    return {"id": n.id, "extracted": n.extracted}


@router.post("/notes/{note_id}/confirm")
def confirm_note(note_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    n = db.get(MeetingNote, note_id)
    if not n or n.author_id != p.employee_id or n.status != "pending_review":
        raise HTTPException(404, "Note awaiting confirmation not found")
    m = db.get(Meeting, n.meeting_id)
    ex = n.extracted or {}
    company_id = ex.get("company_id") or m.company_id
    created = 0
    for key, etype in ENTRY_TYPES.items():
        for item in ex.get(key, []) or []:
            if not str(item).strip():
                continue
            db.add(KnowledgeEntry(org_id=p.org_id, company_id=company_id, project_id=m.project_id, entry_type=etype, content=str(item)[:2000], author_id=p.employee_id,
                                  source_type="meeting_note", source_id=n.id, sensitivity=n.sensitivity, allowed_departments=m.allowed_departments or [], data_origin="user"))
            created += 1
            if etype == "follow_up":
                db.add(FollowUpTask(org_id=p.org_id, assignee_id=p.employee_id, title=str(item)[:400], due_date=(utcnow() + timedelta(days=7)).date(), company_id=company_id, meeting_id=m.id, source="meeting_note"))
    n.status, n.confirmed_at = "confirmed", utcnow()
    audit(db, p, "note.confirm", "meeting_note", n.id, entries=created)
    db.commit()
    return {"status": "confirmed", "knowledge_entries_created": created}


@router.get("/knowledge")
def list_knowledge(company_id: int | None = None, q: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("knowledge:read")
    stmt = select(KnowledgeEntry).where(record_filter(p, KnowledgeEntry))
    if company_id:
        stmt = stmt.where(KnowledgeEntry.company_id == company_id)
    if q:
        stmt = stmt.where(KnowledgeEntry.content.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(desc(KnowledgeEntry.created_at)).limit(200)).all()
    out = []
    for k in rows:
        a = db.get(Employee, k.author_id) if k.author_id else None
        c = db.get(Company, k.company_id) if k.company_id else None
        out.append({"id": k.id, "type": k.entry_type, "content": k.content, "company_id": k.company_id, "company": c.name if c else None, "author": a.name if a else None,
                    "created_at": iso(k.created_at), "sensitivity": k.sensitivity, "source_type": k.source_type, "data_origin": k.data_origin})
    return out


@router.get("/experts")
def experts(topic: str = "", company_id: int | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    c = db.get(Company, company_id) if company_id else None
    found = get_employee_expertise(ToolContext(db, p, CitationRegistry()), topic=topic, company=c.name if c else None)
    return [{"id": x["employee_id"], **x} for x in found.get("experts", [])]


@router.get("/employees")
def employees(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return [employee_summary(e) for e in db.scalars(select(Employee).where(Employee.org_id == p.org_id).order_by(Employee.name))]


# ---------------------------------------------------------------- knowledge requests


class KRIn(BaseModel):
    recipient_id: int
    question: str
    company_id: int | None = None
    gap_description: str = ""
    rationale: str = ""
    send: bool = True


def _kr_dict(db: Session, k: KnowledgeRequest) -> dict:
    req, rec = db.get(Employee, k.requester_id), db.get(Employee, k.recipient_id)
    c = db.get(Company, k.company_id) if k.company_id else None
    return {"id": k.id, "requester": employee_summary(req), "recipient": employee_summary(rec), "company_id": k.company_id, "company": c.name if c else None, "question": k.question,
            "gap_description": k.gap_description, "rationale": k.rationale, "status": k.status, "answer": k.answer, "extracted": k.extracted, "created_at": iso(k.created_at),
            "sent_at": iso(k.sent_at), "answered_at": iso(k.answered_at), "confirmed_at": iso(k.confirmed_at)}


@router.get("/knowledge-requests")
def list_krs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = db.scalars(select(KnowledgeRequest).where(KnowledgeRequest.org_id == p.org_id, or_(KnowledgeRequest.requester_id == p.employee_id, KnowledgeRequest.recipient_id == p.employee_id)).order_by(desc(KnowledgeRequest.created_at))).all()
    return {"incoming": [_kr_dict(db, k) for k in rows if k.recipient_id == p.employee_id], "outgoing": [_kr_dict(db, k) for k in rows if k.requester_id == p.employee_id]}


@router.post("/knowledge-requests")
def create_kr(body: KRIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("knowledge:contribute")
    rec = db.get(Employee, body.recipient_id)
    if not rec or rec.org_id != p.org_id or rec.id == p.employee_id:
        raise HTTPException(422, "Invalid recipient")
    if len(body.question.strip()) < 8:
        raise HTTPException(422, "Question is too short")
    k = KnowledgeRequest(org_id=p.org_id, requester_id=p.employee_id, recipient_id=rec.id, company_id=body.company_id, question=body.question.strip()[:2000],
                         gap_description=body.gap_description[:2000], rationale=body.rationale[:1000], status="draft")
    db.add(k)
    db.flush()
    if body.send:
        _send(db, p, k)
    audit(db, p, "knowledge_request.create", "knowledge_request", k.id, sent=body.send)
    db.commit()
    return _kr_dict(db, k)


def _send(db: Session, p: Principal, k: KnowledgeRequest):
    k.status, k.sent_at = "sent", utcnow()
    c = db.get(Company, k.company_id) if k.company_id else None
    notify(db, org_id=p.org_id, employee_id=k.recipient_id, kind="knowledge_request", title=f"{p.name} asks you about {c.name if c else 'a knowledge gap'}",
           body=k.question, link=f"/knowledge?request={k.id}", reason="identified as having relevant knowledge")


@router.post("/knowledge-requests/{kr_id}/send")
def send_kr(kr_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    k = db.get(KnowledgeRequest, kr_id)
    if not k or k.requester_id != p.employee_id or k.status != "draft":
        raise HTTPException(404, "Draft not found")
    _send(db, p, k)
    db.commit()
    return _kr_dict(db, k)


class AnswerIn(BaseModel):
    answer: str


@router.post("/knowledge-requests/{kr_id}/answer")
def answer_kr(kr_id: int, body: AnswerIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    k = db.get(KnowledgeRequest, kr_id)
    if not k or k.recipient_id != p.employee_id or k.status not in ("sent", "answered"):
        raise HTTPException(404, "Open request not found")
    if len(body.answer.strip()) < 5:
        raise HTTPException(422, "Answer is too short")
    k.answer = body.answer.strip()[:5000]
    ex = extract(db, p.org_id, k.answer)
    ex["answer_summary"] = k.answer[:600]
    k.extracted = ex
    k.status, k.answered_at = "answered", utcnow()
    audit(db, p, "knowledge_request.answer", "knowledge_request", k.id)
    db.commit()
    return _kr_dict(db, k)


class ConfirmIn(BaseModel):
    content: str | None = None  # answerer may edit the knowledge entry text before confirming
    sensitivity: str = "internal"


@router.post("/knowledge-requests/{kr_id}/confirm")
def confirm_kr(kr_id: int, body: ConfirmIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """The answering colleague confirms the extracted knowledge; it updates the company profile and notifies the requester."""
    k = db.get(KnowledgeRequest, kr_id)
    if not k or k.recipient_id != p.employee_id or k.status != "answered":
        raise HTTPException(404, "Answered request not found")
    content = (body.content or k.answer or "").strip()
    q = k.question.rstrip("?")
    db.add(KnowledgeEntry(org_id=p.org_id, company_id=k.company_id, entry_type="answer", content=f"Q: {q}? A: {content}"[:3000], author_id=p.employee_id, source_type="knowledge_request",
                          source_id=k.id, sensitivity=body.sensitivity if body.sensitivity in ("internal", "confidential") else "internal", data_origin="user"))
    # Close matching open questions so gap detection reflects the new knowledge.
    for oq in db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.company_id == k.company_id, KnowledgeEntry.entry_type == "open_question", KnowledgeEntry.resolved.is_(False))):
        if oq.content.lower()[:40] in k.question.lower() or k.question.lower()[:40] in oq.content.lower():
            oq.resolved = True
    k.status, k.confirmed_at = "confirmed", utcnow()
    c = db.get(Company, k.company_id) if k.company_id else None
    notify(db, org_id=p.org_id, employee_id=k.requester_id, kind="knowledge_answer", title=f"{p.name} answered your question" + (f" on {c.name}" if c else ""),
           body=content[:500], link=f"/companies/{k.company_id}" if k.company_id else "/knowledge", reason="you asked this question")
    # Colleagues who follow this company and are cleared for the entry get an enriched update.
    sens = body.sensitivity if body.sensitivity in ("internal", "confidential") else "internal"
    if c:
        followers = db.scalars(select(Watchlist.employee_id).join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
                               .where(WatchlistItem.item_type == "company", WatchlistItem.item_id == c.id)).all()
        for emp_id in set(followers) - {p.employee_id, k.requester_id}:
            emp = db.get(Employee, emp_id)
            if emp and emp.org_id == p.org_id and principal_from_employee(emp, emp.department).can_read(sens):
                notify(db, org_id=p.org_id, employee_id=emp_id, kind="knowledge_update", title=f"New internal knowledge on {c.name}",
                       body=f"{p.name} confirmed: {content[:300]}", link=f"/companies/{c.id}", reason=f"you follow {c.name}")
    audit(db, p, "knowledge_request.confirm", "knowledge_request", k.id)
    db.commit()
    return _kr_dict(db, k)


@router.post("/knowledge-requests/{kr_id}/decline")
def decline_kr(kr_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    k = db.get(KnowledgeRequest, kr_id)
    if not k or k.recipient_id != p.employee_id or k.status != "sent":
        raise HTTPException(404, "Open request not found")
    k.status = "declined"
    notify(db, org_id=p.org_id, employee_id=k.requester_id, kind="knowledge_answer", title=f"{p.name} could not answer your question", body=k.question, link="/knowledge", reason="you asked this question")
    db.commit()
    return _kr_dict(db, k)


@router.get("/follow-ups")
def follow_ups(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return [{"id": t.id, "title": t.title, "due_date": t.due_date.isoformat() if t.due_date else None, "status": t.status, "company_id": t.company_id, "meeting_id": t.meeting_id, "source": t.source}
            for t in db.scalars(select(FollowUpTask).where(FollowUpTask.assignee_id == p.employee_id).order_by(FollowUpTask.status, FollowUpTask.due_date))]


@router.post("/follow-ups/{task_id}/done")
def done_task(task_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    t = db.get(FollowUpTask, task_id)
    if not t or t.assignee_id != p.employee_id:
        raise HTTPException(404, "Task not found")
    t.status = "done" if t.status == "open" else "open"
    db.commit()
    return {"status": t.status}


_ = Notification  # imported for type completeness
