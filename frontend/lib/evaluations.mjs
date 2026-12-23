/**
 * Presentation logic for AI-assisted assignment evaluation (backend PR #74) and the
 * evaluation review lifecycle (PR #75). Pure functions only; calls live in
 * lib/api/evaluations.ts. Field names follow docs/API.md exactly. Transition rules
 * are never decided here: the backend's `allowed_actions` is the only source.
 */

const seg = (value) => encodeURIComponent(String(value));

export const paths = {
  evaluations: (submissionId) => "/api/submissions/" + seg(submissionId) + "/evaluations",
  evaluation: (evaluationId) => "/api/evaluations/" + seg(evaluationId),
  reviews: (submissionId, evaluationId) =>
    "/api/submissions/" + seg(submissionId) + "/evaluations/" + seg(evaluationId) + "/reviews",
  accepted: (assignmentId) => "/api/assignments/" + seg(assignmentId) + "/accepted-evaluation",
};

export const NOT_OFFICIAL = "AI-assisted evaluation. Not an official grade.";
export const MAX_COMMENT = 2000;
export const MAX_REASON = 2000;
export const MAX_CONTEXT = 4000;

/** Rubric-based vs provisional. A rubric-based evaluation can still be marked provisional. */
export function modeLabel(evaluation) {
  if (evaluation.mode === "rubric_based") {
    return evaluation.provisional
      ? { mode: "Rubric-based", provisional: true, text: "Rubric-based · provisional" }
      : { mode: "Rubric-based", provisional: false, text: "Rubric-based" };
  }
  return {
    mode: "Provisional",
    provisional: true,
    text: "Provisional (no official rubric)",
  };
}

export const REVIEW_LABELS = {
  unreviewed: "Unreviewed",
  accepted: "Accepted by you",
  challenged: "Challenged",
  dismissed: "Dismissed",
};

export function reviewLabel(state) {
  return REVIEW_LABELS[state] ?? "Review status unknown";
}

export const ACTION_LABELS = { accepted: "Accept", challenged: "Challenge", dismissed: "Dismiss" };

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

export function formatMarks(value) {
  if (!isNum(value)) return null;
  return Number.isInteger(value) ? String(value) : String(Math.round(value * 100) / 100);
}

/** "2 / 3" for an item; "– / 3" when the item has no marks; null for verdict-only items. */
export function itemMarks(item) {
  if (!isNum(item.max_marks)) return isNum(item.marks) ? formatMarks(item.marks) : null;
  return (formatMarks(item.marks) ?? "–") + " / " + formatMarks(item.max_marks);
}

/**
 * The total only when the backend supplied a valid computed one: `score.available`
 * (or both history fields) with finite numbers and 0 ≤ total ≤ max.
 */
export function validTotal(source) {
  const score = source?.score ?? {
    total_marks: source?.total_marks,
    max_marks: source?.max_marks,
    available: source?.total_marks != null,
  };
  const { total_marks: total, max_marks: max } = score;
  if (!score.available || !isNum(total) || !isNum(max) || max <= 0) return null;
  if (total < 0 || total > max + 1e-6) return null;
  return { total, max, text: formatMarks(total) + " / " + formatMarks(max) };
}

export const VERDICT_LABELS = {
  correct: "Correct",
  minor_error: "Minor error",
  major_error: "Major error",
  incorrect: "Incorrect",
  not_attempted: "Not attempted",
};

export function verdictLabel(verdict) {
  if (!verdict) return null;
  return VERDICT_LABELS[verdict] ?? verdict.replaceAll("_", " ");
}

export const REASON_LABELS = {
  no_official_rubric: "No official rubric was used.",
  no_question_structure: "The question structure was not given, so it was inferred.",
  extraction_partial: "Only part of a file's text could be read.",
  answer_not_found: "An answer could not be found for at least one item.",
  ambiguous_question: "At least one question is ambiguous.",
  submission_contains_instructions:
    "The submission seems to contain instructions aimed at the grader; they were ignored.",
  model_low_confidence: "The AI reported low confidence.",
  validation_retry: "The AI reply needed a retry to pass validation.",
};

export const NOTE_LABELS = {
  no_official_solution: "No official solution was used.",
  solution_unusable: "The solution could not be used.",
  instructions_unusable: "The instructions could not be used.",
  code_not_executed: "Code was read as text and never run.",
  total_unknown: "A total could not be computed.",
};

