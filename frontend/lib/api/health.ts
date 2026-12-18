/** Types and request for GET /api/health (see backend/app/schemas/health.py). */

import { apiGet } from "@/lib/api/client";

export interface AppInfo {
  name: string;
  version: string;
  environment: string;
}

export interface DatabaseHealth {
  status: "ok" | "unavailable";
  error: string | null;
  current_revision: string | null;
  head_revision: string | null;
  migrations_up_to_date: boolean | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app: AppInfo;
  database: DatabaseHealth;
  /** ISO 8601 timestamp (UTC). */
  checked_at: string;
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>("/api/health", { signal });
}
