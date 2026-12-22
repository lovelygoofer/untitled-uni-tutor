import { apiGet, apiPost, ApiError, errorMessage } from "@/lib/api/client";

export type Summary = {
  id: string;
  text: string;
  provider: string;
  model: string;
  created_at: string;
  is_latest: boolean;
  source: { extraction_status: string; partial: boolean; char_count: number };
};
export type Citation = {
  id: string;
  resource_id: string;
  resource_title: string;
  location: { label: string };
  excerpt: string;
};
export type Answer = {
  status: "answered" | "insufficient_evidence";
  reason: string | null;
  answer: string | null;
  sources: Citation[];
  removed_citations: number;
};
export type Evaluation = {
  id: string;
  state: string;
  mode: string;
  provisional: boolean;
  created_at: string;
  provider: string;
  model: string;
  error?: unknown;
  supersedes_evaluation_id?: string | null;
  confidence?: unknown;
  score?: unknown;
  questions?: unknown[];
  strengths?: unknown[];
  improvements?: unknown[];
  provisional_reasons?: unknown[];
  notes?: unknown[];
  summary?: string;
};
const segment = encodeURIComponent;
const summaryPath = (c: string, r: string) =>
  `/api/courses/${segment(c)}/resources/${segment(r)}/summaries`;
const evaluationPath = (s: string) => `/api/submissions/${segment(s)}/evaluations`;
const longRequest = { timeoutMs: 900_000 };
export const summaries = (c: string, r: string) =>
  apiGet<{ summaries: Summary[] }>(summaryPath(c, r));
export const generateSummary = (c: string, r: string) =>
  apiPost<Summary>(summaryPath(c, r), {}, longRequest);
export const askCourse = (c: string, question: string) =>
  apiPost<Answer>(`/api/courses/${segment(c)}/questions`, { question }, longRequest);
export const evaluations = (s: string) =>
  apiGet<{ evaluations: Evaluation[] }>(evaluationPath(s));
export const evaluate = (s: string, body: unknown) =>
  apiPost<Evaluation>(evaluationPath(s), body, longRequest);
export const evaluationDetail = (id: string) =>
  apiGet<Evaluation>(`/api/evaluations/${segment(id)}`);
export function studyError(error: unknown) {
  if (error instanceof ApiError) return `${error.code}: ${error.message}`;
  return errorMessage(error);
}
