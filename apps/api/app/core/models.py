"""GRIDEYE unified intelligence data model: one source of truth for every dashboard.

Conventions
-----------
* Every row that can be synthetic carries ``data_origin``: ``live`` (fetched from a
  permitted public source), ``replay`` (a recorded/fixture item replayed for the demo),
  ``synthetic`` (invented demo data) or ``public_reference`` (public facts entered by hand).
  The UI labels anything that is not ``live``.
* Internal records carry ``sensitivity`` (public < internal < confidential < restricted)
  and optional ``allowed_departments``. ``app.auth.access`` enforces both server-side.
* Full-text search uses generated ``tsvector`` columns; ``embedding`` columns (pgvector)
  are filled only when an embedding provider is configured.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

EMBEDDING_DIM = 1024

TS = DateTime(timezone=True)


def _now():
    return func.now()


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    # Event types this department cares about most (drives routing + briefings).
    focus_event_types: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)


class Permission(Base):
    __tablename__ = "permissions"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    description: Mapped[str] = mapped_column(Text, default="")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_key: Mapped[str] = mapped_column(ForeignKey("permissions.key", ondelete="CASCADE"), primary_key=True)


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(String(200), default="")
    department: Mapped[str] = mapped_column(String(40))  # = role key of their home department
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    # Roles this employee may switch into in the demo role selector.
    allowed_role_keys: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    clearance: Mapped[str] = mapped_column(String(20), default="internal")
    expertise: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    location: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str | None] = mapped_column(String(40))
    password_hash: Mapped[str | None] = mapped_column(String(300))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())

    role: Mapped[Role] = relationship(lazy="joined")


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    active_role_key: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    expires_at: Mapped[datetime] = mapped_column(TS)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    company_type: Mapped[str] = mapped_column(String(40))  # tso, supplier, developer, startup, investor, regulator, utility, university, eu_body
    website: Mapped[str | None] = mapped_column(String(300))
    hq_city: Mapped[str | None] = mapped_column(String(120))
    hq_country: Mapped[str | None] = mapped_column(String(2))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text, default="")
    ownership: Mapped[str] = mapped_column(Text, default="")
    technologies: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    countries_active: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    employees_estimate: Mapped[int | None] = mapped_column(Integer)
    revenue_m_eur: Mapped[float | None] = mapped_column(Float)
    financials_source: Mapped[str | None] = mapped_column(Text)
    # Relationship to the organization: partner, competitor, supplier, target, watch, none
    org_relationship: Mapped[str] = mapped_column(String(30), default="none")
    technology_readiness: Mapped[int | None] = mapped_column(Integer)  # TRL 1-9, evidence in trl_evidence
    trl_evidence: Mapped[str | None] = mapped_column(Text)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")
    provenance: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), onupdate=_now())
    search: Mapped[Any] = mapped_column(  # for queries only: never loaded with the row
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(name,'') || ' ' || coalesce(gx_arr(aliases),'') || ' ' || coalesce(description,'') || ' ' || coalesce(gx_arr(technologies),''))",
            persisted=True,
        ),
        deferred=True,
    )
    __table_args__ = (Index("ix_companies_search", "search", postgresql_using="gin"),)


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str | None] = mapped_column(String(200))
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class CompanyRelationship(Base):
    __tablename__ = "company_relationships"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    from_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    to_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    relation_type: Mapped[str] = mapped_column(String(30))  # partner, competitor, supplier, owns, invests_in, acquiring
    description: Mapped[str] = mapped_column(Text, default="")
    since: Mapped[date | None] = mapped_column(Date)
    source_event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    evidence_status: Mapped[str] = mapped_column(String(20), default="unverified")
    sensitivity: Mapped[str] = mapped_column(String(20), default="public")
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    asset_type: Mapped[str] = mapped_column(String(40))  # substation, line, interconnector, wind_offshore, wind_onshore, solar, bess, gas, nuclear, hydro
    owner_company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    country: Mapped[str | None] = mapped_column(String(2))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geometry: Mapped[dict | None] = mapped_column(JSONB)  # GeoJSON for lines
    capacity_mw: Mapped[float | None] = mapped_column(Float)
    voltage_kv: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="operational")
    bus: Mapped[str | None] = mapped_column(String(40))  # node in the synthetic network model
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    project_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str | None] = mapped_column(String(2))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="execution")  # planning, permitting, procurement, execution, commissioning, operational
    phase: Mapped[str] = mapped_column(String(40), default="")
    capex_m_eur: Mapped[float | None] = mapped_column(Float)
    spent_m_eur: Mapped[float | None] = mapped_column(Float)
    budget_variance_pct: Mapped[float] = mapped_column(Float, default=0.0)
    schedule_variance_days: Mapped[int] = mapped_column(Integer, default=0)
    milestone_completion_pct: Mapped[float] = mapped_column(Float, default=0.0)
    start_date: Mapped[date | None] = mapped_column(Date)
    target_date: Mapped[date | None] = mapped_column(Date)
    risk_level: Mapped[str] = mapped_column(String(12), default="low")  # low, medium, high, critical
    owner_employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    expected_irr_pct: Mapped[float | None] = mapped_column(Float)
    asset_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class ProjectCompany(Base):
    __tablename__ = "project_companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    relation: Mapped[str] = mapped_column(String(30))  # supplier, contractor, partner, investor
    scope: Mapped[str] = mapped_column(Text, default="")
    contract_value_m_eur: Mapped[float | None] = mapped_column(Float)
    on_time_delivery_pct: Mapped[float | None] = mapped_column(Float)
    lead_time_weeks: Mapped[float | None] = mapped_column(Float)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class Investment(Base):
    __tablename__ = "investments"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    investor_company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    target_company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    investment_type: Mapped[str] = mapped_column(String(30))  # acquisition, equity, project_finance, grant, ipo, capex
    amount_m_eur: Mapped[float | None] = mapped_column(Float)
    technology: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(2))
    stage: Mapped[str] = mapped_column(String(30), default="announced")  # rumoured, announced, completed, pipeline, screening
    announced_at: Mapped[datetime | None] = mapped_column(TS)
    source_event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    is_org_portfolio: Mapped[bool] = mapped_column(Boolean, default=False)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    publisher: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40))  # official_company, tso, regulator, eu_institution, news, research
    adapter: Mapped[str] = mapped_column(String(20))  # rss, replay
    url: Mapped[str | None] = mapped_column(String(500))
    trust_tier: Mapped[int] = mapped_column(Integer, default=2)  # 1 official/primary, 2 established trade press, 3 other
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    fetch_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    last_fetched_at: Mapped[datetime | None] = mapped_column(TS)
    last_success_at: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    terms_note: Mapped[str] = mapped_column(Text, default="")
    data_origin: Mapped[str] = mapped_column(String(24), default="live")
    __table_args__ = (UniqueConstraint("org_id", "key"),)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(400))
    summary: Mapped[str] = mapped_column(Text, default="")
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default="unverified")  # confirmed, corroborated, unverified, disputed, superseded
    severity: Mapped[int] = mapped_column(Integer, default=2)  # 1-5
    confidence: Mapped[float] = mapped_column(Float, default=0.3)  # evidence confidence 0-1
    relevance: Mapped[int] = mapped_column(Integer, default=0)  # organizational relevance 0-100
    urgency: Mapped[str] = mapped_column(String(12), default="normal")  # immediate, high, normal, low
    priority: Mapped[str] = mapped_column(String(4), default="P3", index=True)
    country: Mapped[str | None] = mapped_column(String(2))
    region: Mapped[str | None] = mapped_column(String(80))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geo_precision: Mapped[str] = mapped_column(String(12), default="none")  # point, city, country, region, none
    technologies: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    topics: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    legal_stage: Mapped[str | None] = mapped_column(String(30))  # draft_proposal, consultation, adopted, in_force (regulatory only)
    deadline: Mapped[date | None] = mapped_column(Date)
    amount_m_eur: Mapped[float | None] = mapped_column(Float)
    capacity_mw: Mapped[float | None] = mapped_column(Float)
    occurred_at: Mapped[datetime | None] = mapped_column(TS)
    first_published_at: Mapped[datetime | None] = mapped_column(TS)
    first_detected_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    last_updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    document_count: Mapped[int] = mapped_column(Integer, default=0)
    independent_source_count: Mapped[int] = mapped_column(Integer, default=0)
    superseded_by_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    # Score explanations: {criterion: {value, weight, reason}} for every score above.
    scoring: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Analysis (not fact): {role_key: [implication, ...]} plus generated_by.
    implications: Mapped[dict] = mapped_column(JSONB, default=dict)
    data_origin: Mapped[str] = mapped_column(String(24), default="live")
    # Noise filter (ml/noise.py): probability the item is noise for this organization, the decision and its reasons.
    # Noise is hidden from feeds by default, never deleted.
    noise_score: Mapped[float | None] = mapped_column(Float)
    is_noise: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_text("false"), index=True)
    noise_explanation: Mapped[dict | None] = mapped_column(JSONB)
    search: Mapped[Any] = mapped_column(  # for queries only: never loaded with the row
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title,'') || ' ' || coalesce(summary,''))", persisted=True),
        deferred=True,
    )
    __table_args__ = (Index("ix_events_search", "search", postgresql_using="gin"),)

    companies: Mapped[list["EventCompany"]] = relationship(back_populates="event", cascade="all, delete-orphan")


class SourceDocument(Base):
    __tablename__ = "source_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    canonical_url: Mapped[str] = mapped_column(String(1000), index=True)
    title: Mapped[str] = mapped_column(String(600))
    summary: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    publisher: Mapped[str] = mapped_column(String(200))
    author: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(8), default="en")
    published_at: Mapped[datetime | None] = mapped_column(TS)
    detected_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    retrieved_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    shingles: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), default=list, deferred=True)  # MinHash signature
    # Syndicated copy / rewrite of another document: not independent evidence.
    origin_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_documents.id", ondelete="SET NULL"))
    similarity_to_origin: Mapped[float | None] = mapped_column(Float)
    is_independent: Mapped[bool] = mapped_column(Boolean, default=True)
    trust_tier: Mapped[int] = mapped_column(Integer, default=2)
    category: Mapped[str] = mapped_column(String(40), default="news")
    data_origin: Mapped[str] = mapped_column(String(24), default="live")
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), deferred=True)
    search: Mapped[Any] = mapped_column(  # for queries only: never loaded with the row
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title,'') || ' ' || coalesce(summary,'') || ' ' || coalesce(content,''))", persisted=True),
        deferred=True,
    )
    __table_args__ = (
        UniqueConstraint("org_id", "content_hash"),
        Index("ix_source_documents_search", "search", postgresql_using="gin"),
    )


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("source_documents.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(String(40))
    subject_company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    quantity: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20))
    polarity: Mapped[str] = mapped_column(String(12), default="assert")  # assert, deny, uncertain
    extracted_by: Mapped[str] = mapped_column(String(20), default="rules")  # rules, llm
    contradicts_claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))


class EventCompany(Base):
    __tablename__ = "event_companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="mentioned")  # subject, acquirer, target, partner, supplier, mentioned
    __table_args__ = (UniqueConstraint("event_id", "company_id"),)
    event: Mapped[Event] = relationship(back_populates="companies")
    company: Mapped[Company] = relationship(lazy="joined")


class EventImpact(Base):
    __tablename__ = "event_impacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    impact: Mapped[str] = mapped_column(Text, default="")
    basis: Mapped[str] = mapped_column(Text, default="")  # why the link was made


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime] = mapped_column(TS)
    ends_at: Mapped[datetime] = mapped_column(TS)
    location: Mapped[str] = mapped_column(String(200), default="")
    agenda: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="scheduled")  # scheduled, completed, cancelled
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    allowed_departments: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")

    participants: Mapped[list["MeetingParticipant"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class MeetingParticipant(Base):
    __tablename__ = "meeting_participants"
    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20), default="attendee")


class MeetingNote(Base):
    __tablename__ = "meeting_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    raw_text: Mapped[str] = mapped_column(Text)
    input_mode: Mapped[str] = mapped_column(String(12), default="text")  # text, voice
    extracted: Mapped[dict] = mapped_column(JSONB, default=dict)
    extracted_by: Mapped[str] = mapped_column(String(20), default="rules")
    status: Mapped[str] = mapped_column(String(20), default="pending_review")  # pending_review, confirmed, discarded
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    confirmed_at: Mapped[datetime | None] = mapped_column(TS)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class InternalDocument(Base):
    __tablename__ = "internal_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    doc_type: Mapped[str] = mapped_column(String(40))  # evaluation, research, project_note, board_memo, contract_summary
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    content: Mapped[str] = mapped_column(Text)
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    allowed_departments: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    storage_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    retention_until: Mapped[date | None] = mapped_column(Date)
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")
    search: Mapped[Any] = mapped_column(  # for queries only: never loaded with the row
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title,'') || ' ' || coalesce(content,''))", persisted=True),
        deferred=True,
    )
    __table_args__ = (Index("ix_internal_documents_search", "search", postgresql_using="gin"),)


class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    technology: Mapped[str | None] = mapped_column(String(80))
    entry_type: Mapped[str] = mapped_column(String(30))  # finding, open_question, commitment, evaluation, follow_up, risk, opportunity, answer
    content: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    source_type: Mapped[str] = mapped_column(String(30))  # meeting_note, knowledge_request, document, manual
    source_id: Mapped[int | None] = mapped_column(Integer)
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    allowed_departments: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)  # for open_question entries
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), deferred=True)
    search: Mapped[Any] = mapped_column(  # for queries only: never loaded with the row
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(content,'') || ' ' || coalesce(technology,''))", persisted=True),
        deferred=True,
    )
    __table_args__ = (Index("ix_knowledge_entries_search", "search", postgresql_using="gin"),)


class KnowledgeRequest(Base):
    __tablename__ = "knowledge_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    question: Mapped[str] = mapped_column(Text)
    gap_description: Mapped[str] = mapped_column(Text, default="")
    rationale: Mapped[str] = mapped_column(Text, default="")  # why this colleague
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft, sent, answered, confirmed, declined, cancelled
    answer: Mapped[str | None] = mapped_column(Text)
    extracted: Mapped[dict] = mapped_column(JSONB, default=dict)
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    sent_at: Mapped[datetime | None] = mapped_column(TS)
    answered_at: Mapped[datetime | None] = mapped_column(TS)
    confirmed_at: Mapped[datetime | None] = mapped_column(TS)


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    opportunity_type: Mapped[str] = mapped_column(String(30))  # partnership, acquisition, investment, technology_pilot, supplier
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    technology: Mapped[str | None] = mapped_column(String(80))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    score: Mapped[int] = mapped_column(Integer, default=0)
    rationale: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="identified")  # identified, investigating, pursuing, parked
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    departments: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class Scenario(Base):
    __tablename__ = "scenarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    scenario_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text, default="")
    baseline: Mapped[dict] = mapped_column(JSONB, default=dict)
    assumptions: Mapped[dict] = mapped_column(JSONB, default=dict)
    evidence_event_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    company_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    asset_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    uncertainties: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    alternatives: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    data_origin: Mapped[str] = mapped_column(String(24), default="synthetic")


class ScenarioResult(Base):
    __tablename__ = "scenario_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenarios.id", ondelete="CASCADE"), index=True)
    engine: Mapped[str] = mapped_column(String(40))  # finance, dc_power_flow, pypsa
    engine_version: Mapped[str] = mapped_column(String(40))
    inputs_hash: Mapped[str] = mapped_column(String(64))
    results: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    priority: Mapped[str] = mapped_column(String(4))
    title: Mapped[str] = mapped_column(String(400))
    explanation: Mapped[dict] = mapped_column(JSONB, default=dict)  # what/when/evidence/why/exposure/department/next
    responsible_department: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, acknowledged, escalated, closed
    escalate_after_minutes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    __table_args__ = (UniqueConstraint("event_id", "priority"),)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))  # alert, knowledge_request, knowledge_answer, meeting_followup, briefing, system, share
    priority: Mapped[str | None] = mapped_column(String(4))
    title: Mapped[str] = mapped_column(String(400))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    routing_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    read_at: Mapped[datetime | None] = mapped_column(TS)
    acknowledged_at: Mapped[datetime | None] = mapped_column(TS)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20))  # in_app, web_push, email, sms
    status: Mapped[str] = mapped_column(String(20))  # delivered, simulated, failed, skipped
    mode: Mapped[str] = mapped_column(String(12))  # live, sandbox
    detail: Mapped[str] = mapped_column(Text, default="")
    attempted_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class FollowUpTask(Base):
    __tablename__ = "follow_up_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    assignee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    title: Mapped[str] = mapped_column(String(400))
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, done
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    meeting_id: Mapped[int | None] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(30), default="manual")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class UserPreference(Base):
    __tablename__ = "user_preferences"
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True)
    # {"P0": ["in_app","web_push","email","sms"], "P1": [...], ...}
    channels: Mapped[dict] = mapped_column(JSONB, default=dict)
    topics: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    countries: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    min_priority: Mapped[str] = mapped_column(String(4), default="P2")
    digest_hour: Mapped[int] = mapped_column(Integer, default=7)
    web_push_subscription: Mapped[dict | None] = mapped_column(JSONB)


class Watchlist(Base):
    __tablename__ = "watchlists"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    __table_args__ = (UniqueConstraint("employee_id", "name"),)


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id", ondelete="CASCADE"), index=True)
    item_type: Mapped[str] = mapped_column(String(20))  # company, event, technology
    item_id: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    __table_args__ = (UniqueConstraint("watchlist_id", "item_type", "item_id", "label"),)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30))  # company_brief, event_report, daily_brief, research, scenario
    author_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    content_md: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    subject_type: Mapped[str | None] = mapped_column(String(20))
    subject_id: Mapped[int | None] = mapped_column(Integer)
    sensitivity: Mapped[str] = mapped_column(String(20), default="internal")
    shared_with_employee_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    shared_with_departments: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    generated_by: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class Briefing(Base):
    __tablename__ = "briefings"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    role_key: Mapped[str] = mapped_column(String(40))
    brief_date: Mapped[date] = mapped_column(Date)
    content: Mapped[dict] = mapped_column(JSONB)
    generated_by: Mapped[str] = mapped_column(String(40))
    generated_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class ResearchConversation(Base):
    __tablename__ = "research_conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    context_type: Mapped[str | None] = mapped_column(String(20))  # company, event, project
    context_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class ResearchMessage(Base):
    __tablename__ = "research_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("research_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user, assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    tool_calls: Mapped[list] = mapped_column(JSONB, default=list)
    suggestions: Mapped[list] = mapped_column(JSONB, default=list)  # e.g. proposed knowledge requests
    provider: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, success, failed, partial
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    new_documents: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    syndicated: Mapped[int] = mapped_column(Integer, default=0)
    events_created: Mapped[int] = mapped_column(Integer, default=0)
    events_updated: Mapped[int] = mapped_column(Integer, default=0)
    alerts_created: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[list] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), index=True)


# --- Public market data (not tenant data: shared reference series, no org_id) ---


class MarketSeries(Base):
    """One stored upstream series, e.g. Belgian solar generation or the German day-ahead price."""

    __tablename__ = "market_series"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)  # e.g. "be.solar", "de.price.day_ahead"
    country: Mapped[str] = mapped_column(String(2), index=True)
    upstream_name: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(20))  # generation, storage, load, cross_border, price
    group: Mapped[str] = mapped_column(String(30))  # fuel group for charts: nuclear, gas, coal, wind_onshore, ...
    unit: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(60))
    attribution: Mapped[str] = mapped_column(Text)
    license_note: Mapped[str | None] = mapped_column(Text)  # verbatim licence text from the payload, when the source sends one
    last_observed_at: Mapped[datetime | None] = mapped_column(TS)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), onupdate=_now())


class MarketObservation(Base):
    __tablename__ = "market_observations"
    series_key: Mapped[str] = mapped_column(ForeignKey("market_series.key", ondelete="CASCADE"), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(TS, primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60)


class MarketIngestRun(Base):
    __tablename__ = "market_ingest_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(60))
    started_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, success, partial, failed
    points: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[list] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)


class GridOutage(Base):
    """A planned or forced unavailability of a generation unit or an interconnector (ENTSO-E, latest revision only)."""

    __tablename__ = "grid_outages"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)  # "<document mRID>:<time series mRID>"
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # generation, transmission
    document_type: Mapped[str] = mapped_column(String(4))  # A77, A78, A80
    status: Mapped[str] = mapped_column(String(12))  # active, cancelled, withdrawn
    outage_type: Mapped[str] = mapped_column(String(10))  # planned, forced, other
    zone: Mapped[str | None] = mapped_column(String(2), index=True)
    zone_to: Mapped[str | None] = mapped_column(String(2))
    asset_name: Mapped[str] = mapped_column(String(200))
    asset_eic: Mapped[str | None] = mapped_column(String(40))
    psr_type: Mapped[str | None] = mapped_column(String(4))
    fuel: Mapped[str | None] = mapped_column(String(30))
    location: Mapped[str | None] = mapped_column(String(200))
    nominal_mw: Mapped[float | None] = mapped_column(Float)
    min_available_mw: Mapped[float | None] = mapped_column(Float)
    start_at: Mapped[datetime] = mapped_column(TS, index=True)
    end_at: Mapped[datetime] = mapped_column(TS, index=True)
    periods: Mapped[list] = mapped_column(JSONB, default=list)
    reason_code: Mapped[str | None] = mapped_column(String(8))
    reason_text: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40), default="entsoe-outages")
    data_origin: Mapped[str] = mapped_column(String(20), default="live")
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), onupdate=_now())


class EventFeedback(Base):
    """A user's judgement that an event is relevant or noise; the strongest training signal for the noise filter."""

    __tablename__ = "event_feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(12))  # relevant, noise
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    __table_args__ = (UniqueConstraint("event_id", "employee_id"),)


