import type { paths } from "@/types/api";
import { reportContact } from "./connection";

/** A problem reported by the API, in words the user can read. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly fields: { field: string; message: string }[] = [],
    readonly requestId?: string,
    /** Extra facts, such as the new prices when a price has changed. */
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The request never reached the server, or no answer came back. */
export class NetworkError extends Error {
  constructor() {
    super("No connection. Check your internet and try again.");
    this.name = "NetworkError";
  }
}

const PREFIX = "/api/v1";
const ORGANIZATION = "/api/v1/organizations/{organization_id}";
const TIMEOUT_MS = 20_000;
/** What a proxy answers when the server behind it does not. */
const NO_SERVER = new Set([502, 503, 504]);

type Json<T> = T extends { content: { "application/json": infer Body } } ? Body : undefined;
type Success<T> = T extends { responses: infer R }
  ? 200 extends keyof R
    ? Json<R[200]>
    : 201 extends keyof R
      ? Json<R[201]>
      : 202 extends keyof R
        ? Json<R[202]>
        : undefined
  : never;
type RequestBody<T> = T extends { requestBody?: infer B } ? Json<NonNullable<B>> : undefined;
type QueryOf<T> = T extends { parameters: { query?: infer Q } } ? Q : undefined;

type Method = "get" | "post" | "put" | "patch" | "delete";
type Having<M extends Method, P extends string> = {
  [K in keyof paths]: K extends `${P}${infer Rest}`
    ? paths[K] extends Record<M, infer Operation>
      ? Operation extends undefined
        ? never
        : Rest
      : never
    : never;
}[keyof paths];
type Operation<
  M extends Method,
  P extends string,
  Path extends string,
> = `${P}${Path}` extends keyof paths
  ? paths[`${P}${Path}`] extends Record<M, infer Found>
    ? NonNullable<Found>
    : never
  : never;

export type OrgPath<M extends Method> = Having<M, typeof ORGANIZATION>;
export type OrgResult<M extends Method, Path extends string> = Success<
  Operation<M, typeof ORGANIZATION, Path>
>;
export type OrgBody<M extends Method, Path extends string> = RequestBody<
  Operation<M, typeof ORGANIZATION, Path>
>;
export type OrgQuery<Path extends string> = QueryOf<Operation<"get", typeof ORGANIZATION, Path>>;

type Values = Record<string, string | number | boolean | null | undefined>;

export interface CallOptions {
  /** Values for the `{placeholders}` in the path. */
  path?: Record<string, string>;
  query?: object;
  body?: unknown;
  /** Repeating a call with the same key never repeats its effect. */
  key?: string;
  signal?: AbortSignal;
  /** How long to wait for an answer, in milliseconds. */
  timeout?: number;
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

function buildUrl(template: string, options: CallOptions): string {
  const path = template.replace(/\{(\w+)\}/g, (_, name: string) => {
    const value = options.path?.[name];
    if (value === undefined) throw new Error(`Missing path value: ${name}`);
    return encodeURIComponent(value);
  });
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries((options.query ?? {}) as Values)) {
    if (value !== undefined && value !== null && value !== "") query.set(name, String(value));
  }
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

export async function call<T>(
  method: Method,
  template: string,
  options: CallOptions = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "get" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  if (options.key) headers["Idempotency-Key"] = options.key;

  let response: Response;
  try {
    const timeout = AbortSignal.timeout(options.timeout ?? TIMEOUT_MS);
    response = await fetch(buildUrl(template, options), {
      method: method.toUpperCase(),
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    reportContact(false);
    throw new NetworkError();
  }
  reportContact(!NO_SERVER.has(response.status));
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = (body ?? {}) as {
      title?: string;
      code?: string;
      details?: unknown;
      request_id?: string;
    };
    throw new ApiError(
      problem.title ?? "The server did not answer properly. Please try again.",
      response.status,
      problem.code ?? "unknown",
      Array.isArray(problem.details) ? problem.details : [],
      problem.request_id,
      Array.isArray(problem.details) ? {} : ((problem.details ?? {}) as Record<string, unknown>),
    );
  }
  return body as T;
}

type AccountPath<M extends Method> = Extract<Having<M, typeof PREFIX>, string>;

/** Calls that are not about one organization, such as signing in. */
export function callAccount<M extends Method, Path extends AccountPath<M>>(
  method: M,
  path: Path,
  body?: RequestBody<Operation<M, typeof PREFIX, Path>>,
): Promise<Success<Operation<M, typeof PREFIX, Path>>> {
  return call(method, `${PREFIX}${path}`, { body });
}

/** Calls about one organization. Paths, inputs and results are checked against the API. */
export function callOrg<M extends Method, Path extends OrgPath<M>>(
  method: M,
  organizationId: string,
  path: Path,
  options: Omit<CallOptions, "body"> & { body?: OrgBody<M, Path> } = {},
): Promise<OrgResult<M, Path>> {
  return call(method, `${ORGANIZATION}${path}`, {
    ...options,
    path: { ...options.path, organization_id: organizationId },
  });
}

/** Whether the server could not be reached at all. */
export function isUnreachable(error: unknown): boolean {
  return (
    error instanceof NetworkError || (error instanceof ApiError && NO_SERVER.has(error.status))
  );
}

/** Whether trying the same request again might work. */
export function isTemporary(error: unknown): boolean {
  if (error instanceof NetworkError) return true;
  return error instanceof ApiError && (error.status === 429 || error.status >= 502);
}
