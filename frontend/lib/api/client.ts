/**
 * Central HTTP client for the FastAPI backend.
 *
 * All requests go through `apiGet` (and future helpers like `apiPost`) so that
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

export async function apiGet<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const url = apiUrl(path);
  const timeout = AbortSignal.timeout(options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;

  let response: Response;
  try {
    response = await fetch(url, { headers: { Accept: "application/json" }, signal });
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

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiError(`The backend returned an unreadable response (HTTP ${response.status}).`, {
      status: response.status,
      code: "invalid_response",
    });
  }

  if (!response.ok) {
    if (isBackendErrorBody(body)) {
      throw new ApiError(body.error.message, {
        status: response.status,
        code: body.error.code,
        details: body.error.details,
      });
    }
    throw new ApiError(`The backend returned HTTP ${response.status}.`, {
      status: response.status,
      code: "invalid_response",
      details: body,
    });
  }

  return body as T;
}
