"use client";

import { useCallback, useEffect, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { getHealth, type HealthResponse } from "@/lib/api/health";

export type HealthCheckState =
  | { kind: "loading" }
  | { kind: "success"; data: HealthResponse }
  | { kind: "error"; error: ApiError };

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  const message = error instanceof Error ? error.message : "Unknown error";
  return new ApiError(message, { status: null, code: "unknown_error", details: error });
}

/** Requests the backend health endpoint and exposes the result plus a retry function. */
export function useHealthCheck(): { state: HealthCheckState; retry: () => void } {
  const [state, setState] = useState<HealthCheckState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    getHealth(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) {
          setState({ kind: "success", data });
        }
      },
      (error: unknown) => {
        if (controller.signal.aborted) {
          return; // The component unmounted or a newer request started.
        }
        console.error("Health check failed:", error);
        setState({ kind: "error", error: toApiError(error) });
      },
    );

    return () => controller.abort();
  }, [attempt]);

  const retry = useCallback(() => {
    setState({ kind: "loading" });
    setAttempt((current) => current + 1);
  }, []);

  return { state, retry };
}
