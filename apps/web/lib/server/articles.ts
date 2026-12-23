// The fetched items of the page Signals (GET /v1/ui/articles).
import "server-only";
import {
  type ArticleListQuery,
  type ArticleListResponse,
  articleListResponseSchema,
} from "@grideye/shared";
import { queryOf, readUi } from "./api";

export function listArticles(query: ArticleListQuery): Promise<ArticleListResponse> {
  return readUi(`articles${queryOf(query)}`, articleListResponseSchema);
}
