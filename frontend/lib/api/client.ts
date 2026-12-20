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

export function apiGet<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return apiRequest<T>(path, "GET", undefined, options);
}

export function apiWrite<T>(
  path: string,
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  body: unknown = null,
  options: RequestOptions = {},
): Promise<T> {
  return apiRequest<T>(path, method, body, options);
}

async function apiRequest<T>(
  path: string,
  method: string,
  body: unknown,
  options: RequestOptions,
): Promise<T> {
  const url = apiUrl(path);
  const timeout = AbortSignal.timeout(options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers:
        method === "GET"
          ? { Accept: "application/json" }
          : {
              Accept: "application/json",
              "Content-Type": "application/json",
              "X-Requested-With": "untitled-uni-tutor",
            },
      body: method === "GET" ? undefined : JSON.stringify(body),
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

  if (response.status === 204) return undefined as T;

  let responseBody: unknown;
  try {
    responseBody = await response.json();
  } catch {
    throw new ApiError(`The backend returned an unreadable response (HTTP ${response.status}).`, {
      status: response.status,
      code: "invalid_response",
    });
  }

  if (!response.ok) {
    if (isBackendErrorBody(responseBody)) {
      throw new ApiError(responseBody.error.message, {
        status: response.status,
        code: responseBody.error.code,
        details: responseBody.error.details,
      });
    }
    throw new ApiError(`The backend returned HTTP ${response.status}.`, {
      status: response.status,
      code: "invalid_response",
      details: responseBody,
    });
  }

  return responseBody as T;
}

export function apiPost<T>(path: string, body: unknown = {}, options: RequestOptions = {}) {
  return apiWrite<T>(path, "POST", body, options);
}

export function apiPatch<T>(path: string, body: unknown, options: RequestOptions = {}) {
  return apiWrite<T>(path, "PATCH", body, options);
}

export function apiDelete(path: string, options: RequestOptions = {}): Promise<void> {
  return apiWrite<void>(path, "DELETE", null, options);
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
