/** Calls for AI study features (backend PR #73; see docs/API.md "Study features"). */

import { apiGet, apiPost } from "@/lib/api/client";
import { questionsPath, summariesPath } from "@/lib/study.mjs";

export interface ResourceSummary {
  id: string;
  course_id: string;
  resource_id: string;
  resource_title: string;
  is_latest: boolean;
  text: string;
  source: {
    extraction_id: string;
    extraction_status: string;
    partial: boolean;
    char_count: number;
    chunk_count: number;
  };
  provider: string;
  model: string;
  prompt_version: string;
  operation_ids: string[];
  usage: { input_tokens: number | null; output_tokens: number | null };
  created_at: string;
}

export interface QaSource {
  id: string;
  resource_id: string;
  resource_title: string;
  location: { start: Record<string, unknown>; end: Record<string, unknown>; label: string | null };
  excerpt: string;
}

export interface CourseAnswer {
  status: "answered" | "insufficient_evidence";
  reason:
    | null
    | "no_extracted_materials"
    | "no_relevant_material"
    | "model_found_insufficient"
    | "uncited_answer";
  answer: string | null;
  sources: QaSource[];
  removed_citations: number;
  prompt_version: string;
  resources_searched: number;
  resources_without_text: number;
  operation_id: string | null;
  provider: string | null;
  model: string | null;
  usage: { input_tokens: number | null; output_tokens: number | null } | null;
}

export interface AiTaskStatus {
  task: string;
  provider: string | null;
  model: string | null;
  external: boolean;
  ready: boolean;
  problem: string | null;
}

export interface AiStatus {
  ready: boolean;
  allow_external: boolean;
  tasks: Record<string, AiTaskStatus>;
}

// A long resource is summarized in several AI calls; a question takes one.
const SUMMARY_TIMEOUT_MS = 10 * 60_000;
const QUESTION_TIMEOUT_MS = 3 * 60_000;

export const getAiStatus = (signal?: AbortSignal) => apiGet<AiStatus>("/api/ai/status", { signal });

export const listSummaries = (courseId: string, resourceId: string, signal?: AbortSignal) =>
  apiGet<{ summaries: ResourceSummary[] }>(summariesPath(courseId, resourceId), { signal });

export const createSummary = (courseId: string, resourceId: string) =>
  apiPost<ResourceSummary>(
    summariesPath(courseId, resourceId),
    {},
    {
      timeoutMs: SUMMARY_TIMEOUT_MS,
    },
  );

export const askCourse = (courseId: string, question: string) =>
  apiPost<CourseAnswer>(questionsPath(courseId), { question }, { timeoutMs: QUESTION_TIMEOUT_MS });