export function reasonText(entry, labels) {
  const base = labels[entry.code] ?? entry.code.replaceAll("_", " ");
  return entry.detail && entry.detail !== base ? base + " " + entry.detail : base;
}

/** Items that can be challenged one by one: graded questions and parts. */
export function challengeableItems(evaluation) {
  const out = [];
  for (const q of evaluation.questions ?? []) {
    if (q.graded) out.push({ key: q.key, marks: itemMarks(q) });
    for (const p of q.parts ?? []) out.push({ key: p.key, marks: itemMarks(p) });
  }
  return out;
}

/**
 * The review request body. Mirrors the backend's own validation so the student hears
 * about a problem before anything is sent; the backend still validates everything.
 */
export function reviewBody(action, comment, itemArguments) {
  const body = { action };
  const text = (comment ?? "").trim();
  if (text) body.comment = text;
  if (action === "challenged") {
    const items = Object.entries(itemArguments ?? {})
      .map(([item_key, argument]) => ({ item_key, argument: (argument ?? "").trim() }))
      .filter((c) => c.argument);
    if (items.length) body.item_challenges = items;
    if (!text && !items.length) {
      return { error: "Explain the challenge: write a comment or argue at least one item." };
    }
  }
  if (text.length > MAX_COMMENT) return { error: "The comment is over 2000 characters." };
  if ((body.item_challenges ?? []).some((c) => c.argument.length > MAX_COMMENT)) {
    return { error: "An item argument is over 2000 characters." };
  }
  return { body };
}

/** The evaluation request body: nothing invented, empty fields left out. */
export function evaluationBody({ contextNote, supersedes, reason } = {}) {
  const body = {};
  const note = (contextNote ?? "").trim();
  if (note) body.context_note = note;
  if (supersedes) {
    body.supersedes_evaluation_id = supersedes;
    const why = (reason ?? "").trim();
    if (why) body.reassessment_reason = why;
  }
  return body;
}

const ERROR_TITLES = {
  submission_not_submitted: "This attempt is still a draft. Submit it first.",
  extraction_pending: "A file of this attempt is still being read. Try again shortly.",
  submission_too_long: "This attempt is too long to evaluate.",
  submission_unusable: "A file of this attempt has no usable text.",
  empty_submission: "This attempt has no files.",
  missing_instructions:
    "There are no assignment instructions to grade against. Add instructions to the assignment.",
  reference_unusable: "The rubric or solution has no usable text.",
  invalid_structure: "The question structure is inconsistent.",
  invalid_reassessment: "That evaluation belongs to another assignment.",
  consent_required:
    "Evaluation would send your work to an external AI provider, which is not allowed yet. " +
    "Enable external AI in the backend settings.",
  not_configured: "No AI provider is configured for assignment evaluation.",
  missing_credentials: "The AI provider for evaluation has no API key configured.",
  auth_failed: "The AI provider rejected the configured credentials.",
  rate_limited: "The AI provider is rate limiting requests. Wait and try again.",
  timeout: "The AI provider took too long. Try again.",
  unavailable: "The AI provider could not be reached. Check your internet connection.",
  provider_error: "The AI provider returned an error.",
  refusal: "The AI provider declined to evaluate this attempt.",
  output_truncated: "The AI reply was cut off at the output limit.",
  invalid_output: "The AI reply failed validation twice, so it was not used.",
  invalid_review_transition: "That review action is not allowed now.",
  evaluation_not_reviewable: "A failed evaluation cannot be reviewed.",
  invalid_review: "The review could not be recorded.",
  review_conflict: "Another review was recorded at the same moment. Reload and try again.",
  not_found: "Not found. It may have been deleted; reload.",
  validation_error: "The request was not valid.",
  network_error: "The backend could not be reached.",
};

const STATE_WORDS = {
  unreviewed: "unreviewed",
  accepted: "accepted",
  challenged: "challenged",
  dismissed: "dismissed",
};

/**
 * `{code, title, message, items, evaluationId}` for a failed request. `message` is
 * the backend's own explanation; `items` lists structured problems from `details`.
 */
