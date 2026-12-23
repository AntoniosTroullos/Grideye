// The check before each request (Next.js file convention `proxy`): without a session cookie, a page goes to
// the login and an API route answers HTTP 401. This is only the first gate: the API checks the token of
// each call and decides what the person may see.
import { type NextRequest, NextResponse } from "next/server";

const SESSION_COOKIE = "grideye_session";
const PUBLIC_PATHS = ["/login", "/health", "/api/auth/login"];

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (PUBLIC_PATHS.includes(pathname) || request.cookies.has(SESSION_COOKIE)) {
    return NextResponse.next();
  }
  if (pathname.startsWith("/api/")) {
    return Response.json({ error: "Sign in to continue." }, { status: 401 });
  }
  const login = new URL("/login", request.url);
  if (pathname !== "/") login.searchParams.set("next", `${pathname}${search}`);
  return NextResponse.redirect(login);
}

// Not for the files of the build and of public/ (a path that ends in a file extension).
export const config = { matcher: ["/((?!_next/|.*\\.[a-z0-9]+$).*)"] };
