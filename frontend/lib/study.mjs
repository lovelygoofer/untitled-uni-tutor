import { OFFLINE_AI } from "./connectivity.mjs";

/**
 * Presentation logic for AI study features: resource summaries and grounded course
 * Q&A (backend PR #73). Pure functions only; the API calls live in lib/api/study.ts.
 * Field names follow docs/API.md ("Study features") exactly.
 */

const seg = (value) => encodeURIComponent(String(value));

export function summariesPath(courseId, resourceId) {
  return "/api/courses/" + seg(courseId) + "/resources/" + seg(resourceId) + "/summaries";
}

export function questionsPath(courseId) {
  return "/api/courses/" + seg(courseId) + "/questions";
}

export const MAX_QUESTION_CHARS = 2000;

/**
 * Whether a resource can be summarized, judged from the resource list's own fields
 * (`state`, `extraction_outcome`, `extraction_error`). The backend still decides;
 * this only avoids requests that are certain to be refused and says why.
 */
export function summaryEligibility(resource) {
  const state = resource.state ?? (resource.file_id ? "saved" : null);
  if (state !== "saved") {
    return {
      eligible: false,
      kind: "no_file",
      message:
        "This resource has no saved file, so there is no text to summarize. " +
        "Download it from the source first.",
    };
  }
  const outcome = resource.extraction_outcome ?? null;
  const reason = resource.extraction_error?.message ?? null;
  switch (outcome) {
    case "processed":
      return { eligible: true, kind: "ready", message: null };
    case "partial":
      return {
        eligible: true,
        kind: "partial",
        message:
          "Only part of this file's text could be extracted, so a summary covers that part only." +
          (reason ? " " + reason : ""),
      };
    case "pending":
      return {
        eligible: false,
        kind: "pending",
        message: "Text extraction is still running. Try again when it has finished.",
      };
    case "no_text":
      return {
        eligible: false,
        kind: "no_text",
        message: "No usable text was found in this file." + (reason ? " " + reason : ""),
      };
    case "failed":
      return {
        eligible: false,
        kind: "failed",
        message: "Text extraction failed for this file." + (reason ? " " + reason : ""),
      };
    default:
      return {
        eligible: false,
        kind: "not_extracted",
        message: "This file has not been processed for text yet, so it cannot be summarized.",
      };
  }
}

const AI_PROBLEMS = {
  not_configured:
    "No AI provider is configured for this feature. Configure one in the backend settings.",
  consent_required:
    "This feature would send course text to an external AI provider, which is not allowed yet. " +
    "Enable external AI in the backend settings to use it.",
  missing_credentials: "The AI provider for this feature has no API key configured in the backend.",
};

/**
 * A notice for a task in `GET /api/ai/status`, or null when the task is ready or
 * unknown. While offline a hosted (external) provider cannot be reached, so the task
 * is unavailable whatever its configuration; a local provider is not affected (#53).
 */
export function aiTaskNotice(status, task, online = true) {
  const entry = status?.tasks?.[task];
  if (!online && entry?.external !== false) return OFFLINE_AI;
  if (!entry || entry.ready) return null;
  return AI_PROBLEMS[entry.problem] ?? "This AI feature is not ready in the backend settings.";
}

const AI_TASKS = [
  ["course_summary", "Resource summaries"],
  ["course_qa", "Course questions"],
  ["assignment_evaluation", "Assignment evaluation"],
];

/** The AI features of this app and how the backend has configured each, for Settings. */
export function aiTaskRows(status) {
  return AI_TASKS.filter(([task]) => status?.tasks?.[task]).map(([task, label]) => {
    const entry = status.tasks[task];
    return {
      task,
      label,
      ready: entry.ready,
      model: [entry.provider, entry.model].filter(Boolean).join(" · ") || "No provider chosen",
      where: entry.provider
        ? entry.external
          ? "Sends text to an external AI provider"
          : "Runs on this computer"
        : null,
      problem: aiTaskNotice(status, task),
    };
  });
}

const ERROR_HINTS = {
  consent_required: AI_PROBLEMS.consent_required,
  not_configured: AI_PROBLEMS.not_configured,
  missing_credentials: AI_PROBLEMS.missing_credentials,
  auth_failed: "The AI provider rejected the configured credentials.",
  rate_limited: "The AI provider is rate limiting requests. Wait a moment and try again.",
  timeout: "The request took too long. Check saved history before trying again.",
  unavailable:
    "The AI provider could not be reached. Check your internet connection, then try again.",
  refusal: "The AI provider declined this request.",
  output_truncated: "The reply was cut off at the output limit, so nothing was stored.",
  invalid_output: "The AI provider returned an unusable reply. Nothing was stored.",
  no_file: "This resource has no saved file to summarize.",
  not_extracted: "This file has not been processed for text yet.",
  extraction_pending: "Text extraction is still running.",
  extraction_unavailable: "No usable text could be extracted from this file.",
  empty_source: "The extracted text of this file is empty.",
  source_too_long: "This resource is too long to summarize.",
  not_found: "This item is no longer part of the course. Reload the course.",
  network_error: "The backend could not be reached.",
};

