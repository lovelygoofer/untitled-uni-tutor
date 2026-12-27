/** Types and calls for course import and the course workspace (backend #31). */

import { apiDelete, apiGet, apiPatch, apiPost, apiUrl } from "@/lib/api/client";

import type { UploadLimits } from "@/lib/uploads.mjs";

export interface EditionCandidate {
  provider: string;
  provider_course_uid: string;
  course_number: string;
  title: string;
  term: string | null;
  year: string | null;
  level: string | null;
  instructors: string[];
  resource_types: string[];
  download_available: boolean;
  source_url: string;
  match: "exact" | "related" | "title" | "url";
  extra_course_numbers: string[];
  description: string | null;
  license_url: string | null;
  note: string | null;
}

export type RunStatus =
  | "queued"
  | "cancelling"
  | "pending"
  | "acquiring"
  | "parsing"
  | "awaiting_selection"
  | "downloading"
  | "completed"
  | "completed_with_errors"
  | "failed"
  | "cancelled"
  | "interrupted";

export interface ReportItem {
  resource_id: string;
  title: string;
  url: string | null;
  status: string;
  reason?: string;
  size_bytes?: number;
  extraction?: { status: string | null; char_count?: number | null } | null;
}

export interface ImportReport {
  warnings?: string[];
  inventory?: {
    pages: number;
    resources: number;
    assignments: number;
    proposed: Record<string, number>;
  };
  downloads?: Record<string, number>;
  items?: ReportItem[];
  link_only?: { resource_id: string; title: string; reason: string | null; url: string }[];
}

