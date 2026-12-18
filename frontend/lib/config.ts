/**
 * Frontend configuration read from environment variables.
 *
 * NEXT_PUBLIC_ variables are inlined into the browser bundle when the app is
 * built or the dev server starts, so they must be referenced directly as
 * `process.env.NEXT_PUBLIC_...` (not through a dynamic lookup).
 */

const DEFAULT_API_BASE_URL = "http://localhost:8000";

function normalizeBaseUrl(value: string | undefined): string {
  const trimmed = value?.trim();
  if (!trimmed) {
    return DEFAULT_API_BASE_URL;
  }
  return trimmed.replace(/\/+$/, "");
}

export const API_BASE_URL = normalizeBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL);

export const APP_NAME = "Untitled Uni Tutor";