class MlModel(Base):
    """A trained model per organization (currently the news noise filter), with its training card."""

    __tablename__ = "ml_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(40))
    trained_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    params: Mapped[dict] = mapped_column(JSONB, default=dict)  # weights (sparse), bias, threshold, vocabulary sample
    card: Mapped[dict] = mapped_column(JSONB, default=dict)  # label counts, holdout metrics, top features
    __table_args__ = (UniqueConstraint("org_id", "key"),)


class SimRun(Base):
    """One PyPSA market-simulation run (executed outside the API, e.g. GitHub Actions) and its inputs."""

    __tablename__ = "sim_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_version: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, success, failed
    runner: Mapped[str] = mapped_column(String(60), default="")
    period_start: Mapped[datetime | None] = mapped_column(TS)
    period_end: Mapped[datetime | None] = mapped_column(TS)
    inputs: Mapped[dict] = mapped_column(JSONB, default=dict)  # zones, data sources, assumptions
    error: Mapped[str | None] = mapped_column(Text)


class SimRequest(Base):
    """A risk scenario queued for a full PyPSA confirmation run (apps/sim/grideye_sim/requests.py, GitHub Actions)."""

    __tablename__ = "sim_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)  # scenario-builder parameters (node level)
    changes: Mapped[list] = mapped_column(JSONB, default=list)  # zonal changes the PyPSA model applies
    mapping_note: Mapped[str] = mapped_column(Text, default="")  # how the node-level disruption was translated to zones
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued, running, success, failed
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)  # base and risk summaries and the difference
    error: Mapped[str | None] = mapped_column(Text)


