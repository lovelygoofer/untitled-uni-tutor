import type {
  Evaluation,
  EvaluationItem,
  EvaluationRequestBody,
  EvaluationSummary,
  ReviewAction,
  ReviewRequestBody,
} from "./api/evaluations";
import type { Submission } from "./api/courses";

export const paths: {
  evaluations(submissionId: string): string;
  evaluation(evaluationId: string): string;
  reviews(submissionId: string, evaluationId: string): string;
  accepted(assignmentId: string): string;
};
export const NOT_OFFICIAL: string;
export const MAX_COMMENT: number;
export const MAX_REASON: number;
export const MAX_CONTEXT: number;

export function modeLabel(evaluation: { mode: string; provisional: boolean }): {
  mode: "Rubric-based" | "Provisional";
  provisional: boolean;
  text: string;
};
export const REVIEW_LABELS: Record<string, string>;
export function reviewLabel(state: string | null | undefined): string;
export const ACTION_LABELS: Record<ReviewAction, string>;
export function formatMarks(value: number | null | undefined): string | null;
export function itemMarks(item: { marks: number | null; max_marks: number | null }): string | null;
export function validTotal(
  source:
    | { score: { total_marks: number | null; max_marks: number | null; available: boolean } }
    | { total_marks: number | null; max_marks: number | null }
    | null
    | undefined,
): { total: number; max: number; text: string } | null;
export const VERDICT_LABELS: Record<string, string>;
export function verdictLabel(verdict: string | null | undefined): string | null;
export const REASON_LABELS: Record<string, string>;
export const NOTE_LABELS: Record<string, string>;
export function reasonText(
  entry: { code: string; detail?: string | null },
  labels: Record<string, string>,
): string;
export function challengeableItems(evaluation: Evaluation): { key: string; marks: string | null }[];
export function reviewBody(
  action: ReviewAction,
  comment: string,
  itemArguments: Record<string, string>,
): { body: ReviewRequestBody; error?: undefined } | { error: string; body?: undefined };
export function evaluationBody(options?: {
  contextNote?: string;
  supersedes?: string | null;
  reason?: string;
}): EvaluationRequestBody;
export interface EvaluationFailure {
  code: string | null;
  title: string;
  message: string | null;
  items: string[];
  evaluationId: string | null;
}
export function evaluationError(error: unknown): EvaluationFailure;
export function historyByAttempt(
  submissions: Submission[],
  histories: Record<string, EvaluationSummary[] | undefined>,
): { submission: Submission; evaluations: EvaluationSummary[] | null }[];
export function comparable(
  submissions: Submission[],
  histories: Record<string, EvaluationSummary[] | undefined>,
): (EvaluationSummary & { attempt_number: number | null })[];
export interface CompareRow {
  key: string;
  left: { marks: string | null; verdict: string | null } | null;
  right: { marks: string | null; verdict: string | null } | null;
  delta: number | null;
}
export function compareItems(left: Evaluation | null, right: Evaluation | null): CompareRow[];
export function challengeDraftKey(evaluationId: string): string;
export interface ChallengeDraft {
  comment: string;
  items: Record<string, string>;
}
export function readChallengeDraft(
  storage: () => Storage | null | undefined,
  evaluationId: string,
): ChallengeDraft;
export function saveChallengeDraft(
  storage: () => Storage | null | undefined,
  evaluationId: string,
  draft: ChallengeDraft,
): boolean;
export function pendingExtraction(
  submission: { files?: { extraction_status: string; original_filename: string }[] } | null,
): string[];
export function failureStillApplies(
  error: { code: string | null } | null,
  submission: { files?: { extraction_status: string; original_filename: string }[] } | null,
): boolean;
export type { EvaluationItem };
