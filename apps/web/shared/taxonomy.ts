// Risk taxonomy `taxonomy-v1`.
// The first 8 categories come from `risk/taxonomy.py` (`risk-taxonomy-v1`): same keys, labels,
// weights and definitions. The multilingual patterns are ported with the rule pre-filter.
// A category says what a text talks about. It is not a probability and not a finding.
import { z } from "zod";

export const TAXONOMY_VERSION = "taxonomy-v1";

export const RISK_CATEGORY_KEYS = [
  "permit_legal",
  "opposition",
  "environment",
  "sabotage_physical",
  "cyber_hybrid",
  "weather_climate",
  "contractor_supply",
  "cost_schedule",
  "geopolitics_trade",
  "regulation_policy",
  "protest_public_order",
] as const;
export const riskCategorySchema = z.enum(RISK_CATEGORY_KEYS);
export type RiskCategory = z.infer<typeof riskCategorySchema>;

export interface RiskCategoryDefinition {
  label: string;
  /** 1–5: how directly the category can stop or damage a project or asset. */
  weight: 1 | 2 | 3 | 4 | 5;
  definition: string;
  /** "api": copied from risk-taxonomy-v1. "new": added in taxonomy-v1; the weight is an initial value. */
  origin: "api" | "new";
}

export const RISK_CATEGORIES: Record<RiskCategory, RiskCategoryDefinition> = {
  permit_legal: {
    label: "Permits and courts",
    weight: 4,
    definition: "Permit decisions, appeals, suspensions or annulments by councils and courts.",
    origin: "api",
  },
  opposition: {
    label: "Local opposition",
    weight: 2,
    definition: "Protests, petitions, residents' or municipalities' objections.",
    origin: "api",
  },
  environment: {
    label: "Nature and environment",
    weight: 3,
    definition:
      "Protected species and habitats, Natura 2000, archaeology, nitrogen rules that can stop works.",
    origin: "api",
  },
  sabotage_physical: {
    label: "Sabotage, theft and physical attacks",
    weight: 5,
    definition: "Sabotage, arson, explosives, vandalism, intrusion or metal theft at grid sites.",
    origin: "api",
  },
  cyber_hybrid: {
    label: "Cyber and hybrid threats",
    weight: 4,
    definition:
      "Cyber attacks, drones over sites, espionage, damage to subsea cables, GPS jamming.",
    origin: "api",
  },
  weather_climate: {
    label: "Extreme weather",
    weight: 3,
    definition:
      "Storms, floods, heat, lightning, ice and wildfire that damage assets or stop works.",
    origin: "api",
  },
  contractor_supply: {
    label: "Contractors and supply",
    weight: 3,
    definition:
      "Contractor insolvency, strikes, equipment shortages or late deliveries on projects.",
    origin: "api",
  },
  cost_schedule: {
    label: "Cost and schedule slip",
    weight: 3,
    definition: "Reported cost overruns, delays or postponements.",
    origin: "api",
  },
  geopolitics_trade: {
    label: "Geopolitics and trade",
    weight: 3,
    definition:
      "Sanctions, tariffs, export controls and conflicts that affect equipment, materials or routes.",
    origin: "new",
  },
  regulation_policy: {
    label: "Regulation and policy",
    weight: 3,
    definition:
      "Laws, regulator decisions and grid or energy policy that change project scope, timing or cost.",
    origin: "new",
  },
  protest_public_order: {
    label: "Protests and public order",
    weight: 3,
    definition:
      "Demonstrations, blockades and assemblies near the sites or grid assets of an operator, and their public-order impact.",
    origin: "new",
  },
};

/** Categories that are security threats (SECURITY_CATEGORIES, plus protests near sites). */
export const SECURITY_CATEGORIES: readonly RiskCategory[] = [
  "sabotage_physical",
  "cyber_hybrid",
  "protest_public_order",
];
