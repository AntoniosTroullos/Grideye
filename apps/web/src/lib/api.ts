"use client";

import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  const res = await fetch(`/api/gx/${path.replace(/^\//, "")}`, {
    method: init?.method || (init?.body !== undefined ? "POST" : "GET"),
    headers: init?.body !== undefined ? { "content-type": "application/json" } : undefined,
    body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
    credentials: "same-origin",
  });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("auth/login")) {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    // Full reload on purpose: drops all cached data from the expired session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign(`/login?next=${next}`);
    throw new ApiError(401, "Signed out");
  }
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      // A crashed or misrouted server answers with HTML or plain text: report the status, never a JSON parse error.
      throw new ApiError(res.status, res.ok ? "The server sent an unreadable response. Please retry." : `The server hit an error (HTTP ${res.status}). Please retry in a moment; if it persists, tell an administrator.`);
    }
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new ApiError(res.status, typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : `Request failed (${res.status})`);
  }
  return data as T;
}

export function useApi<T>(path: string | null, opts?: Partial<UseQueryOptions<T>>) {
  return useQuery<T>({ queryKey: [path], queryFn: () => api<T>(path as string), enabled: !!path, ...opts });
}

/** Mutation that invalidates the given query-key prefixes (or everything) on success. */
export function useAction<TBody = unknown, TRes = unknown>(fn: (b: TBody) => Promise<TRes>, invalidate: string[] | "all" = "all") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      if (invalidate === "all") qc.invalidateQueries();
      else invalidate.forEach((p) => qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0] ?? "").startsWith(p) }));
    },
  });
}

/** Stream server-sent events from a POST endpoint through the proxy. */
export async function streamSSE(path: string, body: unknown, onEvent: (e: Record<string, unknown>) => void, signal?: AbortSignal) {
  const res = await fetch(`/api/gx/${path}`, { method: "POST", headers: { "content-type": "application/json", accept: "text/event-stream" }, body: JSON.stringify(body), signal });
  if (!res.ok || !res.body) {
    let msg = `Request failed (${res.status})`;
    try {
      msg = (await res.json()).detail || msg;
    } catch {}
    throw new ApiError(res.status, msg);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      for (const line of chunk.split("\n")) if (line.startsWith("data:")) onEvent(JSON.parse(line.slice(5)));
    }
  }
}
