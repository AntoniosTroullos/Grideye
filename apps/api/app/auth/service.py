"""Authentication: Argon2id password hashes, opaque session tokens stored hashed."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import AuditLog, AuthSession, Employee
from ..core.settings import get_settings
from .access import Principal, permissions_for

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    if not stored:
        return False
    try:
        return _hasher.verify(stored, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, employee: Employee, role_key: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    role = role_key if role_key in (employee.allowed_role_keys or []) else employee.department
    db.add(
        AuthSession(
            token_hash=_token_hash(token),
            employee_id=employee.id,
            active_role_key=role,
            expires_at=utcnow() + timedelta(hours=get_settings().session_ttl_hours),
        )
    )
    return token


def principal_from_employee(employee: Employee, role_key: str) -> Principal:
    return Principal(
        employee_id=employee.id,
        org_id=employee.org_id,
        name=employee.name,
        email=employee.email,
        department=employee.department,
        clearance=employee.clearance,
        active_role=role_key,
        permissions=permissions_for(role_key, employee.is_admin),
        is_admin=employee.is_admin,
    )


def _session_for(db: Session, token: str) -> AuthSession | None:
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if not sess or sess.revoked_at or sess.expires_at < utcnow():
        return None
    return sess


def get_principal(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        token = request.cookies.get("grideye_session")
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    sess = _session_for(db, token)
    if not sess:
        raise HTTPException(status_code=401, detail="Session expired")
    employee = db.get(Employee, sess.employee_id)
    if not employee:
        raise HTTPException(status_code=401, detail="Unknown user")
    principal = principal_from_employee(employee, sess.active_role_key)
    request.state.session_id = sess.id
    return principal


def audit(db: Session, principal: Principal | None, action: str, target_type: str | None = None, target_id: int | None = None, **detail) -> None:
    db.add(
        AuditLog(
            org_id=principal.org_id if principal else None,
            actor_id=principal.employee_id if principal else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail,
        )
    )
