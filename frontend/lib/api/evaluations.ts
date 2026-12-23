/** Assignment evaluation (PR #74) and review lifecycle (PR #75); see docs/API.md. */

import { apiGet, apiPost } from "@/lib/api/client";
import { paths } from "@/lib/evaluations.mjs";

export type ReviewState = "unreviewed" | "accepted" | "challenged" | "dismissed";
export type ReviewAction = "accepted" | "challenged" | "dismissed";

/** An entry of `GET /api/submissions/{id}/evaluations`. */
export interface EvaluationSummary {
  id: string;
  submission_id: string;
  state: "completed" | "failed";
  mode: "rubric_based" | "provisional";
  official: false;
  label: string;
  provisional: boolean;
  total_marks: number | null;
  max_marks: number | null;
  confidence: string | null;
  verdict_summary: Record<string, number> | null;
  error: { code: string | null; message: string | null } | null;
  is_latest: boolean;
  supersedes_evaluation_id: string | null;
  provider: string | null;
  model: string | null;
  created_at: string;
  review_state: ReviewState;
}

export interface EvaluationReference {
  id: string;
  kind: string;
  resource_id: string | null;
  title: string | null;
  location: unknown;
  label: string | null;
  excerpt: string | null;
}

export interface EvaluationIssue {
  description: string;
  kind: string;
  severity: string;
  marks_deducted: number | null;
  evidence: { quote: string | null; missing: boolean } | null;
  references?: string[];
}

export interface EvaluationItem {
  id: string;
  key: string;
  question_key: string;
  part_key: string | null;
  level: "question" | "part";
  graded: boolean;
  verdict: string | null;
  marks: number | null;
  max_marks: number | null;
  answer_found: boolean | null;
  rationale: string | null;
  correct_aspects: string[];
  issues: EvaluationIssue[];
  criteria: {
    criterion: string;
    source: string | null;
    marks_awarded: number | null;
    max_marks: number | null;
    comment: string | null;
  }[];
  solution_comparison: string | null;
  references: EvaluationReference[];
  strengths: unknown[];
  improvements: unknown[];
  confidence: string | null;
  uncertainty: string | null;
  ambiguous_question: boolean | null;
  suspected_instructions_in_submission: boolean | null;
  alternative_method: boolean | null;
}

export interface EvaluationQuestion extends EvaluationItem {
  parts: EvaluationItem[];
}

export interface CodedEntry {
  code: string;
  origin?: string;
  detail?: string | null;
}

/** `GET /api/evaluations/{id}` and the 201 of `POST …/evaluations`. */
export interface Evaluation extends Omit<EvaluationSummary, "confidence"> {
  assignment_id: string;
  course_id: string;
  basis: { rubric: boolean; solution: boolean; independent: boolean };
  provisional_reasons: CodedEntry[];
  notes: CodedEntry[];
  confidence: { source: string | null; model: string | null; overall: string | null };
  score: { total_marks: number | null; max_marks: number | null; available: boolean };
  summary: string | null;
  strengths: { item_key: string | null; text: string }[];
  improvements: { item_key: string | null; text: string }[];
  questions: EvaluationQuestion[];
  structure_source: string | null;
  context_note: string | null;
  reassessment_reason: string | null;
  superseded_by: string[];
  prompt_version: string | null;
  operation_ids: string[];
  usage: { input_tokens: number | null; output_tokens: number | null };
}

export interface EvaluationReview {
  id: string;
  evaluation_id: string;
  action: ReviewAction;
  previous_state: ReviewState;
  comment: string | null;
  item_challenges: { item_key: string; argument: string }[];
  sequence: number;
  created_at: string;
}

export interface ReviewHistory {
  evaluation_id: string;
  review_state: ReviewState;
  allowed_actions: ReviewAction[];
  reviews: EvaluationReview[];
}

export interface AssignmentResult {
  assignment_id: string;
  evaluations_considered: number;
  status: "accepted" | "not_accepted" | "none";
  label: string | null;
  evaluation: (EvaluationSummary & { attempt_number: number | null }) | null;
  accepted_review: EvaluationReview | null;
}

export interface EvaluationRequestBody {
  context_note?: string;
  supersedes_evaluation_id?: string;
  reassessment_reason?: string;
}

export interface ReviewRequestBody {
  action: ReviewAction;
  comment?: string;
  item_challenges?: { item_key: string; argument: string }[];
}

// An evaluation makes one AI call per graded item, with retries; allow for it.
const EVALUATION_TIMEOUT_MS = 15 * 60_000;

export const listEvaluations = (submissionId: string, signal?: AbortSignal) =>
  apiGet<{ evaluations: EvaluationSummary[] }>(paths.evaluations(submissionId), { signal });

export const getEvaluation = (evaluationId: string, signal?: AbortSignal) =>
  apiGet<Evaluation>(paths.evaluation(evaluationId), { signal });

export const createEvaluation = (submissionId: string, body: EvaluationRequestBody) =>
  apiPost<Evaluation>(paths.evaluations(submissionId), body, {
    timeoutMs: EVALUATION_TIMEOUT_MS,
  });

export const listReviews = (submissionId: string, evaluationId: string, signal?: AbortSignal) =>
  apiGet<ReviewHistory>(paths.reviews(submissionId, evaluationId), { signal });

export const createReview = (submissionId: string, evaluationId: string, body: ReviewRequestBody) =>
  apiPost<EvaluationReview & { review_state: ReviewState }>(
    paths.reviews(submissionId, evaluationId),
    body,
  );

export const getAssignmentResult = (assignmentId: string, signal?: AbortSignal) =>
  apiGet<AssignmentResult>(paths.accepted(assignmentId), { signal });
