from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, create_session, get_principal, verify_password
from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import AuthSession, Employee, Notification, Role
from ..intel.implications import ROLE_LABELS

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str
    role: str | None = None


class RoleIn(BaseModel):
    role: str


def me_payload(db: Session, p: Principal) -> dict:
    e = db.get(Employee, p.employee_id)
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.employee_id == p.employee_id, Notification.read_at.is_(None))) or 0
    critical = db.scalar(select(func.count()).select_from(Notification).where(Notification.employee_id == p.employee_id, Notification.priority == "P0", Notification.acknowledged_at.is_(None), Notification.kind == "alert")) or 0
    return {
        "id": e.id, "name": e.name, "email": e.email, "title": e.title, "department": e.department, "clearance": e.clearance,
        "active_role": p.active_role, "active_role_label": ROLE_LABELS.get(p.active_role, p.active_role),
        "allowed_roles": [{"key": k, "label": ROLE_LABELS.get(k, k)} for k in (e.allowed_role_keys or [e.department])],
        "permissions": sorted(p.permissions), "is_admin": e.is_admin, "unread_notifications": unread, "open_critical_alerts": critical,
        "data_origin": e.data_origin,
    }


@router.post("/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    e = db.scalar(select(Employee).where(func.lower(Employee.email) == body.email.strip().lower()))
    if not e or not verify_password(e.password_hash, body.password):
        audit(db, None, "auth.login_failed", detail_email=body.email[:200])
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_session(db, e, body.role)
    from ..auth.service import principal_from_employee

    p = principal_from_employee(e, body.role if body.role in (e.allowed_role_keys or []) else e.department)
    audit(db, p, "auth.login", "employee", e.id)
    db.commit()
    response.headers["x-session-token"] = token
    return {"token": token, "user": me_payload(db, p)}


@router.post("/logout")
def logout(request: Request, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    s = db.get(AuthSession, request.state.session_id)
    if s:
        s.revoked_at = utcnow()
    audit(db, p, "auth.logout")
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return me_payload(db, p)


@router.post("/role")
def switch_role(body: RoleIn, request: Request, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    e = db.get(Employee, p.employee_id)
    if body.role not in (e.allowed_role_keys or []):
        raise HTTPException(status_code=403, detail="You are not authorized for this role")
    s = db.get(AuthSession, request.state.session_id)
    s.active_role_key = body.role
    audit(db, p, "auth.role_switch", detail_role=body.role)
    db.commit()
    from ..auth.service import principal_from_employee

    return me_payload(db, principal_from_employee(e, body.role))


@router.get("/demo-users")
def demo_users(db: Session = Depends(get_db)):
    """Synthetic demonstration accounts (names/roles only; never passwords)."""
    rows = db.scalars(select(Employee).where(Employee.data_origin == "synthetic").order_by(Employee.id)).all()
    roles = {r.key: r.name for r in db.scalars(select(Role))}
    return [{"email": e.email, "name": e.name, "title": e.title, "department": e.department, "department_label": roles.get(e.department, e.department), "roles": e.allowed_role_keys} for e in rows]
