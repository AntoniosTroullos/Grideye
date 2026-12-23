// GET /api/articles: one page of the fetched items, for the table of /monitoring/signals. Read-only, no
// login in v1. It reads the request, so it runs for each request (route handlers, "With Cache Components").
import { articleListQuerySchema } from "@grideye/shared";
import { signedOutResponse } from "@/lib/server/api";
import { listArticles } from "@/lib/server/articles";

export async function GET(request: Request) {
  const params = Object.fromEntries(new URL(request.url).searchParams);
  const query = articleListQuerySchema.safeParse(params);
  if (!query.success) {
    return Response.json({ error: "The query is not valid." }, { status: 400 });
  }
  try {
    return Response.json(await listArticles(query.data));
  } catch (error) {
    const signedOut = signedOutResponse(error);
    if (signedOut) return signedOut;
    // One JSON log line. The client gets only a general text.
    console.error(
      JSON.stringify({
        level: "error",
        service: "web",
        route: "GET /api/articles",
        msg: "the article list failed",
        error: error instanceof Error ? error.message : String(error),
      }),
    );
    return Response.json({ error: "The fetched items are not available now." }, { status: 503 });
  }
}
