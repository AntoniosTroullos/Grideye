"""Company entity linking by name/alias with simple role detection."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.models import Company

ACQ_VERBS = r"(acquires?|acquired|to acquire|buys?|bought|to buy|takes? over|agreed to purchase|completes? (the )?acquisition of)"
PARTNER_VERBS = r"(partners? with|signs? .*?(agreement|mou|memorandum) with|joint venture with|teams? up with)"
SUPPLY_VERBS = r"(awarded|selects?|selected|orders?|ordered) .*?(to|from)?"


@dataclass
class LinkedCompany:
    company: Company
    first_pos: int
    role: str = "mentioned"


class EntityLinker:
    def __init__(self, db: Session, org_id: int):
        self.companies = list(db.scalars(select(Company).where(Company.org_id == org_id)))
        self._patterns: list[tuple[re.Pattern, Company]] = []
        for c in self.companies:
            names = sorted({c.name, *(c.aliases or [])}, key=len, reverse=True)
            for n in names:
                if len(n) < 3:
                    continue
                flags = 0 if n.isupper() and len(n) <= 5 else re.I  # short acronyms must match case
                self._patterns.append((re.compile(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", flags), c))

    def link(self, text: str, event_type: str) -> list[LinkedCompany]:
        found: dict[int, LinkedCompany] = {}
        for pat, c in self._patterns:
            m = pat.search(text)
            if m and (c.id not in found or m.start() < found[c.id].first_pos):
                found[c.id] = LinkedCompany(company=c, first_pos=m.start())
        linked = sorted(found.values(), key=lambda lc: lc.first_pos)
        if not linked:
            return []
        lead = text[:400]
        if event_type == "acquisition":
            m = re.search(ACQ_VERBS, lead, re.I)
            if m:
                before = [lc for lc in linked if lc.first_pos < m.start()]
                after = [lc for lc in linked if lc.first_pos > m.start()]
                passive = re.match(r"\s*by\b", lead[m.end():], re.I) is not None or "to be acquired" in lead[max(0, m.start() - 12): m.end()].lower()
                first_role, second_role = ("target", "acquirer") if passive else ("acquirer", "target")
                if before:
                    before[-1].role = first_role
                if after:
                    after[0].role = second_role
        elif event_type == "partnership":
            for lc in linked[:2]:
                lc.role = "partner"
        elif event_type in ("contract_award", "supply_disruption"):
            for lc in linked:
                if lc.company.company_type in ("supplier", "manufacturer"):
                    lc.role = "supplier"
        if all(lc.role == "mentioned" for lc in linked):
            linked[0].role = "subject"
        return linked
