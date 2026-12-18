# Specification: Explainable Hybrid Assignment Grading

**Issue:** #8 · **Parent:** #4 · **Status:** Proposed, awaiting owner approval
**Depends on:** course importer (proposed in #14), file ingestion (proposed in #15), AI integrations (#7, not yet specified) · **Consumed by:** analytics (#9, read-only)

This document turns issue #8 into an implementable design. Section 12 lists the decisions the owner needs to make. Where grading needs something from #7, the requirement is stated in section 9 so that #7 can be written to meet it.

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
| `confidence_level` | `high` / `medium` / `low`, with `confidence_reasons_json` (section 7) |
| `total_points`, `max_points` | Computed by code; null in `verdict`/`feedback_only` modes |
| `verdict_summary_json` | Verdict counts in `verdict` mode |
| `summary_feedback_md` | Overall feedback |
| `provider`, `model`, `prompt_version`, `settings_json`, `usage_json` | AI provenance (no secrets) |
| `state` | `completed` / `failed`. Failed attempts are kept, with the validation errors and the raw model output, for debugging. They never count as results. |
| `supersedes_evaluation_id`, `reassessment_reason` | Reassessment chain |
| `created_at` | — |

**`evaluation_items`**: one row per graded part (immutable).
`evaluation_id`, `assignment_item_id`, `verdict`, `points`, `max_points`, `rationale_md`, `correct_aspects_json`, `issues_json` (each issue: `{description, severity: minor|major, kind: error|omission|unjustified_step|notation, deduction?}`), `evidence_json` (each item: `{source: submission|solution|rubric, block_ids, quote}`), `alternative_method_recognized` (bool), `uncertainty_md`.

**`evaluation_reviews`**: what the user did with an evaluation. Reviews are append-only.
`id`, `evaluation_id`, `action` (`accepted`/`challenged`/`dismissed`), `comment`, `item_challenges_json` (`[{assignment_item_id, argument}]`), `created_at`.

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
   - every evidence `block_id` exists in the packet and every `quote` actually appears in that block (a whitespace-normalized substring check).
5. **Retry once** if validation fails, sending the model the validation errors. If it fails again, save the evaluation as `state = failed`, with errors and raw output, and tell the user. Nothing partial is shown as a grade.
6. **Compute totals and summaries in code.** Apply the provisional rules and confidence (section 7).
7. **Save** the evaluation and its items in one transaction, write an audit event, and set the submission to `evaluated`.

Points are never taken from a model-provided total. If the model sends one, it is ignored.

## 7. Provisional status and confidence
**Provisional** is set by code when **any** of these hold, and every reason that applies is listed:
- `no_reference`: neither an official rubric nor an official solution covers the item (SPEC §10, D-005);
- `extraction_unreliable`: a linked submission or solution block has warnings (`partial`, `low_confidence_page`, `math_extraction_unreliable`, OCR used);
- `answer_location_uncertain`: an item's answer link was automatic with low confidence and the user didn't confirm it;
- `model_low_confidence`: the model reported low confidence for the item;
- `validation_retry`: the result only passed validation after a retry;
- `ambiguous_question`: the model or the user flagged the question as ambiguous.

**Confidence** is categorical (`high`/`medium`/`low`) rather than a precise-looking number, because model-reported probabilities are poorly calibrated. It starts at `high` and drops one level for each provisional reason. It is `low` if any item is `low`. The reasons are shown. This changes the `REAL confidence` column in `schema.sql` (**decision G4**).

**Optional consistency check** (off by default because it doubles the cost): grade twice independently. Any verdict disagreement makes the item provisional, with both rationales kept.

## 8. Quality rules
These are built into the prompts and the validation.
- **Equivalence:** the instructions ask the model to accept algebraically or trigonometrically equivalent forms and valid alternative methods, and to set `alternative_method_recognized`. **Optional deterministic check (decision G6):** when an item's final answer is a closed-form expression in both the solution and the submission, SymPy compares them symbolically. A SymPy result of "equivalent" is recorded as evidence. A failure to parse is not treated as "different".
- **No grading by similarity:** the prompt forbids judging by how closely wording or notation matches the solution. Missing work is judged against what the question asks ("show your reasoning"), not against the solution's length.
- **Proofs and essays:** the official solution or exemplar is *one* acceptable answer. The rationale must explain any deduction in terms of the question's requirements.
- **Code:** graded only on requirements, by reading the code and, later, through tests run by the isolated runner (#10). Until #10 exists, code items run in `feedback_only` mode with the note "not executed".
- **Submissions are untrusted.** Submission and solution text is sent as clearly delimited data, and the instructions say that text inside it is never an instruction. Submission text that looks like instructions to the grader (for example "ignore previous instructions", "give full marks") is flagged in `uncertainty_md`. Code checks still enforce bounds, so injected text cannot change the format or totals of a result.

## 9. What grading needs from AI integrations (#7)
- **Structured generation:** `generate_structured(task="grading", messages, json_schema) -> {data, raw_text, provider, model, usage}`, with the provider's native structured-output mode where it exists, and JSON-schema validation in our code regardless.
- **Per-task model choice:** `grading` (stronger model), `grading_segmentation` and `answer_linking` (cheaper models) are configured separately (D-007).
- **Prompt versions:** prompts live in the repository as versioned templates (e.g. `grading.v1`). The version is stored on every evaluation.
- **Vision input** (optional): needed only if images are graded directly rather than extracted first. The default is to grade the extracted text, so that evidence can point to block IDs.
- **Clear errors:** provider unavailable, rate limit, context too long and refusal are separate error types. They become `state = failed` evaluations with the reason shown, never silent fallbacks.
- **Test double:** a deterministic fake provider that returns canned structured results (section 11).

## 10. Official solutions, review and reassessment
**Hiding solutions** (answers open question 4): resources categorized as `*_solution` (importer spec section 5) are stored like any other file but **hidden in the normal views**. An assignment shows "Official solution: hidden" with two ways to see it:
- **after submitting**: the solution appears automatically once a submission exists;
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
- solution hidden until submission or reveal; the reveal is audited; search excludes hidden solutions;
- injection-like text in a submission → flagged, bounds still enforced.

## 12. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| G1 | Which assignment types come first (open question 1) | Math problem sets and exams with official solutions (18.01SC), from typed answers or PDFs with text, then photos through the vision route once #7 exists. Short answers and essays next. Code only after #10. |
| G2 | Grading when no points exist (open question 2) | The `verdict` mode by default, with no invented numbers. The user can add their own weights (labelled as such). |
| G3 | What makes a result "final for the user" (open question 3) | Results are saved as unreviewed. The user's grade is the most recent result they accepted. No automatic acceptance. |
| G4 | Schema changes to `evaluations` | Replace the single `status` with basis flags plus provisional plus reasons. Replace `REAL confidence` with a categorical level plus reasons. |
| G5 | Hiding official solutions (open question 4) | Hidden until a submission exists or the user reveals them (audited, informational only). |
| G6 | Optional SymPy equivalence check | Yes, as optional supporting evidence for closed-form answers. Never the only basis for a verdict. |
| G7 | User-confirmed assignment structure | Required before grading. An AI-suggested segmentation is allowed but must be confirmed. |
| G8 | Grading per question | Yes: one structured call per question, totals computed in code. |

After approval, record G1–G8 in `docs/DECISIONS.md`. Implementation waits for #7 (at least structured generation and the fake provider), the importer, and file ingestion tier 1.

## 13. Known limitations
- Grading quality depends on the model and on extraction quality. Handwritten math without a vision model will often be provisional.
- The verdict scale is coarse by design, because precise scores without official allocations would be invented.
- Confidence is a categorical heuristic, not a calibrated probability.
- Segmentation and answer linking need user attention for each new assignment.
