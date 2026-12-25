import type { Resource } from "./api/courses";
import type { AiStatus, CourseAnswer, QaSource, ResourceSummary } from "./api/study";

export function summariesPath(courseId: string, resourceId: string): string;
export function questionsPath(courseId: string): string;
export const MAX_QUESTION_CHARS: number;

export interface SummaryEligibility {
  eligible: boolean;
  kind: "ready" | "partial" | "pending" | "no_text" | "failed" | "not_extracted" | "no_file";
  message: string | null;
}
export function summaryEligibility(resource: Resource): SummaryEligibility;
export function aiTaskNotice(
  status: AiStatus | null,
  task: string,
  online?: boolean,
): string | null;
export interface AiTaskRow {
  task: string;
  label: string;
  ready: boolean;
  model: string;
  where: string | null;
  problem: string | null;
}
export function aiTaskRows(status: AiStatus | null): AiTaskRow[];
export function studyError(error: unknown): {
  code: string | null;
  title: string;
  message: string | null;
};
export function addSummary(history: ResourceSummary[], created: ResourceSummary): ResourceSummary[];
export function summaryMatches(
  summary: ResourceSummary | null | undefined,
  courseId: string,
  resourceId: string,
): boolean;
export const INSUFFICIENT_REASONS: Record<string, string>;
export function classifyAnswer(response: CourseAnswer | null | undefined): {
  kind: "answered" | "insufficient" | "invalid";
  message: string | null;
};
export type CitationSegment = { type: "text"; text: string } | { type: "cite"; ids: string[] };
export function citationSegments(answer: string, sources: QaSource[]): CitationSegment[];
export function sourceAnchor(entryId: string, sourceId: string): string;
export type TextBlock =
  | { type: "heading"; text: string }
  | { type: "paragraph"; text: string }
  | { type: "list"; ordered: boolean; items: string[] };
export function textBlocks(text: string): TextBlock[];
export function inlineSpans(text: string): { strong: boolean; text: string }[];
export const LONG_SUMMARY_CHARS: number;
export function formatTokens(
  usage: { input_tokens: number | null; output_tokens: number | null } | null | undefined,
): string | null;