/**
 * `{title, message}` for a failed study request. `message` is the backend's own
 * explanation (it never contains keys or paths); `title` is a short, fixed label.
 */
export function studyError(error) {
  const code = typeof error?.code === "string" ? error.code : null;
  const message = error instanceof Error ? error.message : "Something went wrong.";
  const hint = code ? ERROR_HINTS[code] : undefined;
  return { code, title: hint ?? "The request failed.", message: hint === message ? null : message };
}

/** Add a new summary at the top of the history; earlier ones are kept and marked older. */
export function addSummary(history, created) {
  return [
    { ...created, is_latest: true },
    ...history.filter((s) => s.id !== created.id).map((s) => ({ ...s, is_latest: false })),
  ];
}

/** True only when a summary response belongs to the course and resource it was asked for. */
export function summaryMatches(summary, courseId, resourceId) {
  return summary?.course_id === courseId && summary?.resource_id === resourceId;
}

export const INSUFFICIENT_REASONS = {
  no_extracted_materials:
    "This course has no extracted text yet, so there is nothing to answer from. " +
    "Save and extract some course files first.",
  no_relevant_material:
    "Nothing in this course's materials matched the question. No AI request was made.",
  model_found_insufficient: "The matching course materials do not contain enough to answer this.",
  uncited_answer: "The AI reply did not cite any course source, so it is not shown as an answer.",
};

/** How to present a Q&A response; never treats insufficient evidence as an answer. */
export function classifyAnswer(response) {
  if (
    response?.status === "answered" &&
    typeof response.answer === "string" &&
    response.sources?.length
  ) {
    return { kind: "answered", message: null };
  }
  if (response?.status === "insufficient_evidence") {
    return {
      kind: "insufficient",
      message:
        INSUFFICIENT_REASONS[response.reason] ??
        "The course materials do not provide enough evidence to answer this.",
    };
  }
  return { kind: "invalid", message: "The backend returned an answer in an unexpected form." };
}

const CITATION = /\[(S\d+(?:\s*,\s*S\d+)*)\]/g;

/**
 * Split an answer into text and citation segments. Only ids present in `sources`
 * become links; anything else stays plain text.
 */
export function citationSegments(answer, sources) {
  const known = new Set((sources ?? []).map((s) => s.id));
  const out = [];
  let last = 0;
  for (const match of answer.matchAll(CITATION)) {
    const ids = match[1].split(",").map((id) => id.trim());
    if (!ids.every((id) => known.has(id))) continue;
    if (match.index > last) out.push({ type: "text", text: answer.slice(last, match.index) });
    out.push({ type: "cite", ids });
    last = match.index + match[0].length;
  }
  if (last < answer.length) out.push({ type: "text", text: answer.slice(last) });
  return out;
}

/** A DOM id for a source card, unique to one answer in the thread. */
export function sourceAnchor(entryId, sourceId) {
  return "qa-" + entryId + "-" + sourceId;
}

/**
 * Light, safe structure for AI text: headings, bullet/numbered lists and paragraphs.
 * Returns data only; components render it as React elements (no HTML injection).
 */
export function textBlocks(text) {
  const blocks = [];
  let paragraph = [];
  let list = null;
  const flush = () => {
    if (paragraph.length) blocks.push({ type: "paragraph", text: paragraph.join(" ") });
    paragraph = [];
    if (list) blocks.push(list);
    list = null;
  };
  for (const raw of String(text ?? "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) {
      flush();
      continue;
    }
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    const bullet = /^[-*•]\s+(.*)$/.exec(line);
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line);
    if (heading) {
      flush();
      blocks.push({ type: "heading", text: heading[1] });
    } else if (bullet || numbered) {
      const ordered = Boolean(numbered);
      if (paragraph.length || (list && list.ordered !== ordered)) flush();
      list ??= { type: "list", ordered, items: [] };
      list.items.push((bullet ?? numbered)[1]);
    } else {
      if (list) flush();
      paragraph.push(line);
    }
  }
  flush();
  return blocks;
}

/** Split `**bold**` spans for inline rendering. */
export function inlineSpans(text) {
  return String(text)
    .split(/(\*\*[^*]+\*\*)/)
    .filter(Boolean)
    .map((part) =>
      part.startsWith("**") && part.endsWith("**") && part.length > 4
        ? { strong: true, text: part.slice(2, -2) }
        : { strong: false, text: part },
    );
}

export const LONG_SUMMARY_CHARS = 1500;

export function formatTokens(usage) {
  if (!usage || usage.input_tokens == null || usage.output_tokens == null) return null;
  return (
    usage.input_tokens.toLocaleString("en-US") +
    " in · " +
    usage.output_tokens.toLocaleString("en-US") +
    " out tokens"
  );
}
