# Specification: Advanced Academic Analytics

**Issue:** #9 · **Parent:** #4 · **Status:** Approved at specification level (D-017 in `docs/DECISIONS.md`); not yet implemented
**Depends on:** course importer (#5), grading (#8), personal deadlines and completion tracking (Phase 1) · **Optional:** AI integrations (#7) for explanations only

This document turns issue #9 into an implementable design. The owner answered the decisions in section 10 on PR #26 (recorded as D-017). Approval is at specification level only: it does not authorize implementing optional or deferred parts early.

Analytics is **read-only**: it never changes grades, course records, completion state or schedules (functional requirement 8). It is built in ROADMAP Phase 4, after the workspace and grading exist, and must not delay them.

## 1. Who this is for
One self-directed student working through one or a few OCW courses at their own pace, with no instructor, no class average and often no official points (#8: 18.01SC has no point values). That rules out much of what school dashboards show (class rank, GPA predictions, "on track to pass"). What is left, and genuinely useful, are answers to four questions:

1. **Where am I?** How much of each course is done, and what is next.
2. **Am I keeping my own schedule?** Personal deadlines met, missed, moved.
3. **How am I doing on the work?** Results on evaluated work, over time, *in the scale each result actually has*.
4. **What should I review?** Topics and recurring error categories, when the evidence exists.

## 2. Principles
- **Deterministic first.** Every metric in the first release is a documented formula over stored records. AI is not used to compute any number (decision N2).
- **Three kinds of value, always labelled:** *measured* (computed from records), *user-entered* (typed by the user, e.g. a self-assessed score or an official grade from elsewhere) and *AI-derived* (from AI evaluations or AI explanations). The kind is a property of every metric and appears in the UI as a small badge.
- **Show the evidence.** Every number has a "based on" line (data window, number of records) and a drill-down to the exact assignments, evaluations or syllabus items behind it (requirements 2 and 6).
- **No false precision.** Percentages are whole numbers; trends are described as categories, not slopes with decimals; nothing is predicted.
- **Small samples are shown as small** (§5).
- **Correlation is not causation.** No metric text says "because".

## 3. Which records count
- **Evaluations:** by default, only **user-accepted** evaluations (#8 §5.3) count toward performance metrics. Unreviewed AI evaluations are shown separately ("3 evaluations awaiting your review are not included") and can be included with a toggle that marks the metric as AI-derived. Provisional evaluations count only if accepted, and keep a "provisional" marker in drill-downs.
- **The latest accepted evaluation per submission** is used; reassessments replace earlier ones for metrics, while history stays available in the drill-down.
- **Grading modes are kept apart** (#8 G2): `points` results become a percentage of the stated maximum (labelled official or user-set); `verdict` results are counted by verdict (`correct`, `partially_correct`, `incorrect`, …); `feedback_only` work counts for completion only. **Points and verdicts are never converted into each other.**
- **Deadlines:** official dates (where OCW gives them; 18.01SC gives sessions, not dates) and personal deadlines are stored separately (D-004) and reported separately.
- **Recalculation policy:** reports are computed from current records every time they are opened (live). A user can **save a snapshot** (stored as JSON with the formula version and the record IDs used), which never changes afterwards. This answers "preserve historical values or define recalculation" explicitly.

## 4. Metrics in the first release
Each metric has an ID, a formula, a kind and a minimum sample (§5). The formulas live in code with the same IDs and are listed in `docs/METRICS.md` (generated from the code so they cannot drift).

| ID | Question | Formula | Kind |
|---|---|---|---|
| `progress.items` | Where am I? | completed syllabus items / total syllabus items, per course and per syllabus unit | measured |
| `progress.assignments` | Where am I? | assignments with an accepted evaluation or marked done / total assignments | measured |
| `progress.next` | What's next? | the next 5 incomplete items by sequence, with personal deadlines | measured |
| `schedule.adherence` | Keeping my schedule? | of personal deadlines that have passed in the window: completed on time / completed late / not completed | measured |
| `schedule.changes` | Keeping my schedule? | number of times personal deadlines were moved, from the audit log | measured |
| `schedule.workload` | What's coming? | items and assignments with personal deadlines per week, next 4 weeks | measured |
| `perf.points` | How am I doing? | per evaluated assignment: awarded / maximum as a percentage, with the maximum's source | measured over AI-derived or user-entered values |
| `perf.verdicts` | How am I doing? | counts of item verdicts per assignment and over the window | measured over AI-derived values |
| `perf.trend` | Is it changing? | §6 | measured |
| `topics.review` | What to review? | §7 | measured over AI-derived values |
| `errors.recurring` | What to review? | §7 | measured over AI-derived values |

"Measured over AI-derived values" means the arithmetic is deterministic but the inputs came from AI evaluations that the user accepted. The badge says so.

**Mastery is never inferred from completion** (requirement 3): `progress.*` metrics are labelled "progress", never "mastery" or "understanding".

**Cross-course comparison** (requirement 4) is off by default. It is offered only between courses whose evaluations share a grading mode and whose point maxima are from the same kind of source, and even then it shows the two courses side by side rather than as one combined number.

## 5. Small samples and missing data
Answers open question 3.

| Situation | What the user sees |
|---|---|
| No records | An empty state that explains what will appear and how to get there ("Accept your first evaluation to see results here") |
| Fewer than the minimum | The raw values listed individually, with "Not enough data for a trend (3 of 5 needed)" |
| Enough | The metric, with "based on N records, <date range>" |
| Inconsistent scales in the window | Separate panels per scale, never mixed |
| Records with missing fields (e.g. no maximum) | Excluded with a count: "2 evaluations without a maximum are not included" |

Minimum samples (decision N3: initial, configurable heuristics, **not** scientifically validated cutoffs):
- **Trend:** at least **5** accepted evaluations of the same grading mode, spread over at least **3** different weeks (to avoid calling one busy afternoon a trend).
- **Topic insight:** at least **3** evaluated items mapped to the topic, from at least **2** different assignments.
- **Recurring error:** the same category in at least **3** items from at least **2** different assignments.
- **Schedule adherence:** at least **3** passed personal deadlines.

These numbers are not statistically rigorous. They exist to stop the dashboard from drawing conclusions from one or two data points, and the UI says that. Below a threshold the UI always says that there is not enough data; it never draws or implies a trend.

## 6. Trends without false precision
For `points` results: compare the median percentage of the earlier half of the window with the later half. Report **"higher"**, **"lower"** or **"about the same"** (difference under 10 percentage points), with both medians and the record count. For `verdict` results: the same comparison on the share of items judged `correct`. No regression lines, no forecasts, no "you will finish on …" predictions (requirement and metric principles).

## 7. Topics and recurring errors
- **Topic insights appear only when topic associations exist** (acceptance criterion). Associations come from the importer's syllabus structure (a problem set linked to a unit) or from the user tagging assignment items with topics. AI may *suggest* tags; they count only once the user confirms them.
- `topics.review` lists topics where the share of `correct`/full-credit items is lowest, each with its sample size and drill-down. Wording: "Topics with the most room for review", not "weak areas".
- `errors.recurring` groups issues from accepted evaluations by the fields the grading schema already defines (#8 §5: each issue has a `kind` of `error`, `omission`, `unjustified_step` or `notation`, and a severity). Free-text rationales are not mined. Decision N9 adds an optional `category` to grading issues, taken from a small, versioned list (for example `algebra_slip`, `wrong_rule`, `sign_error`). The grading model may only choose from that list or leave it empty; it never invents a category. Values outside the list fail validation. The user can edit the category. Issues without one are grouped by `kind`.

## 8. AI explanations (later, optional)
Answers open question 2. Not in the first release. When added (through #7), an AI explanation:
- is generated only on request ("Explain this chart"), never automatically;
- receives the computed metric values and their record IDs, not raw submissions unless the user chooses;
- is labelled AI-derived, shows the model, and must cite the metric IDs it talks about;
- may not introduce numbers that are not in the metric data (checked in code: any number in the text that isn't in the input is flagged).

## 9. UI, filters and export
Answers open question 4.

**Essential (first release):**
- Course progress bar per course and per unit, with the "next up" list.
- Upcoming-workload strip for the next 4 weeks.
- Schedule adherence counts (on time / late / missed).
- Results table per assignment: mode, result, maximum source, status badges. This is the most important view, and it's a table.
- One trend panel per grading mode, shown only when §5 allows.
- Topics-to-review and recurring-errors lists, shown only when §5 and §7 allow.

**Deferred as mostly decorative:** radar charts, heat maps, streak counters, "study time" estimates (we don't measure study time), and any composite "score".

**Filters:** course, date range (inclusive of both days, in the user's local time zone; stored timestamps are UTC), grading mode, and "include unreviewed AI evaluations". Filters only change the query, never records (requirement 9).

**Export:** CSV per table (the formats follow D-008, documented in `docs/METRICS.md`), and a report export as a JSON file containing the metric values, formula versions, filters and the IDs of contributing records. A printable HTML report can be added later.

**Charts:** a small, dependency-light chart library in the frontend, or plain SVG, with accessible colours and a data table behind every chart. The library choice is made at implementation time.

## 10. Decisions
| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| N1 | Useful metrics for a self-directed student (open question 1) | The table in §4: progress, next up, schedule adherence and workload, results per assignment, trends, topics to review, recurring errors. Nothing predictive. | **Accepted.** |
| N2 | Deterministic first (open question 2) | Yes. All first-release metrics are formulas over records. AI explanations later, on request, labelled and checked (§8). | **Accepted.** |
| N3 | Minimum sample sizes (open question 3) | Trend 5 evaluations over 3 weeks; topic 3 items from 2 assignments; recurring error 3 items from 2 assignments; adherence 3 deadlines. Configurable, labelled heuristics. | **Accepted** as initial configurable heuristics, not scientifically validated cutoffs. Insufficient data is always shown as such, never implied as a trend. |
| N4 | Essential vs decorative views (open question 4) | Essential and deferred lists in §9. Tables first; charts always have a table behind them. | **Accepted.** |
| N5 | Which evaluations count | Only user-accepted evaluations by default, latest per submission; unreviewed AI results via an explicit toggle that labels the metric AI-derived. | **Accepted.** |
| N6 | Recalculation vs history | Live recalculation, plus user-saved immutable snapshots with formula version and record IDs. | **Accepted.** |
| N7 | Cross-course comparison | Off by default; only side by side, only for matching grading modes and maximum sources. | **Accepted.** |
| N8 | Export format | CSV per table and a JSON report with formula versions and record IDs. | **Accepted.** |
| N9 | Finer error categories in grading | Add an optional `category` from a fixed, versioned list to each grading issue (#8 §5), chosen by the model and editable by the user. Until then, group by `kind` only. | **Accepted:** a small versioned category list; categories optional; the grading model may only choose from the list, never invent categories. |

Implementation order (last in the overall order, per D-021): metric functions with tests → `docs/METRICS.md` generation → read-only analytics API → progress and schedule views → results table → trends, topics and errors → export → snapshots.

## 11. Testing
- **Formulas:** each metric function is unit-tested against small hand-built datasets with known answers.
- **Empty and partial data:** a freshly imported course with no completion or evaluations; evaluations without maxima; a course with only `verdict` results.
- **Date boundaries:** an evaluation exactly on the first and last day of the range, across a daylight-saving change, and near midnight UTC versus local time.
- **Inconsistent scales:** a mix of `points` (official and user-set maxima) and `verdict` results never produces a combined number.
- **Small samples:** each threshold in §5, just below and just at the limit.
- **Read-only guarantee:** analytics endpoints run inside a read-only transaction; a test asserts the database is byte-identical (or row-identical) before and after running every endpoint with every filter.
- **Traceability:** for each metric, the drill-down returns exactly the records used in the calculation.
- **Snapshots:** a saved snapshot does not change after records change.
- **Export:** CSV and JSON outputs match their documented columns and fields.

## 12. Known limitations
- Without official points, most performance data is verdict counts, which are coarse.
- AI-derived inputs (accepted evaluations) are only as reliable as the grading and the user's review.
- Topic insights depend on the user confirming topic tags; courses without tags get no topic view.
- There is no measure of time spent studying, and the app doesn't pretend to have one.
