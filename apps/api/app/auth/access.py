"""Server-side authorization: role permissions, clearance and record-level access.

Rules (documented in docs/ARCHITECTURE.md#security):

1. Organization isolation: every query is scoped to ``principal.org_id``.
2. Sensitivity ladder: public < internal < confidential < restricted. A record is
   readable only if its sensitivity <= the employee's clearance.
3. Department allow-list: if a record names ``allowed_departments``, the employee's
   home department must be in it (authors and meeting participants are always allowed).
4. Permissions come from the *active* role (the demo role selector), and a user can only
   activate roles listed in ``Employee.allowed_role_keys``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import and_, any_, false, or_
from sqlalchemy.sql import ColumnElement

SENSITIVITY_ORDER = ["public", "internal", "confidential", "restricted"]


def level(sensitivity: str | None) -> int:
    try:
        return SENSITIVITY_ORDER.index(sensitivity or "internal")
    except ValueError:
        return SENSITIVITY_ORDER.index("restricted")


@dataclass
class Principal:
    employee_id: int
    org_id: int
    name: str
    email: str
    department: str
    clearance: str
    active_role: str
    permissions: set[str] = field(default_factory=set)
    is_admin: bool = False

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise HTTPException(status_code=403, detail=f"Missing permission: {permission}")

    @property
    def clearance_level(self) -> int:
        return level(self.clearance)

    def allowed_levels(self) -> list[str]:
        return SENSITIVITY_ORDER[: self.clearance_level + 1]

    def can_read(self, sensitivity: str | None, allowed_departments: list[str] | None = None, *, author_id: int | None = None, participant_ids: set[int] | None = None) -> bool:
        if author_id is not None and author_id == self.employee_id:
            return True
        if participant_ids and self.employee_id in participant_ids:
            return True
        if level(sensitivity) > self.clearance_level:
            return False
        if allowed_departments and self.department not in allowed_departments:
            return False
        return True


def record_filter(principal: Principal, model, *, author_col: str | None = "author_id") -> ColumnElement[bool]:
    """SQL predicate equivalent to ``Principal.can_read`` for models with
    ``sensitivity`` / ``allowed_departments`` columns."""
    sens = getattr(model, "sensitivity")
    clauses = [sens.in_(principal.allowed_levels())]
    depts = getattr(model, "allowed_departments", None)
    if depts is not None:
        clauses.append(or_(depts == [], depts.is_(None), any_(depts) == principal.department))
    readable = and_(*clauses)
    if author_col and hasattr(model, author_col):
        readable = or_(readable, getattr(model, author_col) == principal.employee_id)
    return and_(getattr(model, "org_id") == principal.org_id, readable) if hasattr(model, "org_id") else readable


def deny() -> ColumnElement[bool]:
    return false()


# --- Role -> permission matrix ---------------------------------------------------

ALL_ROLE_KEYS = ["market_intel", "strategy_finance", "grid_engineering", "regulatory", "executive", "innovation"]

BASE_PERMISSIONS = {
    "events:read",
    "companies:read",
    "map:read",
    "research:use",
    "knowledge:read",
    "knowledge:contribute",
    "meetings:read",
    "reports:create",
    "alerts:read",
    "briefing:read",
    "scenarios:read",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "market_intel": BASE_PERMISSIONS | {"opportunities:manage", "partners:discover", "scenarios:create"},
    "strategy_finance": BASE_PERMISSIONS | {"finance:calculate", "scenarios:create", "opportunities:manage", "partners:discover"},
    "grid_engineering": BASE_PERMISSIONS | {"engineering:run", "scenarios:create", "procurement:read"},
    "regulatory": BASE_PERMISSIONS | {"regulatory:manage", "scenarios:create"},
    "executive": BASE_PERMISSIONS | {"finance:calculate", "engineering:run", "scenarios:create", "procurement:read", "opportunities:manage", "partners:discover", "alerts:escalate"},
    "innovation": BASE_PERMISSIONS | {"scenarios:create", "partners:discover", "opportunities:manage"},
}

ADMIN_PERMISSIONS = {"sources:manage", "ingestion:run", "audit:read", "demo:reset"}

PERMISSION_DESCRIPTIONS = {
    "events:read": "Read external intelligence events and sources",
    "companies:read": "Read company profiles",
    "map:read": "Use the global intelligence map",
    "research:use": "Use the AI research assistant",
    "knowledge:read": "Read internal knowledge within clearance",
    "knowledge:contribute": "Submit meeting notes and answer knowledge requests",
    "meetings:read": "Read meetings within clearance",
    "reports:create": "Create and share intelligence reports",
    "alerts:read": "Receive and acknowledge alerts",
    "alerts:escalate": "Escalate alerts",
    "briefing:read": "Generate personal briefings",
    "scenarios:read": "Read strategic scenarios",
    "scenarios:create": "Create strategic scenarios",
    "finance:calculate": "Run deterministic financial calculations",
    "engineering:run": "Run engineering network scenarios",
    "procurement:read": "Read supplier and procurement exposure",
    "regulatory:manage": "Manage compliance actions",
    "opportunities:manage": "Manage opportunities",
    "partners:discover": "Run partner discovery",
    "sources:manage": "Manage ingestion sources",
    "ingestion:run": "Trigger ingestion runs and demo replay",
    "audit:read": "Read audit logs",
    "demo:reset": "Reset the demonstration dataset",
}


def permissions_for(role_key: str, is_admin: bool) -> set[str]:
    perms = set(ROLE_PERMISSIONS.get(role_key, BASE_PERMISSIONS))
    if is_admin:
        perms |= ADMIN_PERMISSIONS
    return perms
