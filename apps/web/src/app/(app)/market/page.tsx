"use client";

import { EventFeed } from "@/components/events";
import { Card, Page } from "@/components/ui";

export default function MarketPage() {
  return (
    <Page title="Market Intelligence" subtitle="Deduplicated events from external sources. Each event shows its evidence status, independent source count and documented scores.">
      <Card bodyClass="p-0"><EventFeed limit={100} /></Card>
    </Page>
  );
}