class SimScenario(Base):
    """Results of one scenario in a simulation run: summary KPIs plus hourly prices, dispatch and flows."""

    __tablename__ = "sim_scenarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("sim_runs.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # base, standard, news
    description: Mapped[str] = mapped_column(Text, default="")
    trigger: Mapped[dict | None] = mapped_column(JSONB)  # for news scenarios: event id, title, rule that fired
    changes: Mapped[list] = mapped_column(JSONB, default=list)  # what was changed relative to base
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    hourly: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (UniqueConstraint("run_id", "key"),)


class WhatIf(Base):
    """A saved scenario from the event-driven scenario engine (``scenario-spec-v2``): its spec, its result and the chat that made it.

    Scenarios form a tree: a follow-up ("make it 5 data centres") is a child of the scenario it changes. Personal by default;
    ``shared_department`` makes it readable to everyone in the author's department.
    """

    __tablename__ = "what_ifs"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), index=True)
    department: Mapped[str] = mapped_column(String(40), default="")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("what_ifs.id", ondelete="SET NULL"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    spec: Mapped[dict] = mapped_column(JSONB, default=dict)
    spec_hash: Mapped[str] = mapped_column(String(64), index=True)
    message: Mapped[str] = mapped_column(Text, default="")  # the chat message that created it, if any
    drafted_by: Mapped[str] = mapped_column(String(40), default="user")  # claude, rules, user
    badge: Mapped[str] = mapped_column(String(20), default="estimate")  # estimate, precomputed, confirmed
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    sim_request_id: Mapped[int | None] = mapped_column(ForeignKey("sim_requests.id", ondelete="SET NULL"))
    shared_department: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    data_origin: Mapped[str] = mapped_column(String(24), default="model")


class ScenarioLibraryRun(Base):
    """One nightly scenario-library build: drafted specs solved in the zonal PyPSA model, then surrogate-v1 trained on them."""

    __tablename__ = "scenario_library_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued, running, solved, success, failed
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    runner: Mapped[str] = mapped_column(String(80), default="")
    drafted_by: Mapped[str] = mapped_column(String(20), default="rules")  # rules, claude, claude+rules
    period_start: Mapped[datetime | None] = mapped_column(TS)
    period_end: Mapped[datetime | None] = mapped_column(TS)
    base: Mapped[dict] = mapped_column(JSONB, default=dict)  # base-case summary, average load per zone, calibration
    surrogate: Mapped[dict] = mapped_column(JSONB, default=dict)  # trained surrogate-v1 (trees, feature ranges)
    surrogate_card: Mapped[dict] = mapped_column(JSONB, default=dict)  # holdout errors, sample counts
    error: Mapped[str | None] = mapped_column(Text)


class ScenarioLibraryEntry(Base):
    """A precomputed scenario: its spec (scenario-spec-v2), the zonal changes solved, and the PyPSA result vs the base case."""

    __tablename__ = "scenario_library"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("scenario_library_runs.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"), index=True)  # set when drafted from an organization's event
    event_id: Mapped[int | None] = mapped_column(Integer)
    spec_hash: Mapped[str] = mapped_column(String(64), index=True)
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(20))  # sample (training design), standard (curated), event (drafted from news)
    drafted_by: Mapped[str] = mapped_column(String(20), default="rules")  # rules, claude, design
    spec: Mapped[dict] = mapped_column(JSONB, default=dict)
    features: Mapped[dict] = mapped_column(JSONB, default=dict)  # surrogate-v1 inputs
    changes: Mapped[list] = mapped_column(JSONB, default=list)  # zonal changes the PyPSA model applies
    mapping_note: Mapped[str] = mapped_column(Text, default="")
    inputs_used: Mapped[list] = mapped_column(JSONB, default=list)  # data layers and series behind the run
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued, success, failed
    result: Mapped[dict] = mapped_column(JSONB, default=dict)  # weekly differences vs base and the risk summary
    error: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("run_id", "spec_hash"),)


