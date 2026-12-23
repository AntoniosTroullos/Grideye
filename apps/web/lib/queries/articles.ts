// Query options of the fetched items (the table of /monitoring/signals). The server component and the
// client component use the same key; the server replaces `queryFn` with a direct database read (Next.js
// guide "TanStack Query"). This module has no server-only and no client-only import.
import {
  ARTICLE_PAGE_SIZES,
  type ArticleListResponse,
  type ArticleResult,
  articleListResponseSchema,
  type PrefilterRule,
} from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { queryKeys } from "./keys";

/** The filters of the table. Each one is optional; together they add up (AND). */
export interface ArticleFilters {
  result?: ArticleResult;
  rule?: PrefilterRule;
  language?: string;
  sourceId?: string;
  /** 1 official, 2 media, 3 not rated. */
  tier?: number;
}

export interface ArticlePage extends ArticleFilters {
  /** Counts from 1. */
  page: number;
  pageSize: number;
}

/** The page that the server render loads, and the start of the table: no filter. */
export const ARTICLE_FIRST_PAGE: ArticlePage = { page: 1, pageSize: ARTICLE_PAGE_SIZES[0] };

async function fetchArticles(
  { page, pageSize, result, rule, language, sourceId, tier }: ArticlePage,
  signal: AbortSignal,
): Promise<ArticleListResponse> {
  const params = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
  if (result) params.set("result", result);
  if (rule) params.set("rule", rule);
  if (language) params.set("language", language);
  if (sourceId) params.set("sourceId", sourceId);
  if (tier) params.set("tier", String(tier));
  const response = await fetch(`/api/articles?${params.toString()}`, { signal });
  if (!response.ok) throw new Error(`The fetched items answered HTTP ${response.status}.`);
  return articleListResponseSchema.parse(await response.json());
}

export const articleQueries = {
  page: (page: ArticlePage) =>
    queryOptions({
      queryKey: queryKeys.articles.page(page),
      queryFn: ({ signal }) => fetchArticles(page, signal),
      // The data from the server render stays fresh for this time, so the browser does not ask again
      // immediately.
      staleTime: 30_000,
    }),
};
