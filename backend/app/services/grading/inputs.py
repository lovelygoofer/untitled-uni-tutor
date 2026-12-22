"""Collect what an evaluation is based on, from the existing tables.

Everything comes from the existing infrastructure: the submission's files and
their extractions (``ExtractionService``), the assignment's instructions text and
problem resource, an official rubric resource, the official solution resource and
the course's other extracted materials. Nothing is parsed or extracted here, and
nothing is written: the submission, its files and the resources are only read.

Ownership: the submission's assignment determines the course, and every resource
used (rubric, solution, materials) must belong to that course.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.grounding import Chunk, SourceBlock, chunk_blocks
from app.core.errors import AppError
from app.models.course import Assignment, Course, Resource
from app.models.evaluation import Evaluation, EvaluationItem
from app.models.submission import Submission, SubmissionFile
from app.services.course_material import (
    active_blocks,
    course_texts,
    file_unusable_reason,
    unusable_reason,
)
from app.services.extraction.service import ExtractionService

MAX_SUBMISSION_CHARS = 60_000
CHUNK_CHARS = 1_500
# Extensions read as source code. Code is evaluated as text and never executed.
CODE_EXTENSIONS = frozenset(
    ".py .ipynb .js .ts .java .c .h .cpp .hpp .cc .cs .go .rs .rb .php .m .r .jl .sh "
    ".scala .kt .swift .sql .hs .ml .lua .pl".split()
)


@dataclass
class RefDoc:
    """A reference document (instructions, rubric, solution or course material)."""

    kind: str  # instructions / rubric / solution / course_material
    title: str
    chunks: list[Chunk]
    resource_id: str | None = None
    extraction_id: str | None = None
    extraction_status: str | None = None

    @property
    def char_count(self) -> int:
        return sum(len(c.text) for c in self.chunks)

    @property
    def partial(self) -> bool:
        return self.extraction_status == "partial"

    def reference(self) -> dict[str, Any]:
        return {
            "resource_id": self.resource_id,
            "title": self.title,
            "extraction_id": self.extraction_id,
            "extraction_status": self.extraction_status,
            "source": "resource" if self.resource_id else "assignment_text",
        }


@dataclass
class PreviousEvaluation:
    id: str
    state: str
    created_at: Any
    total_marks: float | None
    max_marks: float | None
    items: list[dict[str, Any]]
    structure: list[dict[str, Any]]
    structure_source: str


@dataclass
class GradingInputs:
    course_id: str
    assignment_id: str
    assignment_title: str
    submission_id: str
    attempt_number: int
    submission_text: str
    submission_files: list[dict[str, Any]]
    submission_partial: bool
    looks_like_code: bool
    instructions: list[RefDoc]
    rubric: RefDoc | None
    solution: RefDoc | None
    materials: list[RefDoc]
    notes: list[dict[str, Any]] = field(default_factory=list)
    previous: PreviousEvaluation | None = None


def submission_or_404(db: Session, submission_id: str) -> tuple[Submission, Assignment, Course]:
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise AppError("Submission not found.", code="not_found", status_code=404)
    assignment = db.get(Assignment, submission.assignment_id)
    course = db.get(Course, assignment.course_id) if assignment else None
    if assignment is None or course is None:
        raise AppError("Submission not found.", code="not_found", status_code=404)
    return submission, assignment, course


def _text_doc(kind: str, title: str, text: str) -> RefDoc:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    blocks = [
        SourceBlock(sequence=i, text=p, location={"paragraph": i + 1})
        for i, p in enumerate(paragraphs)
    ]
    chunks = chunk_blocks(blocks, resource_id="", resource_title=title, max_chars=CHUNK_CHARS)
    return RefDoc(kind=kind, title=title, chunks=chunks)


def _resource_doc(
    db: Session, extraction: ExtractionService, resource: Resource, kind: str
) -> tuple[RefDoc | None, AppError | None]:
    problem = unusable_reason(db, extraction, resource)
    if problem is not None:
        return None, problem
    assert resource.file_id is not None
    active, blocks = active_blocks(extraction, resource.file_id)
    if not blocks:
        return None, AppError("The extracted text is empty.", code="empty_source", status_code=422)
    chunks = chunk_blocks(
        blocks, resource_id=resource.id, resource_title=resource.title, max_chars=CHUNK_CHARS
    )
    doc = RefDoc(
        kind=kind,
        title=resource.title,
        chunks=chunks,
        resource_id=resource.id,
        extraction_id=active.id,
        extraction_status=active.status,
    )
    return doc, None


def _course_resource(db: Session, course_id: str, resource_id: str, role: str) -> Resource:
    resource = db.get(Resource, resource_id)
    if resource is None or resource.course_id != course_id:
        raise AppError(
            f"The {role} resource was not found in this assignment's course.",
            code="not_found",
            status_code=404,
            details={"role": role},
        )
    return resource


def _reference_unusable(role: str, resource: Resource, problem: AppError) -> AppError:
    return AppError(
        f"The {role} cannot be used: {problem.message}",
        code="reference_unusable",
        status_code=problem.status_code if problem.status_code == 409 else 422,
        details={"role": role, "resource_id": resource.id, "reason": problem.code}
        | dict(problem.details or {}),
    )


def _submission_text(
    db: Session, extraction: ExtractionService, submission: Submission
) -> tuple[str, list[dict[str, Any]], bool, bool]:
    rows = db.scalars(
        select(SubmissionFile)
        .where(SubmissionFile.submission_id == submission.id)
        .order_by(SubmissionFile.sequence, SubmissionFile.created_at)
    ).all()
    if not rows:
        raise AppError(
            "This submission has no files or typed answers to evaluate.",
            code="empty_submission",
            status_code=422,
        )
    problems: list[dict[str, Any]] = []
    pending = False
    texts: list[tuple[SubmissionFile, str]] = []
    files: list[dict[str, Any]] = []
    partial = False
    for row in rows:
        problem = file_unusable_reason(db, extraction, row.file_id)
        if problem is None:
            active, blocks = active_blocks(extraction, row.file_id)
            text = "\n".join(b.text for b in blocks).strip()
            if not text:
                problem = AppError("No text was found in this file.", code="empty_text")
            else:
                partial = partial or active.status == "partial"
                texts.append((row, text))
                files.append(
                    {
                        "file_row_id": row.id,
                        "original_filename": row.original_filename,
                        "extraction_id": active.id,
                        "extraction_status": active.status,
                        "char_count": len(text),
                    }
                )
        if problem is not None:
            pending = pending or problem.code in {"extraction_pending", "not_extracted"}
            problems.append(
                {
                    "file_row_id": row.id,
                    "original_filename": row.original_filename,
                    "code": problem.code,
                    "reason": (problem.details or {}).get("reason", problem.code),
                    "message": problem.message,
                }
            )
    if problems:
        names = ", ".join(repr(p["original_filename"]) for p in problems[:3])
        raise AppError(
            (
                f"Text extraction has not finished for {names}; try again when it has."
                if pending
                else f"This submission cannot be evaluated: no usable text was extracted "
                f"from {names}. Retry the extraction or add a typed answer in a new attempt."
            ),
            code="extraction_pending" if pending else "submission_unusable",
            status_code=409 if pending else 422,
            details={"files": problems},
        )
    if len(texts) == 1:
        combined = texts[0][1]
    else:
        combined = "\n\n".join(
            f"[File {i}: {row.original_filename}]\n{text}"
            for i, (row, text) in enumerate(texts, start=1)
        )
    if len(combined) > MAX_SUBMISSION_CHARS:
        raise AppError(
            f"This submission is too long to evaluate ({len(combined):,} characters of text; "
            f"the limit is {MAX_SUBMISSION_CHARS:,}).",
            code="submission_too_long",
            status_code=413,
        )
    looks_like_code = any(
        PurePosixPath(row.original_filename.lower()).suffix in CODE_EXTENSIONS for row, _ in texts
    )
    return combined, files, partial, looks_like_code


def previous_evaluation(db: Session, evaluation_id: str, assignment_id: str) -> PreviousEvaluation:
    row = db.get(Evaluation, evaluation_id)
    if row is None:
        raise AppError(
            "The evaluation to reassess was not found.", code="not_found", status_code=404
        )
    submission = db.get(Submission, row.submission_id)
    if submission is None or submission.assignment_id != assignment_id:
        raise AppError(
            "The evaluation to reassess belongs to a different assignment.",
            code="invalid_reassessment",
            status_code=422,
        )
    items = db.scalars(
        select(EvaluationItem)
        .where(EvaluationItem.evaluation_id == row.id, EvaluationItem.graded.is_(True))
        .order_by(EvaluationItem.sequence)
    ).all()
    return PreviousEvaluation(
        id=row.id,
        state=row.state,
        created_at=row.created_at,
        total_marks=row.total_marks,
        max_marks=row.max_marks,
        items=[
            {
                "key": i.key,
                "verdict": i.verdict,
                "marks": i.marks,
                "max_marks": i.max_marks,
                "rationale": (i.rationale_md or "")[:600],
            }
            for i in items
        ],
        structure=list(row.structure or []),
        structure_source=row.structure_source,
    )


def collect_inputs(
    db: Session,
    extraction: ExtractionService,
    submission_id: str,
    *,
    rubric_resource_id: str | None,
    solution_resource_id: str | None,
    use_course_materials: bool,
    structure_has_prompts: bool,
) -> GradingInputs:
    submission, assignment, course = submission_or_404(db, submission_id)
    if submission.status == "draft":
        raise AppError(
            "Submit this attempt before asking for an evaluation; a draft can still change.",
            code="submission_not_submitted",
            status_code=409,
        )
    text, files, partial, looks_like_code = _submission_text(db, extraction, submission)
    notes: list[dict[str, Any]] = []

    instructions: list[RefDoc] = []
    instruction_problem: AppError | None = None
    if assignment.instructions and assignment.instructions.strip():
        instructions.append(
            _text_doc("instructions", "Assignment instructions", assignment.instructions)
        )
    if assignment.problem_resource_id:
        resource = db.get(Resource, assignment.problem_resource_id)
        if resource is not None and resource.course_id == course.id:
            doc, instruction_problem = _resource_doc(db, extraction, resource, "instructions")
            if doc is not None:
                instructions.append(doc)
            else:
                assert instruction_problem is not None
                notes.append(
                    {
                        "code": "instructions_unusable",
                        "detail": f"The problem file has no usable text "
                        f"({instruction_problem.code}).",
                    }
                )
    if not instructions and not structure_has_prompts:
        raise AppError(
            "This assignment has no usable instructions to grade against. Add the "
            "instructions text, fix the problem file's extraction, or give each question's "
            "prompt in the question structure.",
            code="missing_instructions",
            status_code=422,
            details={"reason": instruction_problem.code} if instruction_problem else {},
        )

    rubric: RefDoc | None = None
    if rubric_resource_id:
        resource = _course_resource(db, course.id, rubric_resource_id, "rubric")
        rubric, problem = _resource_doc(db, extraction, resource, "rubric")
        if problem is not None:
            raise _reference_unusable("rubric", resource, problem)

    solution: RefDoc | None = None
    if solution_resource_id:
        resource = _course_resource(db, course.id, solution_resource_id, "solution")
        solution, problem = _resource_doc(db, extraction, resource, "solution")
        if problem is not None:
            raise _reference_unusable("solution", resource, problem)
    elif assignment.solution_resource_id:
        resource = db.get(Resource, assignment.solution_resource_id)
        if resource is not None and resource.course_id == course.id:
            solution, problem = _resource_doc(db, extraction, resource, "solution")
            if problem is not None:
                notes.append(
                    {
                        "code": "solution_unusable",
                        "detail": f"The official solution file has no usable text "
                        f"({problem.code}), so it was not used.",
                    }
                )

    materials: list[RefDoc] = []
    if use_course_materials:
        used = {
            assignment.problem_resource_id,
            rubric.resource_id if rubric else None,
            solution.resource_id if solution else None,
        }
        # Other assignments' official solutions stay out: they may still be hidden
        # from the student (spec §10).
        hidden = set(
            db.scalars(
                select(Resource.id).where(
                    Resource.course_id == course.id, Resource.category.like("%_solution")
                )
            )
        )
        texts, _skipped = course_texts(db, extraction, course.id)
        for source in texts:
            if source.resource_id in used or source.resource_id in hidden:
                continue
            materials.append(
                RefDoc(
                    kind="course_material",
                    title=source.title,
                    chunks=chunk_blocks(
                        source.blocks,
                        resource_id=source.resource_id,
                        resource_title=source.title,
                        max_chars=CHUNK_CHARS,
                    ),
                    resource_id=source.resource_id,
                    extraction_id=source.extraction_id,
                    extraction_status=source.extraction_status,
                )
            )

    return GradingInputs(
        course_id=course.id,
        assignment_id=assignment.id,
        assignment_title=assignment.title,
        submission_id=submission.id,
        attempt_number=submission.attempt_number,
        submission_text=text,
        submission_files=files,
        submission_partial=partial,
        looks_like_code=looks_like_code,
        instructions=instructions,
        rubric=rubric,
        solution=solution,
        materials=materials,
        notes=notes,
    )
