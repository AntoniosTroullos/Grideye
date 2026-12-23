// The one way from the web app to the GRIDEYE API (apps/api, FastAPI): the session token of the person
// goes from the httpOnly cookie to the `Authorization` header, on the server only. The browser never gets
// the token or the address of the API. The API decides what the person may see.
import "server-only";
import { cookies } from "next/headers";
import { z } from "zod";

export const SESSION_COOKIE = "grideye_session";
/** The life of a session in the API (12 hours). */
export const SESSION_MAX_AGE_S = 12 * 3600;

const TIMEOUT_MS = 30_000;
const WEB = "/v1/ui/";

export function apiUrl(path: string): string {
  const base = (process.env.GRIDEYE_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
  return `${base}${path}`;
}

/** The API did not accept the inputs of the person (HTTP 422). The message says why, for the person. */
export class ScenarioRejectedError extends Error {
  override readonly name = "ScenarioRejectedError";
}

/** The API gave no usable answer: it does not run, it was too slow, or it failed. */
export class EngineUnavailableError extends Error {
  override readonly name = "EngineUnavailableError";
}

/** The request names an event that the API does not have, or that this person may not see. */
export class EventNotFoundError extends Error {
  override readonly name = "EventNotFoundError";
}

/** No session, or the session has ended (HTTP 401): the person must sign in again. */
export class NotSignedInError extends Error {
  override readonly name = "NotSignedInError";
  constructor() {
    super("The session has ended. Sign in again.");
  }
}

/** Another refusal of the API, with its HTTP status. */
export class ApiError extends Error {
  override readonly name = "ApiError";
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

// FastAPI: `detail` is a text (our own checks) or a list of field errors (the Pydantic contract).
const failureSchema = z.object({
  detail: z.union([
    z.string(),
    z.array(z.looseObject({ loc: z.array(z.union([z.string(), z.number()])), msg: z.string() })),
  ]),
});

async function messageOf(response: Response): Promise<string> {
  const parsed = failureSchema.safeParse(await response.json().catch(() => null));
  if (!parsed.success) return `The API answered HTTP ${response.status}.`;
  const { detail } = parsed.data;
  if (typeof detail === "string") return detail;
  return detail
    .slice(0, 3)
    .map((item) => `${item.loc.filter((part) => part !== "body").join(".")}: ${item.msg}`)
    .join("; ");
}

/** The session token of this request, or null. Read it before a stream starts: a stream has no cookies. */
export async function sessionToken(): Promise<string | null> {
  return (await cookies()).get(SESSION_COOKIE)?.value ?? null;
}

export interface CallOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  /** The token, when the caller read it before. Absent: from the cookie of the request. */
  token?: string | null;
  timeoutMs?: number;
  signal?: AbortSignal;
}

/** One call to the API. `path` starts after the host, for example `/v1/auth/me`. */
export async function callApi(path: string, options: CallOptions = {}): Promise<Response> {
  const token = options.token === undefined ? await sessionToken() : options.token;
  if (!token) throw new NotSignedInError();
  const timeout = AbortSignal.timeout(options.timeoutMs ?? TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: options.method ?? "GET",
      headers: {
        authorization: `Bearer ${token}`,
        ...(options.body === undefined ? {} : { "content-type": "application/json" }),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal ? AbortSignal.any([timeout, options.signal]) : timeout,
      cache: "no-store",
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new EngineUnavailableError(error instanceof Error ? error.message : String(error));
  }
  if (response.ok) return response;
  if (response.status === 401) throw new NotSignedInError();
  const message = await messageOf(response);
  if (response.status === 422) throw new ScenarioRejectedError(message);
  if (response.status >= 500) throw new EngineUnavailableError(message);
  throw new ApiError(message, response.status);
}

/** The JSON answer of an endpoint for the pages (`/v1/ui/...`), checked with a schema. */
export async function readUi<T extends z.ZodType>(
  path: string,
  schema: T,
  options?: CallOptions,
): Promise<z.infer<T>> {
  const response = await callApi(`${WEB}${path}`, options);
  return schema.parse(await response.json());
}

/** The same, with null for an item that does not exist (HTTP 404). */
export async function findUi<T extends z.ZodType>(
  path: string,
  schema: T,
  options?: CallOptions,
): Promise<z.infer<T> | null> {
  try {
    return await readUi(path, schema, options);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** The query string of the values that are set. */
export function queryOf(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** The HTTP 401 answer for an ended session, or null for another error. The browser then goes to /login. */
export function signedOutResponse(error: unknown): Response | null {
  return error instanceof NotSignedInError
    ? Response.json({ error: error.message }, { status: 401 })
    : null;
}
