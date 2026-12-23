// POST /api/auth/login: signs a person in. The API gives a session token, and this app keeps it in an
// httpOnly cookie: a script in the browser cannot read it.
import { cookies } from "next/headers";
import { z } from "zod";
import { apiUrl, SESSION_COOKIE, SESSION_MAX_AGE_S } from "@/lib/server/api";

const bodySchema = z.object({
  email: z.string().trim().min(1).max(200),
  password: z.string().min(1).max(500),
});
const answerSchema = z.object({ token: z.string().min(1) });

/** The first request after a deploy also upgrades the database schema: allow its time. */
const TIMEOUT_MS = 45_000;

export async function POST(request: Request) {
  const body = bodySchema.safeParse(await request.json().catch(() => null));
  if (!body.success) {
    return Response.json({ error: "Enter your email and your password." }, { status: 400 });
  }
  let response: Response;
  try {
    response = await fetch(apiUrl("/v1/auth/login"), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body.data),
      signal: AbortSignal.timeout(TIMEOUT_MS),
      cache: "no-store",
    });
  } catch {
    return Response.json({ error: "The login is not available now. Try again." }, { status: 503 });
  }
  if (response.status === 401) {
    return Response.json({ error: "The email or the password is not correct." }, { status: 401 });
  }
  const answer = answerSchema.safeParse(await response.json().catch(() => null));
  if (!response.ok || !answer.success) {
    return Response.json({ error: "The login is not available now. Try again." }, { status: 503 });
  }
  (await cookies()).set(SESSION_COOKIE, answer.data.token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_MAX_AGE_S,
    // The Docker stack has no TLS: it sets COOKIE_SECURE=false.
    secure: process.env.COOKIE_SECURE
      ? process.env.COOKIE_SECURE === "true"
      : process.env.NODE_ENV === "production",
  });
  return Response.json({ ok: true });
}
