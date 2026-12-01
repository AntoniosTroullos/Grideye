"""Structured extraction from meeting notes and colleague answers.

Rule-based by default (deterministic, explainable); the employee always reviews and edits
the result before it is confirmed into the knowledge base. When an LLM is configured the
same schema is filled by Claude with structured outputs (see ``extract_with_llm``).
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..intel.entities import EntityLinker
from ..intel.text import sentences

_PATTERNS = {
    "commitments": [r"\b(will|committed to|agreed to|promised|commits? to|shall)\b"],
    "open_questions": [r"\?", r"\b(unclear|unknown|open question|to be confirmed|tbc|not confirmed|could not confirm)\b"],
    "follow_ups": [r"\b(follow[- ]up|action:|next step|to do|send|schedule|we need to|i will)\b"],
    "opportunities": [r"\b(opportunit|interest(ed)? in|potential (partnership|collaboration)|joint)\b"],
    "risks": [r"\b(risk|delay|shortage|concern|penalt|termination|exposure)\b"],
}
_DATE = re.compile(r"\b(\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}|Q[1-4] \d{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}|\d{4}-\d{2}-\d{2})\b")
TOPIC_WORDS = ["contract", "change of control", "delivery", "production slot", "price", "warranty", "insurance", "capacity", "qualification", "ownership", "R&D", "pilot", "tariff", "permit", "lead time", "quality"]


def extract(db: Session, org_id: int, text: str, participants: list[str] | None = None) -> dict:
    linker = EntityLinker(db, org_id)
    linked = linker.link(text, "general")
    out: dict = {
        "company": linked[0].company.name if linked else None,
        "company_id": linked[0].company.id if linked else None,
        "companies_mentioned": [lc.company.name for lc in linked],
        "participants": participants or [],
        "topics": [w for w in TOPIC_WORDS if w.lower() in text.lower()],
        "findings": [], "open_questions": [], "commitments": [], "follow_ups": [], "opportunities": [], "risks": [],
        "dates": sorted(set(_DATE.findall(text))),
        "extracted_by": "rules-v1",
    }
    for s in sentences(text) or [text.strip()]:
        low = s.lower()
        placed = False
        for key in ("open_questions", "commitments", "follow_ups", "opportunities", "risks"):
            if any(re.search(pat, low) for pat in _PATTERNS[key]):
                out[key].append(s.strip())
                placed = True
                break
        if not placed and len(s) > 25:
            out["findings"].append(s.strip())
    return out


ENTRY_TYPES = {"findings": "finding", "open_questions": "open_question", "commitments": "commitment", "follow_ups": "follow_up", "opportunities": "opportunity", "risks": "risk"}