export interface ImportRun {
  id: string;
  course_id: string | null;
  provider_course_uid: string | null;
  source_url: string;
  mode: string;
  kind: string;
  status: RunStatus;
  progress: {
    phase?: string;
    done?: number;
    total?: number;
    downloaded?: number;
    bytes_received?: number;
    title?: string | null;
    queue_order?: number;
    queue_phase?: "metadata" | "download";
    eta_seconds?: number | null;
  };
  report: ImportReport;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface CourseProgress {
  syllabus_total: number;
  syllabus_completed: number;
  assignments_total: number;
  assignments_completed: number;
  resources_total: number;
  resources_downloaded: number;
  /** Kept from an earlier import, but no longer at the source; not in the totals above. */
  resources_removed?: number;
}

export interface Course {
  id: string;
  provider: string;
  provider_course_uid: string;
  course_number: string;
  title: string;
  term: string | null;
  year: string | null;
  level: string | null;
  instructors: string[];
  description: string | null;
  original_url: string;
  license_url: string | null;
  attribution_text: string | null;
  imported_at: string;
  updated_at: string;
  progress?: CourseProgress;
  last_import?: ImportRun | null;
}

export type CompletionStatus = "not_started" | "in_progress" | "completed" | "skipped";

export interface SyllabusItem {
  id: string;
  parent_id: string | null;
  title: string;
  item_type: string;
  description: string | null;
  body_text: string | null;
  sequence_number: number | null;
  source_url: string | null;
  original_deadline: string | null;
  personal_scheduled_date: string | null;
  completion_status: CompletionStatus;
  removed_upstream: boolean;
}

export interface Assignment {
  id: string;
  course_id: string;
  syllabus_item_id: string | null;
  title: string;
  kind: string;
  instructions: string | null;
  sequence_number: number | null;
  original_deadline: string | null;
  personal_deadline: string | null;
  problem_resource_id: string | null;
  solution_resource_id: string | null;
  pairing_source: string | null;
  needs_review: boolean;
  completion_status: CompletionStatus;
  completed_at: string | null;
  source: "user" | "provider";
  course?: { id: string; course_number: string; title: string };
}

export interface Resource {
  id: string;
  title: string;
  kind: string;
  category: string;
  sequence_number?: number | null;
  sequence_source?: string | null;
  learning_resource_types: string[];
  original_url: string | null;
  source_file_url: string | null;
  external_urls: Record<string, string>;
  expected_size_bytes: number | null;
  expected_mime_type: string | null;
  size_bytes: number | null;
  download_status: string;
  download_error: string | null;
  /** saved, link_only, unavailable, failed, selected or not_selected (resource list only). */
  state?: string;
  /** The saved file's newest extraction (resource list only; null when nothing is saved). */
  extraction_status?: string | null;
  extraction_outcome?:
    "pending" | "processed" | "partial" | "no_text" | "failed" | "not_requested" | null;
  extraction_error?: { code: string | null; message: string | null } | null;
  rights_class: string;
  rights_source: string | null;
  license_name: string | null;
  license_url: string | null;
  attribution_text: string | null;
  file_id: string | null;
  /** The saved bytes were found in local storage (null where not checked). */
  local_file?: boolean | null;
  syllabus_item_id: string | null;
  assignment_id: string | null;
  removed_upstream: boolean;
  metadata_fetched: boolean;
  proposed_action?: "download" | "link" | "downloaded";
  proposal_reason?: string | null;
}

/** One block of the source syllabus, as plain text (#80). Never HTML. */
export type SyllabusBlock =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph" | "list_item"; text: string }
  | { kind: "table_row"; cells: string[]; header: boolean };

/** The source's syllabus page, separate from the list of course pages. */
export interface OfficialSyllabus {
  status: "available" | "unavailable";
  reason: string | null;
  item_id: string | null;
  title: string | null;
  source_url: string | null;
  blocks: SyllabusBlock[] | null;
  text: string | null;
}

/** Catalogue facts about the course, shown in Overview. */
export interface CourseSpecifications {
  course_number: string | null;
  extra_course_numbers: string[];
  term: string | null;
  year: string | null;
  level: string | null;
  instructors: string[];
  departments: string[];
  topics: string[];
  learning_resource_types: string[];
  license_url: string | null;
  original_url: string | null;
}

export interface CourseWorkspace extends Course {
  syllabus: SyllabusItem[];
  official_syllabus?: OfficialSyllabus;
  specifications?: CourseSpecifications;
  assignments: Assignment[];
  progress: CourseProgress;
}

// Searching may fetch up to 15 course records at one request per second.
const SEARCH_TIMEOUT_MS = 60_000;

export const searchOcw = (q: string, signal?: AbortSignal) =>
  apiGet<{ candidates: EditionCandidate[] }>(
    `/api/providers/ocw/search?q=${encodeURIComponent(q)}`,
    { signal, timeoutMs: SEARCH_TIMEOUT_MS },
  );

export const startImport = (edition: EditionCandidate, fullScan = false) =>
  apiPost<ImportRun>(
    "/api/imports",
    {
      provider: "ocw",
      source_url: edition.source_url,
      provider_course_uid: edition.provider_course_uid,
      mode: "web",
      full_scan: fullScan,
    },
    { timeoutMs: 30_000 },
  );

export const getImport = (id: string, signal?: AbortSignal) =>
  apiGet<ImportRun>(`/api/imports/${id}`, { signal });

export const listImports = (signal?: AbortSignal) =>
  apiGet<{ imports: ImportRun[] }>("/api/imports?limit=20", { signal });

export const getInventory = (id: string) =>
  apiGet<{ run: ImportRun; course: Course | null; resources: Resource[] }>(
    `/api/imports/${id}/inventory`,
    { timeoutMs: 20_000 },
  );

export const submitSelection = (id: string, resourceIds: string[]) =>
  apiPost<ImportRun>(`/api/imports/${id}/selection`, { resource_ids: resourceIds });

export const retryImport = (id: string) => apiPost<ImportRun>(`/api/imports/${id}/retry`);
export const cancelImport = (id: string) => apiPost<ImportRun>(`/api/imports/${id}/cancel`);
export const moveImport = (id: string, direction: "up" | "down") =>
  apiPost<ImportRun>(`/api/imports/${id}/move?direction=${direction}`);

export const listCourses = (signal?: AbortSignal) =>
  apiGet<{ courses: Course[] }>("/api/courses", { signal });
export const getCourse = (id: string) => apiGet<CourseWorkspace>(`/api/courses/${id}`);
export const getCourseResources = (id: string) =>
  apiGet<{ resources: Resource[] }>(`/api/courses/${id}/resources`);
export const refreshCourse = (id: string) =>
  apiPost<ImportRun>(`/api/courses/${id}/refresh`, undefined, { timeoutMs: 30_000 });
export const deleteCourse = (id: string) => apiDelete(`/api/courses/${id}`);

export const patchSyllabusItem = (
  id: string,
  body: {
    completion_status?: CompletionStatus;
    personal_scheduled_date?: string;
    clear_scheduled_date?: boolean;
  },
) => apiPatch<SyllabusItem>(`/api/syllabus-items/${id}`, body);

export const listAssignments = () => apiGet<{ assignments: Assignment[] }>("/api/assignments");

export const patchAssignment = (
  id: string,
  body: {
    title?: string;
    instructions?: string;
    personal_deadline?: string;
    clear_deadline?: boolean;
    completion_status?: CompletionStatus;
    needs_review?: boolean;
  },
) => apiPatch<Assignment>(`/api/assignments/${id}`, body);

export const createAssignment = (
  courseId: string,
  body: { title: string; kind?: string; personal_deadline?: string; instructions?: string },
) => apiPost<Assignment>(`/api/courses/${courseId}/assignments`, body);

export const deleteAssignment = (id: string) => apiDelete(`/api/assignments/${id}`);

export const resourceFileUrl = (id: string) => apiUrl(`/api/resources/${id}/file`);

export const ACTIVE_RUN_STATUSES: RunStatus[] = [
  "queued",
  "cancelling",
  "pending",
  "acquiring",
  "parsing",
  "downloading",
];

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const CATEGORY_LABELS: Record<string, string> = {
  syllabus: "Syllabus",
  lecture_notes: "Lecture notes",
  lecture_video: "Lecture videos",
  lecture_audio: "Lecture audio",
  problem_set: "Problem sets",
  problem_set_solution: "Problem set solutions",
  exam: "Exams",
  exam_solution: "Exam solutions",
  exam_supplement: "Exam materials",
  reading: "Readings",
  recitation_notes: "Recitation notes",
  recitation_video: "Recitation videos",
  worked_example: "Worked examples",
  project: "Projects",
  tool: "Tools",
  instructor_insights: "Instructor insights",
  captions: "Captions",
  transcript: "Transcripts",
  video: "Videos",
  other: "Other",
};

export const categoryLabel = (c: string) => CATEGORY_LABELS[c] ?? c.replaceAll("_", " ");

export interface SubmissionFile {
  id: string;
  sequence: number;
  original_filename: string;
  size_bytes: number;
  detected_kind: string | null;
  extraction_status: string;
  /** Why there is no full text; reported apart from the upload, which succeeded. */
  extraction_error?: { code: string | null; message: string | null } | null;
  extraction_retryable?: boolean;
  extraction_id: string | null;
  created_at: string;
}

export interface Submission {
  id: string;
  assignment_id: string;
  attempt_number: number;
  status: "draft" | "submitted" | "evaluated" | "reviewed";
  notes: string | null;
  submitted_at: string | null;
  created_at: string;
  files: SubmissionFile[];
}

export const listSubmissions = (assignmentId: string) =>
  apiGet<{ submissions: Submission[] }>(`/api/assignments/${assignmentId}/submissions`);
export const openDraft = (assignmentId: string) =>
  apiPost<Submission>(`/api/assignments/${assignmentId}/submissions`, {});
export const getUploadLimits = () => apiGet<UploadLimits>("/api/submissions/limits");
/** Base64 of a file's bytes, for the JSON upload body (the API is JSON-only, U5). */
async function fileToBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

export const uploadSubmissionFile = async (submissionId: string, file: File) =>
  apiPost<SubmissionFile>(
    `/api/submissions/${submissionId}/files`,
    {
      filename: file.name,
      content_base64: await fileToBase64(file),
      declared_mime: file.type || null,
    },
    { timeoutMs: 120_000 },
  );
export const addTypedAnswer = (submissionId: string, text: string) =>
  apiPost<SubmissionFile>(`/api/submissions/${submissionId}/text`, { text });
export const removeSubmissionFile = (fileId: string) =>
  apiDelete(`/api/submission-files/${fileId}`);
export const discardSubmissionDraft = (submissionId: string) =>
  apiDelete(`/api/submissions/${submissionId}`);
export const submitSubmission = (submissionId: string) =>
  apiPost<Submission>(`/api/submissions/${submissionId}/submit`);
export const retrySubmissionExtraction = (fileId: string) =>
  apiPost<SubmissionFile>(`/api/submission-files/${fileId}/extraction`);
export const getSubmissionText = (fileId: string) =>
  apiGet<{ status: string; blocks: { type: string; text: string }[] }>(
    `/api/submission-files/${fileId}/text`,
  );
