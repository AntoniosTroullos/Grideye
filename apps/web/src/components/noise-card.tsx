"use client";

import { api, useAction, useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import { useShell } from "@/components/shell-context";
import { useToast } from "@/components/toast";
import { Badge, Button, Card, Kpi, OriginBadge, Q } from "@/components/ui";

type Feature = { feature: string; weight: number };
type NoiseCard = {
  trained: boolean; trained_at: string | null; events_hidden: number; events_kept: number; feedback_count: number; version: string;
  card: null | { trained_on: number; labels: Record<string, number>; threshold: number; method: string; top_noise_features: Feature[]; top_relevant_features: Feature[];
    holdout: { n: number; accuracy?: number; noise_precision?: number | null; noise_recall?: number | null; definition?: string } };
};

/** Model card for the news noise filter: what it was trained on, how well it does, and what it has learned. */
export function NoiseFilterCard() {
  const { me } = useShell();
  const toast = useToast();
  const q = useApi<NoiseCard>("ml/noise");
  const train = useAction(() => api("ml/noise/train", { body: {} }), ["ml", "events", "dashboards", "strategy", "map"]);
  const pct = (v?: number | null) => (v == null ? "n/a" : `${Math.round(v * 100)}`);
  return (
    <Card
      title="News noise filter"
      subtitle="A small text classifier that hides items irrelevant to the organization. Hidden items are never deleted; thumbs up / down on any item retrains it."
      actions={me.permissions.includes("ingestion:run") && (
        <Button size="sm" disabled={train.isPending} onClick={() => train.mutate(undefined, { onSuccess: () => toast("Noise filter retrained"), onError: (e) => toast(e instanceof Error ? e.message : "Training failed", "error") })}>Retrain now</Button>
      )}
    >
      <Q q={q}>
        {(d) => !d.trained || !d.card ? (
          <p className="text-[12.5px] text-faint">Not trained yet: it needs at least 5 relevant and 5 noise examples. It trains after each live ingestion and on every feedback click.</p>
        ) : (
          <div className="space-y-3 text-[12.5px]">
            <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-faint"><OriginBadge o="model" /><span>{d.version} · trained {ago(d.trained_at)} on {d.card.trained_on} labelled items · threshold P(noise) ≥ {d.card.threshold}</span></div>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
              <Kpi label="Hidden as noise" value={d.events_hidden} unit="events" definition="Events the filter currently hides from feeds, maps, briefs and the assistant. P0/P1 items, tracked companies and items someone marked relevant are never hidden." />
              <Kpi label="Kept" value={d.events_kept} unit="events" definition="Events shown in feeds." />
              <Kpi label="Holdout accuracy" value={pct(d.card.holdout.accuracy)} unit="%" definition={d.card.holdout.definition ?? "Share of held-out labelled items classified correctly."} />
              <Kpi label="Noise precision" value={pct(d.card.holdout.noise_precision)} unit="%" definition="Of held-out items the filter called noise, the share that were labelled noise. Higher means fewer relevant items wrongly hidden." />
              <Kpi label="People's labels" value={d.feedback_count} unit="clicks" definition="Relevant / noise feedback from users. Each counts three times as much as a rule label." />
            </div>
            <div className="flex flex-wrap gap-1 text-[11.5px] text-muted">
              Training labels: {Object.entries(d.card.labels).map(([k, v]) => <Badge key={k}>{k.replace(":", " → ")}: {v}</Badge>)}
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <Features title="Words that signal noise" items={d.card.top_noise_features} tone="warn" />
              <Features title="Words that signal relevance" items={d.card.top_relevant_features} tone="ok" />
            </div>
            <p className="text-[11px] text-faint">{d.card.method}</p>
          </div>
        )}
      </Q>
    </Card>
  );
}

function Features({ title, items, tone }: { title: string; items: Feature[]; tone: "warn" | "ok" }) {
  return (
    <div>
      <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-faint">{title}</div>
      <div className="flex flex-wrap gap-1">{items.map((f) => <Badge key={f.feature} tone={tone} title={`weight ${f.weight}`}>{f.feature}</Badge>)}</div>
    </div>
  );
}
