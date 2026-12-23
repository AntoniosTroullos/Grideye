// The fetched items: every article that a source gave, before the noise filter, in a table with
// pages. The first step to one "Signals" page with the events (user request, 2026-12-10).
import { dehydrate, HydrationBoundary, QueryClient } from "@tanstack/react-query";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { ArticleTable } from "@/components/signals/article-table";
import { ArticleTableSkeleton } from "@/components/signals/article-table-skeleton";
import { ARTICLE_FIRST_PAGE, articleQueries } from "@/lib/queries/articles";
import { listArticles } from "@/lib/server/articles";

export const metadata: Metadata = {
  title: "Signals",
  description: "Every item that the sources gave, before the noise filter.",
};

export default function SignalsPage() {
  return (
    <div className="w-full">
      <h1 className="text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">Signals</h1>
      {/* The title is static. The table reads the database for each request and streams in. */}
      <Suspense fallback={<ArticleTableSkeleton />}>
        <SignalsSection />
      </Suspense>
    </div>
  );
}

async function SignalsSection() {
  // The table is live data: render it for each request, not at build time.
  await connection();
  const queryClient = new QueryClient();
  // The same key as the client component, with a direct database read. A failed read leaves the cache
  // empty: the client component then asks the API and shows the error state.
  await queryClient.prefetchQuery({
    ...articleQueries.page(ARTICLE_FIRST_PAGE),
    queryFn: () => listArticles(ARTICLE_FIRST_PAGE),
  });
  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <ArticleTable />
    </HydrationBoundary>
  );
}
