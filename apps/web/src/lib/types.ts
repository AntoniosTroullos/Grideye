export type CompanyRef = { id: number; name: string; role?: string; relationship?: string };

export type EventSummary = {
  id: number; title: string; summary: string; event_type: string; event_type_label: string; status: string;
  severity: number; confidence: number; relevance: number; urgency: string; priority: string;
  country: string | null; region: string | null; lat: number | null; lon: number | null; geo_precision: string;
  technologies: string[]; legal_stage: string | null; deadline: string | null; amount_m_eur: number | null; capacity_mw: number | null;
  first_published_at: string; first_detected_at: string; last_updated_at: string; document_count: number; independent_source_count: number;
  data_origin: string; companies: CompanyRef[]; saved?: boolean;
  noise_score?: number | null; is_noise?: boolean; noise_explanation?: NoiseExplanation | null;
};

export type NoiseExplanation = { version: string; p_noise: number; threshold: number; decision: string; towards_noise: string[]; towards_relevant: string[] };

export type Me = {
  id: number; name: string; email: string; title: string; department: string; clearance: string; active_role: string; active_role_label: string;
  allowed_roles: { key: string; label: string }[]; permissions: string[]; is_admin: boolean; unread_notifications: number; open_critical_alerts: number; data_origin: string;
};

export type Kpi = { key: string; label: string; value: number | string | null; unit: string; definition: string; delta?: number | null; tone?: string | null; link?: string | null };

export type Citation = { id: string; kind: string; title: string; link?: string | null; url?: string | null; date?: string | null; origin?: string | null; status?: string | null; publisher?: string | null; sensitivity?: string | null };

export type Company = {
  id: number; name: string; aliases: string[]; company_type: string; hq_city: string | null; hq_country: string | null; lat: number | null; lon: number | null;
  description: string; technologies: string[]; org_relationship: string; technology_readiness: number | null; data_origin: string; followed?: boolean; events_30d?: number;
};

export type Notification = {
  id: number; kind: string; priority: string | null; title: string; body: string; link: string | null; routing_reason: string; created_at: string;
  read_at: string | null; acknowledged_at: string | null; alert_id: number | null; deliveries: { channel: string; status: string; mode: string; detail: string }[];
};