export function evaluationError(error) {
  const code = typeof error?.code === "string" ? error.code : null;
  const message = error instanceof Error ? error.message : "Something went wrong.";
  const details = error?.details && typeof error.details === "object" ? error.details : {};
  const items = [];
  if (Array.isArray(details.errors)) items.push(...details.errors.map(String));
  if (Array.isArray(details.files)) {
    for (const f of details.files) {
      items.push([f.original_filename ?? "file", f.message ?? f.reason].filter(Boolean).join(": "));
    }
  }
  if (code === "invalid_review_transition" && details.current_state) {
    const allowed = (details.allowed_actions ?? []).map((a) => ACTION_LABELS[a] ?? a);
    items.push(
      "Current status: " +
        (STATE_WORDS[details.current_state] ?? details.current_state) +
        ". Allowed now: " +
        (allowed.length ? allowed.join(", ") : "none") +
        ".",
    );
  }
  const title = (code && ERROR_TITLES[code]) || "The request failed.";
  return {
    code,
    title,
    message: message === title ? null : message,
    items: items.slice(0, 10),
    evaluationId: typeof details.evaluation_id === "string" ? details.evaluation_id : null,
  };
}

/** Group evaluation history entries by submission, newest attempt first. */
export function historyByAttempt(submissions, histories) {
  return [...submissions]
    .sort((a, b) => b.attempt_number - a.attempt_number)
    .map((s) => ({ submission: s, evaluations: histories[s.id] ?? null }));
}

/** Completed evaluations across attempts, newest first, labelled with their attempt. */
export function comparable(submissions, histories) {
  const attempt = new Map(submissions.map((s) => [s.id, s.attempt_number]));
  return submissions
    .flatMap((s) => (histories[s.id] ?? []).filter((e) => e.state === "completed"))
    .map((e) => ({ ...e, attempt_number: attempt.get(e.submission_id) ?? null }))
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
}

/** Rows comparing two full evaluations item by item (keys in first-seen order). */
export function compareItems(left, right) {
  const flat = (evaluation) => {
    const map = new Map();
    for (const q of evaluation?.questions ?? []) {
      if (q.graded || !(q.parts ?? []).length) map.set(q.key, q);
      for (const p of q.parts ?? []) map.set(p.key, p);
    }
    return map;
  };
  const a = flat(left);
  const b = flat(right);
  const keys = [...new Set([...a.keys(), ...b.keys()])];
  return keys.map((key) => {
    const x = a.get(key);
    const y = b.get(key);
    const delta =
      isNum(x?.marks) && isNum(y?.marks) ? Math.round((x.marks - y.marks) * 100) / 100 : null;
    return {
      key,
      left: x ? { marks: itemMarks(x), verdict: verdictLabel(x.verdict) } : null,
      right: y ? { marks: itemMarks(y), verdict: verdictLabel(y.verdict) } : null,
      delta,
    };
  });
}

export function challengeDraftKey(evaluationId) {
  return "uni-tutor:challenge-draft:" + evaluationId;
}

/** Read a saved challenge draft; never throws (storage can be unavailable). */
export function readChallengeDraft(storage, evaluationId) {
  try {
    const raw = storage()?.getItem(challengeDraftKey(evaluationId));
    const value = raw ? JSON.parse(raw) : null;
    return {
      comment: typeof value?.comment === "string" ? value.comment : "",
      items: value?.items && typeof value.items === "object" ? value.items : {},
    };
  } catch {
    return { comment: "", items: {} };
  }
}

export function saveChallengeDraft(storage, evaluationId, draft) {
  try {
    const empty = !draft.comment && !Object.values(draft.items).some(Boolean);
    if (empty) storage()?.removeItem(challengeDraftKey(evaluationId));
    else storage()?.setItem(challengeDraftKey(evaluationId), JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}

/**
 * Files of a submitted attempt whose text is still being extracted. The backend
 * refuses to evaluate the attempt (409 extraction_pending) until there are none.
 */
export function pendingExtraction(submission) {
  return (submission?.files ?? [])
    .filter((file) => file.extraction_status === "pending")
    .map((file) => file.original_filename);
}

/**
 * Whether an evaluation failure still applies to the attempt: an
 * "extraction_pending" refusal is out of date once extraction has finished.
 */
export function failureStillApplies(error, submission) {
  if (error?.code !== "extraction_pending") return true;
  return pendingExtraction(submission).length > 0;
}
