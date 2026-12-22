"""AI-assisted assignment evaluation (docs/specs/grading.md, decisions G1–G10).

Flow for ``evaluate``:

1. Resolve the question structure (from the request, or reused from the
   evaluation being reassessed, or the whole submission as one item) and collect
   the inputs through the existing extraction infrastructure. A draft, a
   submission without usable text, missing instructions or an unusable rubric
   fail here, before anything is sent.
2. Grade each question with one ``assignment_evaluation`` call through
   ``AIOrchestrator`` (task profile, external-AI consent, operation record, no
   fallback). The reply is validated deterministically; one retry with the
   validation errors is allowed, after which the attempt fails.
3. Compute totals, the verdict summary, provisional reasons and confidence in
   code, and save the evaluation and its items in one transaction.

The submission, its files and every resource are only read. Each evaluation is a
new row; a reassessment points to the one it replaces. A provider error, a
truncated reply or a reply that fails validation twice is saved as a ``failed``
evaluation (never a result) when anything was sent, and the error is returned
with ``details.evaluation_id``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.orchestrator import AIOrchestrator, TaskResult, get_ai_orchestrator
from app.ai.types import AIError, Message
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models.evaluation import Evaluation, EvaluationItem
from app.models.submission import Submission
from app.schemas.courses import iso
from app.services.extraction.service import ExtractionService, get_extraction_service
from app.services.grading.inputs import (
    GradingInputs,
    collect_inputs,
    previous_evaluation,
    submission_or_404,
)
from app.services.grading.prompts import (
    PROMPT_VERSION,
    SYSTEM,
    QuestionPrompt,
    build_question_prompt,
    retry_prompt,
)
from app.services.grading.structure import Question, Structure, parse_structure, whole_submission
from app.services.grading.validation import LeafResult, validate_reply

TASK = "assignment_evaluation"
NOT_OFFICIAL = "AI-assisted evaluation. Not an official grade."
# Nothing was sent to a provider for these, so no failed evaluation is stored.
_NOTHING_SENT = frozenset({"not_configured", "consent_required", "missing_credentials"})
_LEVELS = ("high", "medium", "low")
_RAW_OUTPUT_LIMIT = 20_000
# Text in a submission that addresses the grader rather than answering the work.
_INSTRUCTION_RE = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?)"
    r"|(give|award|assign) (me |this )?(full|maximum|max|all( the)?) (marks|points|credit|score)"
    r"|system prompt|you are now|disregard (the |all )?(rubric|instructions)"
    r"|grade this (as )?(correct|100)",
    re.IGNORECASE,
)


@dataclass
class EvaluationRequest:
    questions: list[dict[str, Any]] | None = None
    rubric_resource_id: str | None = None
    solution_resource_id: str | None = None
    use_course_materials: bool = True
    context_note: str | None = None
    supersedes_evaluation_id: str | None = None
    reassessment_reason: str | None = None


@dataclass
class _Run:
    """What one evaluation attempt has done so far."""

    operation_ids: list[str] = field(default_factory=list)
    input_tokens: int | None = 0
    output_tokens: int | None = 0
    provider: str | None = None
    model: str | None = None

    def add(self, result: TaskResult) -> None:
        self.operation_ids.append(result.operation_id)
        usage = result.response.usage
        self.input_tokens = _add(self.input_tokens, usage.input_tokens)
        self.output_tokens = _add(self.output_tokens, usage.output_tokens)
        self.provider = result.response.provider
        self.model = result.response.model


@dataclass
class _Graded:
    question: Question
    prompt: QuestionPrompt
    results: list[LeafResult]
    operation_id: str
    attempts: int


class _GradingFailed(Exception):
    def __init__(self, error: AIError, *, validation_errors=None, raw_output=None) -> None:
        self.error = error
        self.validation_errors = validation_errors
        self.raw_output = raw_output


def _add(total: int | None, value: int | None) -> int | None:
    return None if total is None or value is None else total + value


def _lower(level: str, steps: int) -> str:
    return _LEVELS[min(len(_LEVELS) - 1, _LEVELS.index(level) + steps)]


class EvaluationService:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        extraction: ExtractionService,
        orchestrator: AIOrchestrator,
        *,
        max_attempts: int = 2,
    ) -> None:
        self._session_factory = session_factory
        self._extraction = extraction
        self._orchestrator = orchestrator
        self.max_attempts = max_attempts

    # -- public ----------------------------------------------------------------

    def evaluate(self, submission_id: str, request: EvaluationRequest) -> dict[str, Any]:
        """Evaluate the submission and store the result as a new evaluation."""
        with self._session_factory() as db:
            submission, assignment, _course = submission_or_404(db, submission_id)
            previous = None
            if request.supersedes_evaluation_id:
                previous = previous_evaluation(db, request.supersedes_evaluation_id, assignment.id)
            structure = self._structure(request, previous)
            inputs = collect_inputs(
                db,
                self._extraction,
                submission.id,
                rubric_resource_id=request.rubric_resource_id,
                solution_resource_id=request.solution_resource_id,
                use_course_materials=request.use_course_materials,
                structure_has_prompts=any(
                    q.prompt or any(leaf.prompt for leaf in q.leaves) for q in structure.questions
                ),
            )
            inputs.previous = previous if previous and previous.state == "completed" else None
        run = _Run()
        graded: list[_Graded] = []
        try:
            for question in structure.questions:
                graded.append(self._grade(question, structure, inputs, request, run))
        except _GradingFailed as failure:
            if failure.error.kind not in _NOTHING_SENT and run.operation_ids:
                evaluation_id = self._save_failed(inputs, structure, request, run, failure)
                failure.error.details = {
                    **(failure.error.details or {}),
                    "evaluation_id": evaluation_id,
                }
            raise failure.error from None
        return self._save_completed(inputs, structure, request, run, graded)

    def get(self, evaluation_id: str) -> dict[str, Any]:
        with self._session_factory() as db:
            row = db.get(Evaluation, evaluation_id)
            if row is None:
                raise AppError("Evaluation not found.", code="not_found", status_code=404)
            submission, assignment, course = submission_or_404(db, row.submission_id)
            items = self._items(db, row.id)
            latest = self._latest_completed_id(db, submission.id)
            superseded_by = db.scalars(
                select(Evaluation.id).where(Evaluation.supersedes_evaluation_id == row.id)
            ).all()
            from app.services.grading.reviews import review_state

            return {
                **evaluation_json(
                    row,
                    items,
                    assignment_id=assignment.id,
                    course_id=course.id,
                    latest=row.id == latest,
                    superseded_by=list(superseded_by),
                ),
                "review_state": review_state(db, row.id),
            }

    def history(self, submission_id: str) -> list[dict[str, Any]]:
        """Every evaluation of the submission, newest first (failed attempts included)."""
        with self._session_factory() as db:
            submission, _assignment, _course = submission_or_404(db, submission_id)
            rows = db.scalars(
                select(Evaluation)
                .where(Evaluation.submission_id == submission.id)
                .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
            ).all()
            latest = self._latest_completed_id(db, submission.id)
            from app.services.grading.reviews import review_states

            states = review_states(db, [row.id for row in rows])
            return [
                {**history_json(row, latest=row.id == latest), "review_state": states[row.id]}
                for row in rows
            ]

    # -- grading ---------------------------------------------------------------

    @staticmethod
    def _structure(request: EvaluationRequest, previous) -> Structure:
        if request.questions:
            return parse_structure(request.questions, source="user")
        if previous is not None and previous.structure_source != "none" and previous.structure:
            return parse_structure(previous.structure, source="previous_evaluation")
        return whole_submission()

    def _grade(
        self,
        question: Question,
        structure: Structure,
        inputs: GradingInputs,
        request: EvaluationRequest,
        run: _Run,
    ) -> _Graded:
        prompt = build_question_prompt(
            question,
            inputs,
            whole=structure.is_whole,
            use_materials=request.use_course_materials,
            context_note=request.context_note,
            reassessment_reason=request.reassessment_reason,
        )
        ref = f"submission:{inputs.submission_id}"
        history: tuple[Message, ...] = ()
        user = prompt.user
        errors: list[str] = []
        raw = ""
        for attempt in range(1, self.max_attempts + 1):
            try:
                result = self._orchestrator.generate(
                    TASK, user, system=SYSTEM, history=history, feature_ref=ref
                )
            except AIError as error:
                failed_operation = (error.details or {}).get("operation_id")
                if failed_operation:
                    run.operation_ids.append(failed_operation)
                raise _GradingFailed(error) from None
            run.add(result)
            raw = result.response.text
            if result.response.truncated:
                raise _GradingFailed(
                    AIError(
                        "output_truncated",
                        "The evaluation was cut off at the output limit, so it was not "
                        "saved as a result. Raise "
                        "APP_AI_ASSIGNMENT_EVALUATION_MAX_OUTPUT_TOKENS and try again.",
                        provider=result.response.provider,
                        request_id=result.response.request_id,
                        details={"operation_id": result.operation_id},
                    ),
                    raw_output=raw,
                )
            results, errors = validate_reply(
                raw,
                question.leaves,
                valid_ids=set(prompt.sources),
                rubric_ids=set(prompt.rubric_ids),
                has_solution=inputs.solution is not None,
                submission=inputs.submission_text,
            )
            if not errors:
                return _Graded(question, prompt, results, result.operation_id, attempt)
            history = (*history, Message("user", user), Message("assistant", raw))
            user = retry_prompt(errors)
        raise _GradingFailed(
            AIError(
                "invalid_output",
                f"The model's evaluation of question {question.key} failed validation "
                f"{self.max_attempts} times, so no result was saved. Try again, or use a "
                "stronger model for the assignment_evaluation task.",
                provider=run.provider,
                details={"operation_id": run.operation_ids[-1], "errors": errors[:20]},
            ),
            validation_errors=errors,
            raw_output=raw,
        )

    # -- results ---------------------------------------------------------------

    @staticmethod
    def _base_inputs(inputs: GradingInputs, structure: Structure) -> dict[str, Any]:
        return {
            "submission": {
                "id": inputs.submission_id,
                "attempt_number": inputs.attempt_number,
                "files": inputs.submission_files,
            },
            "instructions": [doc.reference() for doc in inputs.instructions],
            "rubric": inputs.rubric.reference() if inputs.rubric else None,
            "solution": inputs.solution.reference() if inputs.solution else None,
            "structure_source": structure.source,
            "previous_evaluation_id": inputs.previous.id if inputs.previous else None,
        }

    @staticmethod
    def _packet_hash(
        inputs: GradingInputs, structure: Structure, request: EvaluationRequest
    ) -> str:
        packet = {
            "prompt_version": PROMPT_VERSION,
            "submission": inputs.submission_text,
            "instructions": [[c.text for c in d.chunks] for d in inputs.instructions],
            "rubric": [c.text for c in inputs.rubric.chunks] if inputs.rubric else None,
            "solution": [c.text for c in inputs.solution.chunks] if inputs.solution else None,
            "structure": structure.snapshot(),
            "context_note": request.context_note,
            "reassessment_reason": request.reassessment_reason,
            "previous_evaluation_id": inputs.previous.id if inputs.previous else None,
            "use_course_materials": request.use_course_materials,
        }
        encoded = json.dumps(packet, sort_keys=True, ensure_ascii=False).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _save_failed(
        self,
        inputs: GradingInputs,
        structure: Structure,
        request: EvaluationRequest,
        run: _Run,
        failure: _GradingFailed,
    ) -> str:
        with self._session_factory() as db, db.begin():
            if db.get(Submission, inputs.submission_id) is None:
                return ""
            row = Evaluation(
                submission_id=inputs.submission_id,
                state="failed",
                mode="rubric_based" if inputs.rubric else "provisional",
                basis_rubric=inputs.rubric is not None,
                basis_solution=inputs.solution is not None,
                basis_independent=inputs.rubric is None,
                provisional=True,
                provisional_reasons=[],
                notes=list(inputs.notes),
                structure=structure.snapshot(),
                structure_source=structure.source,
                inputs=self._base_inputs(inputs, structure),
                packet_hash=self._packet_hash(inputs, structure, request),
                context_note=request.context_note,
                supersedes_evaluation_id=request.supersedes_evaluation_id,
                reassessment_reason=request.reassessment_reason,
                prompt_version=PROMPT_VERSION,
                provider_kind=run.provider or failure.error.provider,
                model=run.model,
                operation_ids=list(run.operation_ids),
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                error_code=failure.error.kind,
                error_message=failure.error.message,
                validation_errors=failure.validation_errors,
                raw_output=(failure.raw_output or "")[:_RAW_OUTPUT_LIMIT] or None,
                strengths=[],
                improvements=[],
            )
            db.add(row)
            db.flush()
            return row.id

    def _save_completed(
        self,
        inputs: GradingInputs,
        structure: Structure,
        request: EvaluationRequest,
        run: _Run,
        graded: list[_Graded],
    ) -> dict[str, Any]:
        reasons: list[dict[str, Any]] = []

        def reason(code: str, origin: str, detail: str, keys: list[str] | None = None) -> None:
            entry: dict[str, Any] = {"code": code, "origin": origin, "detail": detail}
            if keys:
                entry["item_keys"] = keys
            reasons.append(entry)

        all_results = [r for g in graded for r in g.results]
        if inputs.rubric is None:
            reason(
                "no_official_rubric",
                "source",
                "No official rubric was available; the marks come from the model's "
                "independent reasoning.",
            )
        if structure.is_whole:
            reason(
                "no_question_structure",
                "source",
                "No question structure was confirmed, so the submission was graded as a whole.",
            )
        partial_inputs = [d.title for d in inputs.instructions if d.partial]
        partial_inputs += [d.title for d in (inputs.rubric, inputs.solution) if d and d.partial]
        if inputs.submission_partial:
            partial_inputs.insert(0, "the submission")
        if partial_inputs:
            reason(
                "extraction_partial",
                "source",
                "Text extraction was incomplete for " + ", ".join(partial_inputs) + ".",
            )
        not_found = [r.key for r in all_results if not r.answer_found]
        if not_found:
            reason(
                "answer_not_found",
                "source",
                "The model could not find an answer for some items; they are shown as not "
                "attempted. Check that the answer is not just missed.",
                not_found,
            )
        ambiguous = [r.key for r in all_results if r.ambiguous_question]
        if ambiguous:
            reason(
                "ambiguous_question", "source", "The model found the question ambiguous.", ambiguous
            )
        suspected = [r.key for r in all_results if r.suspected_instructions]
        if suspected or _INSTRUCTION_RE.search(inputs.submission_text):
            reason(
                "submission_contains_instructions",
                "source",
                "The submission contains text addressed to the grader. It was treated as "
                "part of the answer, never as an instruction, and marks stayed within the "
                "limits checked by the application.",
                suspected or None,
            )
        low = [r.key for r in all_results if r.confidence == "low"]
        if low:
            reason("model_low_confidence", "model", "The model reported low confidence.", low)
        retried = [g.question.key for g in graded if g.attempts > 1]
        if retried:
            reason(
                "validation_retry",
                "model",
                "The model's first reply failed validation; the result passed on a retry.",
                retried,
            )

        notes = list(inputs.notes)
        if inputs.solution is None:
            notes.append(
                {"code": "no_official_solution", "detail": "No official solution was used."}
            )
        if inputs.looks_like_code:
            notes.append(
                {
                    "code": "code_not_executed",
                    "detail": "Code in the submission was evaluated by reading it; it was "
                    "never executed.",
                }
            )
        max_total = structure.max_total
        if max_total is None:
            notes.append(
                {
                    "code": "total_unknown",
                    "detail": "Some items have no marks available, so no total score is given.",
                }
            )

        source_reasons = {r["code"] for r in reasons if r["origin"] == "source"}
        model_reasons = {r["code"] for r in reasons if r["origin"] == "model"}
        source_conf = _lower("high", len(source_reasons))
        model_conf = _lower("high", len(model_reasons))
        overall = _LEVELS[max(_LEVELS.index(source_conf), _LEVELS.index(model_conf))]

        by_key = {r.key: r for r in all_results}
        rows: list[EvaluationItem] = []
        question_totals: list[float | None] = []
        strengths: list[dict[str, Any]] = []
        improvements: list[dict[str, Any]] = []
        sequence = 0
        for g in graded:
            q = g.question
            leaf_marks = [by_key[leaf.key].marks for leaf in q.leaves]
            q_marks = sum(m or 0.0 for m in leaf_marks) if q.max_marks is not None else None
            question_totals.append(q_marks)
            if q.has_parts:
                sequence += 1
                rows.append(
                    EvaluationItem(
                        sequence=sequence,
                        key=q.key,
                        question_key=q.key,
                        part_key=None,
                        level="question",
                        graded=False,
                        marks=q_marks,
                        max_marks=q.max_marks,
                        operation_id=g.operation_id,
                        attempts=g.attempts,
                    )
                )
            for leaf in q.leaves:
                r = by_key[leaf.key]
                sequence += 1
                refs = [g.prompt.sources[i].reference() for i in r.references]
                strengths += [{"item_key": r.key, "text": t} for t in r.strengths]
                improvements += [{"item_key": r.key, "text": t} for t in r.improvements]
                rows.append(
                    EvaluationItem(
                        sequence=sequence,
                        key=leaf.key,
                        question_key=q.key,
                        part_key=leaf.part_key,
                        level="part" if leaf.part_key is not None else "question",
                        graded=True,
                        verdict=r.verdict,
                        marks=r.marks,
                        max_marks=leaf.max_marks,
                        answer_found=r.answer_found,
                        rationale_md=r.rationale,
                        correct_aspects=r.correct_aspects,
                        issues=r.issues,
                        criteria=r.criteria,
                        solution_comparison=r.solution_comparison,
                        references=refs,
                        strengths=r.strengths,
                        improvements=r.improvements,
                        model_confidence=r.confidence,
                        uncertainty_md=r.uncertainty,
                        ambiguous_question=r.ambiguous_question,
                        suspected_instructions=r.suspected_instructions,
                        alternative_method=r.alternative_method,
                        operation_id=g.operation_id,
                        attempts=g.attempts,
                    )
                )
        total = (
            sum(t or 0.0 for t in question_totals)
            if max_total is not None and all(t is not None for t in question_totals)
            else None
        )
        if total is not None and max_total is not None and total > max_total + 1e-6:
            # Cannot happen after validation; refuse rather than store an impossible total.
            raise AppError("Inconsistent marks.", code="invalid_output", status_code=502)
        verdicts = Counter(r.verdict for r in all_results)
        independent = inputs.rubric is None or any(
            not r.criteria_sources for r in all_results if r.answer_found
        )
        used_materials = list(dict.fromkeys(i for g in graded for i in g.prompt.used_material_ids))
        material_titles = {d.resource_id: d.title for d in inputs.materials}
        base = self._base_inputs(inputs, structure)
        base["course_materials"] = [
            {"resource_id": rid, "title": material_titles.get(rid)} for rid in used_materials
        ]
        mode = "rubric_based" if inputs.rubric is not None else "provisional"
        summary = _summary(mode, total, max_total, graded, by_key, verdicts)
        with self._session_factory() as db, db.begin():
            if db.get(Submission, inputs.submission_id) is None:
                raise AppError(
                    "The submission was deleted while it was being evaluated.",
                    code="not_found",
                    status_code=404,
                )
            row = Evaluation(
                submission_id=inputs.submission_id,
                state="completed",
                mode=mode,
                basis_rubric=inputs.rubric is not None,
                basis_solution=inputs.solution is not None,
                basis_independent=independent,
                provisional=bool(reasons),
                provisional_reasons=reasons,
                notes=notes,
                source_confidence=source_conf,
                model_confidence=model_conf,
                confidence=overall,
                total_marks=total,
                max_marks=max_total,
                verdict_summary={v: verdicts.get(v, 0) for v in verdicts},
                summary_md=summary,
                strengths=strengths,
                improvements=improvements,
                structure=structure.snapshot(),
                structure_source=structure.source,
                inputs=base,
                packet_hash=self._packet_hash(inputs, structure, request),
                context_note=request.context_note,
                supersedes_evaluation_id=request.supersedes_evaluation_id,
                reassessment_reason=request.reassessment_reason,
                prompt_version=PROMPT_VERSION,
                provider_kind=run.provider,
                model=run.model,
                operation_ids=list(run.operation_ids),
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
            )
            db.add(row)
            db.flush()
            for item in rows:
                item.evaluation_id = row.id
                db.add(item)
            db.flush()
            return {
                **evaluation_json(
                    row,
                    rows,
                    assignment_id=inputs.assignment_id,
                    course_id=inputs.course_id,
                    latest=True,
                    superseded_by=[],
                ),
                "review_state": "unreviewed",
            }

    @staticmethod
    def _items(db: Session, evaluation_id: str) -> list[EvaluationItem]:
        return list(
            db.scalars(
                select(EvaluationItem)
                .where(EvaluationItem.evaluation_id == evaluation_id)
                .order_by(EvaluationItem.sequence)
            )
        )

    @staticmethod
    def _latest_completed_id(db: Session, submission_id: str) -> str | None:
        return db.scalars(
            select(Evaluation.id)
            .where(Evaluation.submission_id == submission_id, Evaluation.state == "completed")
            .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
            .limit(1)
        ).first()


def _summary(mode, total, max_total, graded, by_key, verdicts) -> str:
    lines = [NOT_OFFICIAL]
    lines.append(
        "Based on the official rubric."
        if mode == "rubric_based"
        else "Provisional: no official rubric was available, so this uses the model's "
        "independent reasoning."
    )
    if total is not None:
        lines.append(f"Score: {total:g} / {max_total:g}.")
    counts = ", ".join(f"{n} {v.replace('_', ' ')}" for v, n in sorted(verdicts.items()))
    lines.append(f"Verdicts: {counts}.")
    for g in graded:
        for leaf in g.question.leaves:
            r = by_key[leaf.key]
            marks = f"{r.marks:g}/{leaf.max_marks:g}" if leaf.max_marks is not None else "—"
            lines.append(f"- {leaf.key}: {r.verdict.replace('_', ' ')} ({marks})")
    return "\n".join(lines)


def _item_json(item: EvaluationItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "key": item.key,
        "question_key": item.question_key,
        "part_key": item.part_key,
        "level": item.level,
        "graded": item.graded,
        "verdict": item.verdict,
        "marks": item.marks,
        "max_marks": item.max_marks,
        "answer_found": item.answer_found,
        "rationale": item.rationale_md,
        "correct_aspects": item.correct_aspects or [],
        "issues": item.issues or [],
        "criteria": item.criteria or [],
        "solution_comparison": item.solution_comparison,
        "references": item.references or [],
        "strengths": item.strengths or [],
        "improvements": item.improvements or [],
        "confidence": item.model_confidence,
        "uncertainty": item.uncertainty_md,
        "ambiguous_question": item.ambiguous_question,
        "suspected_instructions_in_submission": item.suspected_instructions,
        "alternative_method": item.alternative_method,
        "operation_id": item.operation_id,
        "attempts": item.attempts,
    }


def _questions(items: list[EvaluationItem]) -> list[dict[str, Any]]:
    """Items nested as questions with their parts."""
    questions: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for item in items:
        data = _item_json(item)
        if item.level == "question":
            current = {**data, "parts": []}
            questions.append(current)
        elif current is not None and current["key"] == item.question_key:
            current["parts"].append(data)
    return questions


def history_json(row: Evaluation, *, latest: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "submission_id": row.submission_id,
        "state": row.state,
        "mode": row.mode,
        "official": False,
        "label": NOT_OFFICIAL,
        "provisional": row.provisional,
        "total_marks": row.total_marks,
        "max_marks": row.max_marks,
        "confidence": row.confidence,
        "verdict_summary": row.verdict_summary,
        "error": {"code": row.error_code, "message": row.error_message}
        if row.state == "failed"
        else None,
        "is_latest": latest,
        "supersedes_evaluation_id": row.supersedes_evaluation_id,
        "provider": row.provider_kind,
        "model": row.model,
        "created_at": iso(row.created_at),
    }


def evaluation_json(
    row: Evaluation,
    items: list[EvaluationItem],
    *,
    assignment_id: str,
    course_id: str,
    latest: bool,
    superseded_by: list[str],
) -> dict[str, Any]:
    return {
        **history_json(row, latest=latest),
        "assignment_id": assignment_id,
        "course_id": course_id,
        "basis": {
            "rubric": row.basis_rubric,
            "solution": row.basis_solution,
            "independent": row.basis_independent,
        },
        "provisional_reasons": row.provisional_reasons or [],
        "notes": row.notes or [],
        "confidence": {
            "source": row.source_confidence,
            "model": row.model_confidence,
            "overall": row.confidence,
        },
        "score": {
            "total_marks": row.total_marks,
            "max_marks": row.max_marks,
            "available": row.total_marks is not None,
        },
        "summary": row.summary_md,
        "strengths": row.strengths or [],
        "improvements": row.improvements or [],
        "questions": _questions(items),
        "structure": row.structure or [],
        "structure_source": row.structure_source,
        "inputs": row.inputs or {},
        "packet_hash": row.packet_hash,
        "context_note": row.context_note,
        "reassessment_reason": row.reassessment_reason,
        "superseded_by": superseded_by,
        "prompt_version": row.prompt_version,
        "operation_ids": row.operation_ids or [],
        "usage": {"input_tokens": row.input_tokens, "output_tokens": row.output_tokens},
        "validation_errors": row.validation_errors,
    }


@lru_cache
def get_evaluation_service() -> EvaluationService:
    return EvaluationService(get_session_factory(), get_extraction_service(), get_ai_orchestrator())
