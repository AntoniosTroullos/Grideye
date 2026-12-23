// POST /api/auth/logout: ends the session in the API and removes the cookie. When the API does not answer,
// the cookie goes all the same, and the session ends by its age.
import { cookies } from "next/headers";
import { callApi, SESSION_COOKIE } from "@/lib/server/api";

export async function POST() {
  await callApi("/v1/auth/logout", { method: "POST", timeoutMs: 8_000 }).catch(() => null);
  (await cookies()).delete(SESSION_COOKIE);
  return Response.json({ ok: true });
}
