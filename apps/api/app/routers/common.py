from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.models import Company, Employee, Event, Meeting, SourceDocument
from ..intel.classify import EVENT_TYPES


def iso(dt):
    return dt.isoformat() if dt else None


def event_summary(e: Event) -> dict:
    return {
        "id": e.id,
        "title": e.title,
        "summary": e.summary,
        "event_type": e.event_type,
        "event_type_label": EVENT_TYPES.get(e.event_type, {}).get("label", e.event_type.replace("_", " ").title()),
        "status": e.status,
        "severity": e.severity,
        "confidence": e.confidence,
        "relevance": e.relevance,
        "urgency": e.urgency,
        "priority": e.priority,
        "country": e.country,
        "region": e.region,
        "lat": e.lat,
        "lon": e.lon,
        "geo_precision": e.geo_precision,
        "technologies": e.technologies,
        "legal_stage": e.legal_stage,
        "deadline": e.deadline.isoformat() if e.deadline else None,
        "amount_m_eur": e.amount_m_eur,
        "capacity_mw": e.capacity_mw,
        "first_published_at": iso(e.first_published_at),
        "first_detected_at": iso(e.first_detected_at),
        "last_updated_at": iso(e.last_updated_at),
        "document_count": e.document_count,
        "independent_source_count": e.independent_source_count,
        "data_origin": e.data_origin,
        "noise_score": e.noise_score,
        "is_noise": e.is_noise,
        "noise_explanation": e.noise_explanation,
        "companies": [{"id": ec.company_id, "name": ec.company.name, "role": ec.role, "relationship": ec.company.org_relationship} for ec in e.companies],
    }


def doc_summary(d: SourceDocument) -> dict:
    return {
        "id": d.id, "title": d.title, "url": d.url, "publisher": d.publisher, "published_at": iso(d.published_at), "detected_at": iso(d.detected_at),
        "retrieved_at": iso(d.retrieved_at), "trust_tier": d.trust_tier, "category": d.category, "is_independent": d.is_independent,
        "origin_document_id": d.origin_document_id, "similarity_to_origin": d.similarity_to_origin, "data_origin": d.data_origin, "summary": d.summary,
    }


def company_summary(c: Company) -> dict:
    return {
        "id": c.id, "name": c.name, "aliases": c.aliases, "company_type": c.company_type, "hq_city": c.hq_city, "hq_country": c.hq_country,
        "lat": c.lat, "lon": c.lon, "description": c.description, "technologies": c.technologies, "org_relationship": c.org_relationship,
        "technology_readiness": c.technology_readiness, "data_origin": c.data_origin,
    }


def employee_summary(e: Employee) -> dict:
    return {"id": e.id, "name": e.name, "title": e.title, "department": e.department, "expertise": e.expertise, "email": e.email}


def meeting_summary(db: Session, m: Meeting) -> dict:
    names = [db.get(Employee, mp.employee_id).name for mp in m.participants if mp.employee_id]
    company = db.get(Company, m.company_id) if m.company_id else None
    return {"id": m.id, "title": m.title, "company_id": m.company_id, "company": company.name if company else None, "starts_at": iso(m.starts_at), "ends_at": iso(m.ends_at),
            "status": m.status, "location": m.location, "agenda": m.agenda, "participants": names, "participant_ids": [mp.employee_id for mp in m.participants if mp.employee_id],
            "sensitivity": m.sensitivity, "data_origin": m.data_origin}


def load_events(db: Session, ids: list[int]) -> list[Event]:
    if not ids:
        return []
    return list(db.scalars(select(Event).where(Event.id.in_(ids))).unique())