class SecurityCase(Base):
    """An open security case an analyst follows over days (case tracking, ``cases-v1``): status, assessment, indicators."""

    __tablename__ = "security_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    section: Mapped[str] = mapped_column(String(30))  # threat-brief section key
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open, monitoring, escalated, closed
    severity: Mapped[int] = mapped_column(Integer, default=1)  # 0-3, same scale as the brief
    assessment: Mapped[str] = mapped_column(Text, default="")
    indicators: Mapped[list] = mapped_column(JSONB, default=list)  # [{"text", "state": watching|seen|cleared, "updated_at"}]
    keywords: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)  # new events matching all words of one keyword attach automatically
    project_key: Mapped[str | None] = mapped_column(String(60))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    log: Mapped[list] = mapped_column(JSONB, default=list)  # [{"at", "by", "what"}]: every change, for the timeline
    origin: Mapped[str] = mapped_column(String(20), default="analyst")  # analyst, starter
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    closed_at: Mapped[datetime | None] = mapped_column(TS)
    last_matched_at: Mapped[datetime | None] = mapped_column(TS)


class SecurityCaseEvent(Base):
    __tablename__ = "security_case_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("security_cases.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    added_by: Mapped[str] = mapped_column(String(20), default="auto")  # auto (keyword match), analyst
    reason: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    __table_args__ = (UniqueConstraint("case_id", "event_id"),)


class EngineRun(Base):
    """One stored answer of the scenario engine (``engine/``) for the Scenario Builder and the map. Private to its author.

    ``scenario_run`` is the result of a scenario. The other kinds belong to one (``parent_id``): ``grid_zonal`` (market
    model), ``scenario_flows`` (flow of every line) and ``report`` (the PDF). Model output, never a measurement.
    """

    __tablename__ = "engine_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID, also the id in the page address
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("engine_runs.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # scenario_run, grid_zonal, scenario_flows, report
    status: Mapped[str] = mapped_column(String(12), default="succeeded")  # succeeded, failed
    inputs: Mapped[dict] = mapped_column(JSONB, default=dict)
    outputs: Mapped[dict | None] = mapped_column(JSONB)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary)  # kind report only
    error: Mapped[str | None] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), index=True)


class ScenarioChat(Base):
    """One conversation of the Scenario Builder: its turns with the lines of each answer. Private to its author."""

    __tablename__ = "scenario_chats"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID that the page makes
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    turns: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=_now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=_now(), index=True)
