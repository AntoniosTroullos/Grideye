/**
 * Backend-for-frontend proxy: /api/gx/<path> -> ${GRIDEYE_API_URL}/v1/<path>.
 *
 * The API session token lives only in an HttpOnly cookie on this origin and is forwarded as a
 * Bearer token, so browser JavaScript never sees it. Server-sent events are streamed through.
 */
import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
export const maxDuration = 60;

const COOKIE = "grideye_session";
const API = (process.env.GRIDEYE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const SAFE_SEGMENT = /^[A-Za-z0-9_.\-]+$/;
// Secure cookies need HTTPS (browsers make an exception for localhost only). COOKIE_SECURE=false lets a production
// build serve plain HTTP, such as the Docker stack; unset, production builds use Secure cookies.
const SECURE_COOKIE = process.env.COOKIE_SECURE ? process.env.COOKIE_SECURE === "true" : process.env.NODE_ENV === "production";

async function handle(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  if (!path.every((s) => SAFE_SEGMENT.test(s) && s !== "..")) {
    return NextResponse.json({ detail: "Invalid path" }, { status: 400 });
  }
  const joined = path.join("/");
  // Internal endpoints stay unreachable through the proxy, except the public, self-rate-limited refresh the app shell calls hourly.
  const publicRefresh = joined === "internal/refresh" && req.method === "GET";
  if (joined.startsWith("internal") && !publicRefresh) return NextResponse.json({ detail: "Not found" }, { status: 404 });

  const jar = await cookies();
  const token = jar.get(COOKIE)?.value;
  const headers: Record<string, string> = { accept: req.headers.get("accept") || "application/json" };
  const ct = req.headers.get("content-type");
  if (ct) headers["content-type"] = ct;
  if (token) headers.authorization = `Bearer ${token}`;

  const body = req.method === "GET" || req.method === "HEAD" ? undefined : await req.text();
  let upstream: Response;
  try {
    upstream = await fetch(`${API}/v1/${joined}${req.nextUrl.search}`, { method: req.method, headers, body, cache: "no-store" });
  } catch {
    return NextResponse.json({ detail: "The GRIDEYE API is unreachable." }, { status: 502 });
  }

  // Login: move the token into an HttpOnly cookie and strip it from the body.
  if (joined === "auth/login" && upstream.ok) {
    const data = await upstream.json();
    const res = NextResponse.json({ user: data.user });
    res.cookies.set(COOKIE, data.token, { httpOnly: true, sameSite: "lax", secure: SECURE_COOKIE, path: "/", maxAge: 12 * 3600 });
    return res;
  }
  if (joined === "auth/logout") {
    const res = NextResponse.json({ ok: true });
    res.cookies.delete(COOKIE);
    return res;
  }

  const out = new Headers();
  const uct = upstream.headers.get("content-type");
  if (uct) out.set("content-type", uct);
  if (uct?.includes("text/event-stream")) {
    out.set("cache-control", "no-cache, no-transform");
    out.set("x-accel-buffering", "no");
    return new Response(upstream.body, { status: upstream.status, headers: out });
  }
  const res = new Response(await upstream.arrayBuffer(), { status: upstream.status, headers: out });
  if (upstream.status === 401 && token) {
    const r = new NextResponse(res.body, res);
    r.cookies.delete(COOKIE);
    return r;
  }
  return res;
}

export { handle as GET, handle as POST, handle as PUT, handle as DELETE, handle as PATCH };
