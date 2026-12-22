# Specification: Explainable Hybrid Assignment Grading

**Issue:** #8 · **Parent:** #4 · **Status:** Approved at specification level (D-015 in `docs/DECISIONS.md`). Implemented so far: per-question AI evaluation of submitted attempts against a structure confirmed per request, `rubric_based`/`provisional` modes, deterministic validation with one retry, code-computed totals, provisional reasons and split confidence, immutable `evaluations`/`evaluation_items` records with reassessment links and `RESTRICT` retention, and append-only `evaluation_reviews` (accept, challenge, dismiss) with the latest-accepted rule; see `docs/AI.md#assignment-evaluation` for what is not implemented yet
**Depends on:** course importer (#5), file ingestion (#6), AI integrations (#7, proposed in `ai-integrations.md`) · **Consumed by:** analytics (#9, read-only)

This document turns issue #8 into an implementable design. Section 12 lists the decisions, which the owner answered on PR #26. Where grading needs something from #7, the requirement is stated in section 9 so that #7 can be written to meet it.

> **Revision 2** addresses the owner review of #16:
> - only a genuinely submitted attempt unlocks solutions, never a draft (§4, §10);
> - academic records are never removed by cascading deletes (§5.1);
> - SymPy runs only with safe parsing, a separate process and strict limits (§8.1);
> - source uncertainty is kept separate from model uncertainty (§7);
> - every deduction has an evidence trail (§5.2);
> - AI evaluation, user-accepted evaluation and official grade are distinct (§5).
>
> The owner answered the decisions in §12 on PR #26 (recorded as D-015), including a clarification to G6 that §8.1 now reflects. Approval is at specification level only: it does not authorize implementing optional or deferred parts early.

## 1. What the first course looks like
A check of real 18.01SC material, Problem Set 1, its solutions and Exam 1, shapes the defaults:
- **No point values.** Neither the problem set nor the exam states points. In this course, grading *without* a point allocation is the normal case, not an edge case.
- **No official rubrics.** OCW publishes problems and **official solutions**, not marking schemes. Most 18.01SC evaluations will therefore be *solution-referenced*, and none will be *rubric-based*.
- **Structure has to be worked out.** Problems are keyed like `1A-3` or `2.` with parts `a)`, `(b)`. A problem set mixes exercises from the course exercise book with its own problems. The question structure cannot be read reliably from the file automatically.
- **Native text extraction mangles math.** For example, `f′(x)` comes out as `f �(x)`, and exponents end up on separate lines. Grading must know when its inputs are unreliable (file-ingestion spec, `math_extraction_unreliable`).
- **Submissions will often be handwritten.** Photos or scans of calculus work only become reliable text through a vision model or typed answers (file-ingestion spec, section 6).

## 2. Principles
1. AI evaluation is **feedback for the student, never an official grade**. The UI and exports always say "AI-assisted evaluation (not an official MIT grade)".
2. **Code computes scores, not the model.** The model proposes per-part verdicts and points; deterministic code validates bounds and computes all totals.
3. **History is never rewritten.** Every evaluation is an immutable record. Reassessments are new records that point to the one they replace.
4. **Uncertainty is shown, not hidden.** Missing references, unreliable extraction or low model confidence make a result *provisional*, with the reasons listed.
5. **References are never invented.** No made-up rubric criteria. The official solution is used as a reference, labelled as such.

## 3. Assignment structure
**`assignment_versions`**: an immutable snapshot of an assignment's structure and references. Editing the structure creates a new version, and every evaluation records which version it used.
`id`, `assignment_id`, `version`, `created_at`, `created_by` (`user`/`ai_suggested_user_confirmed`), `notes`.

**`assignment_items`**: the question and part tree for a version.
`id`, `assignment_version_id`, `parent_id`, `key` (e.g. `1A-3`, `2`, `2b`), `sequence`, `prompt_text`, `prompt_location_json` (extraction ID and block IDs), `max_points` (nullable), `points_source` (`official`/`user`/`none`), `grading_mode` (`points`/`verdict`/`feedback_only`), `answer_kind` (`math`/`short_text`/`proof`/`essay`/`code`/`other`).

**`assignment_references`**: what the evaluation is allowed to use.
`id`, `assignment_version_id`, `kind` (`instructions`/`official_solution`/`official_rubric`/`user_rubric`), `resource_id`, `extraction_id`, `item_scope` (null for the whole assignment, or an item ID), `notes`.

**Building the structure:** the user starts from the problem file's extraction. Either (a) they enter the structure manually, or (b) they ask for an **AI-suggested segmentation** (a cheaper model, #7), which proposes items and their locations in the problem and solution files. Nothing is used for grading until the user **confirms** the structure, and the confirmed version is what grading uses. This is required because both automatic extraction and source metadata are known to be unreliable (section 1; importer spec section 1).

**When there are no points** (answers open question 2): every item gets one of three grading modes:
| Mode | When | What the user sees |
|---|---|---|
| `points` | `max_points` is set, either from the source (`official`) or chosen by the user (`user`) | Points per part and a total. User-chosen points are labelled "your weighting, not official". |
| `verdict` (**default when there are no points**) | No point allocation | A verdict per part on a fixed scale, `correct` · `minor_error` · `major_error` · `incorrect` · `not_attempted`, with **no invented numeric score**. The summary counts verdicts ("5 correct, 2 minor errors, 1 incorrect"). |
| `feedback_only` | Essays, open-ended or ungraded work | Written feedback only, with no verdict scale (functional requirement 12). |

The user can switch an assignment to `points` at any time by giving weights. That creates a new assignment version.

## 4. Submissions
These extend `submissions` in `database/schema.sql`.

**`submissions`**: `id`, `assignment_id`, `attempt_number`, `status` (`draft`/`submitted`/`evaluated`/`reviewed`), `submitted_at`, `notes`, `solution_revealed_before_submission` (bool).

A **draft** can be edited freely and has no effect on anything else. **Submitting** is an explicit action that sets `status = submitted` and `submitted_at`, and freezes the submission's files and links. Only a submission whose status is `submitted` or later counts as "submitted" anywhere in this spec, in particular for unlocking official solutions (§10) and for grading.

**`submission_files`**: `submission_id`, `file_id` (file-ingestion blob store), `sequence` (page order for multi-photo submissions), `original_filename`. Originals never change. A submission records the extraction ID used for each file when it is evaluated.

**`submission_item_links`**: which part of the submission answers which question.
`submission_id`, `assignment_item_id`, `location_json` (file, page, block range), `method` (`auto`/`user`), `confidence`.
Auto-linking (AI or a key-matching heuristic) is shown to the user, who can fix it before grading. An item with no linked answer is graded `not_attempted` **only if the user confirms that**; otherwise it is flagged "answer not found" and the result becomes provisional.

**Typed answers:** a submission can also be text entered in the app (Markdown with LaTeX). It is stored as a text file through the same intake, so it gets the same provenance. This is the recommended path for reliable calculus grading without a vision model.

## 5. Evaluation records
**`evaluations`** is immutable once written. It replaces the single `status` text column in `schema.sql`, which could not represent labels that occur together:

| Column | Meaning |
|---|---|
| `id`, `submission_id`, `assignment_version_id` | What was graded, against which structure |
| `packet_hash` | SHA-256 of the exact grading packet (section 6), so results can be reproduced and audited |
| `input_extractions_json` | Extraction IDs used for the submission, solution and rubric |
| `basis_rubric`, `basis_solution`, `basis_independent` | Booleans: what the evaluation actually relied on. They map to SPEC §10's `rubric_based`, `solution_referenced` and `ai_evaluated`. |
| `provisional`, `provisional_reasons_json` | Computed by code (section 7), never chosen by the model |
| `source_confidence_level`, `model_confidence_level` | Each `high` / `medium` / `low`, with reasons (§7) |
| `confidence_level` | The lower of the two, for summaries |
| `total_points`, `max_points` | Computed by code; null in `verdict`/`feedback_only` modes |
| `verdict_summary_json` | Verdict counts in `verdict` mode |
| `summary_feedback_md` | Overall feedback |
| `provider`, `model`, `prompt_version`, `settings_json`, `usage_json` | AI provenance (no secrets) |
| `state` | `completed` / `failed`. Failed attempts are kept, with the validation errors and the raw model output, for debugging. They never count as results. |
| `supersedes_evaluation_id`, `reassessment_reason` | Reassessment chain |
| `created_at` | — |

**`evaluation_items`**: one row per graded part (immutable).
`evaluation_id`, `assignment_item_id`, `verdict`, `points`, `max_points`, `rationale_md`, `correct_aspects_json`, `issues_json` (each issue: `{description, severity: minor|major, kind: error|omission|unjustified_step|notation, deduction?, evidence_refs, reasoning}`, see §5.2), `evidence_json` (each item: `{source: submission|solution|rubric, block_ids, quote}`), `alternative_method_recognized` (bool), `uncertainty_md`, `source_confidence_level`, `model_confidence_level` (§7).

**`evaluation_reviews`**: what the user did with an evaluation. Reviews are append-only.
`id`, `evaluation_id`, `action` (`accepted`/`challenged`/`dismissed`), `comment`, `item_challenges_json` (`[{assignment_item_id, argument}]`), `created_at`.

### 5.1 Records are never silently erased
Evaluations, evaluation items and reviews are academic records. They follow the deletion and retention policy of the file-ingestion spec (#6, revision 2, §4.2):
- Foreign keys from `evaluations`, `evaluation_items` and `evaluation_reviews` use **`RESTRICT`**, not `CASCADE`. This replaces the `ON DELETE CASCADE` from submissions to evaluations in `database/schema.sql`. A direct delete of a submission row that has evaluations fails instead of erasing them.
- Deletion only happens through the explicit trash → permanent deletion flow. Permanent deletion replaces an evaluation's content (rationales, evidence quotes, feedback) with a **tombstone** that keeps the assignment, date, basis labels and score or verdict summary, plus "content deleted by user on <date>". The audit log records the deletion without content.
- Evaluations are otherwise never updated after they are written. The only allowed change is the tombstone replacement during permanent deletion.

### 5.2 Evidence trail for every deduction
Each issue in `evaluation_items.issues_json` must reference the evidence behind it: `{description, severity, kind, deduction?, evidence_refs: [index into evidence_json], reasoning}`. Validation (§6) rejects a result where:
- an issue that causes a deduction or a non-`correct` verdict has no `evidence_refs`;
- the submission evidence for that issue is missing (each deduction must point to the step in the student's answer it is about, or explicitly state "step missing" for omissions);
- a reference points to an evidence entry that doesn't exist.

In the UI, every issue has a "Why?" view showing, side by side:
- the exact answer step: the submission quote, linked to its location in the original file;
- the solution or rubric step it was compared with, when there is one;
- the model's reasoning for the deduction and the points or verdict effect.

### 5.3 Three kinds of result, never confused
| Kind | What it is | Where it appears |
|---|---|---|
| **AI evaluation** | Any completed evaluation, reviewed or not | Evaluation history, labelled "AI-assisted evaluation" |
| **User-accepted evaluation** | The AI evaluation the user explicitly accepted | Grades page, progress and exports, labelled "Accepted by you (AI-assisted, not an official grade)" |
| **Official grade** | A grade issued by MIT | **Never exists in this app.** OCW provides no grading, and the app never creates, imports or implies one |

**"Final for the user"** (answers open question 3): an evaluation is saved as soon as it completes, marked **unreviewed**. The grade the app treats as the user's result for an assignment is its **most recent accepted** evaluation. If none has been accepted, the Grades page shows the latest one with an "Unreviewed" badge, and CSV exports include a `review_state` column. Only the user can accept a result; nothing is accepted automatically.

## 6. Grading pipeline
1. **Preconditions:** a confirmed assignment version exists, the submission has extractions for every file, and every item is linked or explicitly marked `not_attempted`. Missing references are allowed but recorded.
2. **Build the grading packet**, a canonical JSON document of:
   - the item tree and each item's prompt text;
   - the submission text for each item, with block IDs;
   - the official solution and rubric excerpts for each item, with block IDs;
   - extraction warnings for those blocks;
   - for a reassessment, the previous evaluation and the user's challenge.
   Hash it.
3. **Evaluate per question**, so long assignments stay within context limits and one bad answer cannot affect the others. Each call asks the model for a **structured result matching a JSON schema** (section 9) for that item and its parts.
4. **Validate deterministically:**
   - the result matches the schema;
   - every expected part is present and no unknown parts appear;
   - the verdict is in the allowed set for the item's mode;
   - `0 ≤ points ≤ max_points`, and points are null when the item has no `max_points`;
   - a `correct` verdict has no major issues, and an `incorrect` verdict has at least one issue;
   - every evidence `block_id` exists in the packet and every `quote` actually appears in that block (a whitespace-normalized substring check);
   - every deduction or non-`correct` verdict is backed by `evidence_refs` that resolve, as required by §5.2.
5. **Retry once** if validation fails, sending the model the validation errors. If it fails again, save the evaluation as `state = failed`, with errors and raw output, and tell the user. Nothing partial is shown as a grade.
6. **Compute totals and summaries in code.** Apply the provisional rules and confidence (section 7).
7. **Save** the evaluation and its items in one transaction, write an audit event, and set the submission to `evaluated`.

Points are never taken from a model-provided total. If the model sends one, it is ignored.

## 7. Provisional status and confidence
Uncertainty has two different origins, and the user needs to know which one applies: **is the material unreliable, or is the model unsure?** They are tracked separately.

**Provisional** is set by code when **any** of these hold. Every reason that applies is listed, tagged with its origin:

| Reason | Origin | When |
|---|---|---|
| `no_reference` | source | Neither an official rubric nor an official solution covers the item (SPEC §10, D-005) |
| `extraction_unreliable` | source | A linked submission or solution block has warnings (`partial`, `low_confidence_page`, `math_extraction_unreliable`, OCR used) |
| `answer_location_uncertain` | source | An item's answer link was automatic with low confidence and the user didn't confirm it |
| `ambiguous_question` | source | The user, or the model, flagged the question itself as ambiguous |
| `model_low_confidence` | model | The model reported low confidence for the item |
| `validation_retry` | model | The result only passed validation after a retry |
| `consistency_disagreement` | model | The optional double grading disagreed (below) |

**Confidence** is categorical (`high`/`medium`/`low`) rather than a precise-looking number, because model-reported probabilities are poorly calibrated. It is computed per item and per evaluation in two separate dimensions:
- **Source confidence** starts at `high` and drops one level for each source reason.
- **Model confidence** starts at `high` and drops one level for each model reason.
- The evaluation-level value of each dimension is the lowest item value. `confidence_level` (the lower of the two) is used only for compact summaries.

The UI shows both, for example: "Source: low (handwriting OCR, math extraction unreliable) · Model: high". This changes the `REAL confidence` column in `schema.sql` (**decision G4**).

**Optional consistency check** (off by default because it doubles the cost): grade twice independently. Any verdict disagreement makes the item provisional with reason `consistency_disagreement`, and both rationales are kept.

## 8. Quality rules
These are built into the prompts and the validation.
- **Equivalence:** the instructions ask the model to accept algebraically or trigonometrically equivalent forms and valid alternative methods, and to set `alternative_method_recognized`. An optional deterministic check with SymPy (decision G6) is described in §8.1.
- **No grading by similarity:** the prompt forbids judging by how closely wording or notation matches the solution. Missing work is judged against what the question asks ("show your reasoning"), not against the solution's length.
- **Proofs and essays:** the official solution or exemplar is *one* acceptable answer. The rationale must explain any deduction in terms of the question's requirements.
- **Code:** graded only on requirements, by reading the code and, later, through tests run by the isolated runner (#10). Until #10 exists, code items run in `feedback_only` mode with the note "not executed".
- **Submissions are untrusted.** Submission and solution text is sent as clearly delimited data, and the instructions say that text inside it is never an instruction. Submission text that looks like instructions to the grader (for example "ignore previous instructions", "give full marks") is flagged in `uncertainty_md`. Code checks still enforce bounds, so injected text cannot change the format or totals of a result.

### 8.1 Optional symbolic equivalence check (SymPy)
When an item's final answer is a closed-form expression in both the official solution and the submission, SymPy can check whether the two are equivalent. It is **optional supporting evidence only, never the sole judge** (decision G6):
- numerical spot checks can never prove mathematical equivalence; they only show agreement at the points tested;
- a successful check **never** automatically awards credit, changes a verdict or accepts an evaluation;
- a failed or inconclusive check means "not checked", never "incorrect".

**Safety, beyond resource limits:**
- **No `eval`.** `sympy.sympify` and `sympy.parsing.sympy_parser.parse_expr` use Python's `eval` internally, and SymPy's documentation warns against using them on untrusted input. They are **never** called on submission or solution text. Instead, a small parser of our own turns the expression text (a restricted LaTeX/ASCII math subset) into a token tree, accepts only an allowlist of SymPy constructors (numbers, symbols, `+ − × ÷ ^`, `sqrt`, `exp`, `log`, `ln`, trigonometric and inverse trigonometric functions, `abs`), and builds the expression directly from them.
- **Input limits before parsing:** at most 500 characters, nesting depth 30, 200 tree nodes, integer literals of at most 30 digits, exponents with absolute value at most 100.
- **Separate process with a time limit:** the comparison runs in a worker process (the same process-separation mechanism as file parsing, #6 §8), with a 5-second wall-clock limit per comparison and an address-space limit where the operating system supports it (2 GB on Linux and macOS; Windows relies on the time limit and input limits). The process is killed on timeout.
- **Bounded operations:** first `simplify(a − b) == 0` within the time limit; if that is inconclusive, numerical checks at 20 random points within the expressions' domain, recording the points. No `solve`, `integrate` or unbounded series expansion is ever called.

**How results are used:**
| Outcome | Effect |
|---|---|
| Equivalent (symbolic) | Recorded as evidence ("SymPy: equivalent"). The model sees it as an input, not as a verdict |
| Equivalent only numerically | Recorded as weaker evidence and labelled "agrees at N test points; equivalence not proven", with the points |
| Not equivalent | Recorded as evidence. It does **not** by itself make the verdict `incorrect`; the model must still explain the error |
| Parse failure, timeout, unsupported construct | Recorded as "not checked" with the reason. **Never** treated as evidence that the answer is wrong |

## 9. What grading needs from AI integrations (#7)
- **Structured generation:** `generate_structured(task="grading", messages, json_schema) -> {data, raw_text, provider, model, usage}`, with the provider's native structured-output mode where it exists, and JSON-schema validation in our code regardless.
- **Per-task model choice:** `grading` (stronger model), `grading_segmentation` and `answer_linking` (cheaper models) are configured separately (D-007).
- **Prompt versions:** prompts live in the repository as versioned templates (e.g. `grading.v1`). The version is stored on every evaluation.
- **Vision input** (optional): needed only if images are graded directly rather than extracted first. The default is to grade the extracted text, so that evidence can point to block IDs.
- **Clear errors:** provider unavailable, rate limit, context too long and refusal are separate error types. They become `state = failed` evaluations with the reason shown, never silent fallbacks.
- **Test double:** a deterministic fake provider that returns canned structured results (section 11).

## 10. Official solutions, review and reassessment
**Hiding solutions** (answers open question 4): resources categorized as `*_solution` (importer spec section 5) are stored like any other file but **hidden in the normal views**. An assignment shows "Official solution: hidden" with two ways to see it:
- **after submitting**: the solution appears automatically once a submission for the assignment has `status = submitted` or later (§4). **Creating or editing a draft never unlocks it**;
- **reveal now**: a confirmation step ("Revealing the solution before submitting is recorded") sets an audit event, and later submissions get `solution_revealed_before_submission = true`. This is shown as information on the evaluation, not as a penalty.

The full-text search excludes hidden solutions until they are revealed.

**Review and challenge:** on an evaluation the user can:
- **accept** it;
- **challenge** it overall or per part, with an argument (for example "my answer is equivalent; see line 3");
- **dismiss** it (keeps it in history but stops it from counting as the latest).

A challenge, or a manual "re-grade" after the structure or references change, creates a **reassessment**: a new evaluation with `supersedes_evaluation_id` set. Its packet includes the previous evaluation and the challenge. The model is told to re-examine the work, not to defer to the user: a reassessment can keep, raise or lower a result. Both remain visible side by side with a per-part comparison.

## 11. API, UI and testing
**API (summary)**
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/assignments/{id}/versions` | Create or confirm a structure (from manual input or a suggestion) |
| `POST` | `/api/assignments/{id}/segmentation-suggestions` | Ask for an AI-suggested structure (not saved until confirmed) |
| `POST` | `/api/assignments/{id}/submissions` | Create a submission (files or typed text) |
| `PUT` | `/api/submissions/{id}/item-links` | Confirm or edit answer locations |
| `POST` | `/api/submissions/{id}/evaluations` | Start an evaluation (a background job) |
| `GET` | `/api/evaluations/{id}` | The result with items, evidence, provenance and its reassessment chain |
| `POST` | `/api/evaluations/{id}/reviews` | Accept, challenge or dismiss |
| `POST` | `/api/assignments/{id}/solution-reveal` | Reveal the official solution (audited) |

**UI:** the Assignments page shows each assignment's status (Available → In Progress → Submitted → Evaluated → Reviewed, per SPEC §8). The evaluation view shows:
- a header with the basis labels ("Solution-referenced", "Provisional: extraction unreliable") and the "not an official MIT grade" notice;
- per-part cards with verdict or points, rationale, what was correct, issues, and evidence quotes that link to the location in the submission or solution;
- uncertainty notes, and the actions accept / challenge / re-grade;
- the history timeline.

**Tests** (all with the fake provider, so they are deterministic):
- full credit, partial credit and zero credit in `points` mode; each verdict in `verdict` mode; `feedback_only`;
- an alternative valid method; an equivalent final answer (with SymPy, when enabled);
- missing rubric and solution → `basis_independent` and `provisional` with reason `no_reference`;
- unreliable math extraction → provisional;
- answer not found → flagged, not graded as zero;
- malformed model output → a retry, then a `failed` evaluation; points over `max_points` → rejected; a quote not in its block → rejected; an unknown part key → rejected; a model-sent total → ignored;
- reassessment creates a new record and leaves the old one unchanged; accept, challenge and dismiss behave as described; the latest-accepted rule;
- solution hidden until submission or reveal; **a draft does not unlock it**; the reveal is audited; search excludes hidden solutions;
- evidence trail: a deduction without evidence references is rejected; omissions use "step missing"; the "Why?" data contains the answer step, the solution step and the reasoning;
- uncertainty origin: OCR warnings lower source confidence only; a validation retry lowers model confidence only;
- retention: deleting a submission row directly fails (`RESTRICT`); permanent deletion produces tombstones and keeps the summary fields;
- SymPy: `sympify`/`parse_expr` never called on user text (static check in tests); oversize or deeply nested input refused before parsing; a pathological expression is killed at the time limit; parse failure and timeout recorded as "not checked", never as wrong; disallowed constructs (attribute access, function names outside the allowlist) refused;
- injection-like text in a submission → flagged, bounds still enforced.

## 12. Decisions
Answered by the owner on PR #26 and recorded as D-015 in `docs/DECISIONS.md`. The recommendations include the reviewer's suggested resolutions from the #16 review.

| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| G1 | Which assignment types come first (open question 1) | Math problem sets and exams for 18.01SC with official solutions, from **typed answers and text-based PDFs first**. Handwritten or photo submissions once the ingestion and vision path proves reliable. Short answers and essays later. Code only after isolated execution (#10). | **Accepted.** |
| G2 | Grading when no points exist (open question 2) | Three modes: `points` when a defensible maximum is known (official or user-set, labelled), `verdict` when there is no point scale, `feedback_only` for open-ended or ungraded work. No invented numeric grades. | **Accepted.** |
| G3 | What makes a result "final for the user" (open question 3) | Results are saved as unreviewed. The user must explicitly accept one. AI evaluation, user-accepted evaluation and official grade are kept distinct (§5.3). Reassessment is always possible and creates a new record. | **Accepted.** |
| G4 | Schema changes to `evaluations` | Basis flags, provisional status and reasons (tagged by origin), and categorical confidence **separately for source and model** (§7), replacing the single `status` and `REAL confidence`. | **Accepted.** |
| G5 | Hiding official solutions (open question 4) | Hidden by default. Unlocked only by a genuinely submitted attempt, never a draft, or by an explicit early reveal recorded in the audit log (informational, not a penalty). | **Accepted.** |
| G6 | Optional SymPy equivalence check | Yes, as supporting evidence only, with the safeguards in §8.1 (no `eval`, input limits, separate process, time limit). A failure never implies an answer is wrong. | **Accepted, clarified:** symbolic/numerical checks are optional supporting evidence only. Numerical spot checks cannot prove equivalence. A successful check never automatically awards credit or accepts an evaluation. Failed or inconclusive checks mean "not checked", not "incorrect" (§8.1). |
| G7 | User-confirmed structure | Required before grading: question and part boundaries, solution associations and point allocations. AI may suggest the structure. | **Accepted.** |
| G8 | Grading per question | Each question evaluated and validated independently; totals computed in code. | **Accepted.** |
| G9 | Evidence trail | Every deduction references the answer step, the solution or rubric step and the reasoning (§5.2), and the UI shows them together. | **Accepted.** |
| G10 | Retention of academic records | `RESTRICT` foreign keys and tombstones on permanent deletion, following the ingestion spec's policy (§5.1). | **Accepted.** |

Implementation waits for #7 (at least structured generation and the fake provider), the importer, and file ingestion tier 1.

## 13. Known limitations
- Grading quality depends on the model and on extraction quality. Handwritten math without a vision model will often be provisional.
- The verdict scale is coarse by design, because precise scores without official allocations would be invented.
- Confidence is a categorical heuristic, not a calibrated probability.
- Segmentation and answer linking need user attention for each new assignment.
