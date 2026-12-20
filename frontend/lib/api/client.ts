/**
 * Central HTTP client for the FastAPI backend.
 *
 * All requests go through `apiGet`, `apiPost`, `apiPatch` and `apiDelete` so that
 * URLs, timeouts and error handling are consistent. Failures are thrown as
 * `ApiError`, never swallowed.
 */

import { API_BASE_URL } from "@/lib/config";

const DEFAULT_TIMEOUT_MS = 5000;

export type ApiErrorCode =
  | "network_error"
  | "timeout"
  | "invalid_response"
  // Any error code sent by the backend, e.g. "not_found" or "validation_error".
  | (string & {});

export class ApiError extends Error {
  /** HTTP status code, or null when no response was received. */
  readonly status: number | null;
  readonly code: ApiErrorCode;
  readonly details: unknown;

  constructor(
    message: string,
    options: { status: number | null; code: ApiErrorCode; details?: unknown },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.details = options.details;
  }
}

/** Shape of every error response from the backend (see backend/app/core/errors.py). */
interface BackendErrorBody {
  error: { code: string; message: string; details: unknown };
}

function isBackendErrorBody(value: unknown): value is BackendErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) {
    return false;
  }
  const error = (value as { error: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

interface RequestOptions {
  /** Abort the request, e.g. when a component unmounts. */
  signal?: AbortSignal;
  timeoutMs?: number;
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

/**
 * Header the backend requires on every state-changing request (local API
 * hardening, U5). A cross-site form cannot set it, so it blocks CSRF.
 */
const CSRF_HEADERS = { "X-Requested-With": "untitled-uni-tutor" };

async function request<T>(
  method: Method,
  path: string,
  body: unknown,
  options: RequestOptions,
): Promise<T> {
  const url = apiUrl(path);
  const timeout = AbortSignal.timeout(options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    Object.assign(headers, CSRF_HEADERS);
  }
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    // The caller cancelled the request: let them handle it.
    if (options.signal?.aborted) {
      throw error;
    }
    if (timeout.aborted) {
      throw new ApiError(`The backend at ${API_BASE_URL} did not respond in time.`, {
        status: null,
        code: "timeout",
      });
    }
    throw new ApiError(`Could not reach the backend at ${API_BASE_URL}. Is it running?`, {
      status: null,
      code: "network_error",
      details: error instanceof Error ? error.message : error,
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    throw new ApiError(`The backend returned an unreadable response (HTTP ${response.status}).`, {
      status: response.status,
      code: "invalid_response",
    });
  }

  if (!response.ok) {
    if (isBackendErrorBody(parsed)) {
      throw new ApiError(parsed.error.message, {
        status: response.status,
        code: parsed.error.code,
        details: parsed.error.details,
      });
    }
    throw new ApiError(`The backend returned HTTP ${response.status}.`, {
      status: response.status,
      code: "invalid_response",
      details: parsed,
    });
  }

  return parsed as T;
}

export function apiGet<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return request<T>("GET", path, undefined, options);
}

export function apiPost<T>(path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
  return request<T>("POST", path, body, options);
}

export function apiPatch<T>(path: string, body: unknown, options: RequestOptions = {}): Promise<T> {
  return request<T>("PATCH", path, body, options);
}

export function apiDelete(path: string, options: RequestOptions = {}): Promise<void> {
  return request<void>("DELETE", path, undefined, options);
}

/** Upload one file as the raw request body (the only non-JSON request the backend takes). */
export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const timeout = AbortSignal.timeout(120_000);
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "POST",
      headers: {
        ...CSRF_HEADERS,
        Accept: "application/json",
        "Content-Type": "application/octet-stream",
        ...(file.type ? { "X-File-Type": file.type } : {}),
      },
      body: file,
      signal: timeout,
    });
  } catch {
    throw new ApiError(`Could not upload to ${API_BASE_URL}.`, {
      status: null,
      code: "network_error",
    });
  }
  const parsed: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (isBackendErrorBody(parsed)) {
      throw new ApiError(parsed.error.message, {
        status: response.status,
        code: parsed.error.code,
        details: parsed.error.details,
      });
    }
    throw new ApiError(`Upload failed (HTTP ${response.status}).`, {
      status: response.status,
      code: "invalid_response",
    });
  }
  return parsed as T;
}

/** A readable message for any error thrown by the helpers above. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
