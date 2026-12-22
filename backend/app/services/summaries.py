"""Course summaries: summarize one course resource from its extracted text.

Uses the ``course_summary`` task through ``AIOrchestrator`` only, so every call
honours the task's provider, model, limits and the external-AI switch, is recorded
in ``ai_operations``, and never falls back to another provider or model.

Long documents are summarized in two stages: each chunk of the extracted text is
summarized on its own, then the partial summaries are combined (in rounds, if
there are many) into one summary. A response cut off at the output limit fails
the whole summary (``output_truncated``) rather than storing an incomplete one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.grounding import UNTRUSTED_MATERIAL_RULE, chunk_blocks, material
from app.ai.orchestrator import AIOrchestrator, TaskResult, get_ai_orchestrator
from app.ai.types import AIError
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models.course import Resource
from app.models.summary import ResourceSummary
from app.schemas.courses import iso
from app.services.course_material import load_resource_text, resource_in_course_or_404
from app.services.extraction.service import ExtractionService, get_extraction_service

PROMPT_VERSION = "course_summary.v1"
TASK = "course_summary"
DEFAULT_CHUNK_CHARS = 12_000  # about 3,000 tokens of source text per call
DEFAULT_MAX_CHUNKS = 40

SYSTEM = (
    "You write study summaries of university course material for a student.\n"
    "- " + UNTRUSTED_MATERIAL_RULE.format(tag="course_material") + "\n"
    "- Summarize only what the material says. Do not add facts, examples or claims it "
    "does not contain. If it contains no meaningful course content, say so plainly.\n"
    "- Keep key definitions, results, methods, formulas and examples. Use short headings "
    "or bullet points where they help. Answer in the language of the material."
)


@dataclass
class _Calls:
    operation_ids: list[str]
    input_tokens: int | None = 0
    output_tokens: int | None = 0

    def add(self, result: TaskResult) -> None:
        self.operation_ids.append(result.operation_id)
        usage = result.response.usage
        self.input_tokens = _add(self.input_tokens, usage.input_tokens)
        self.output_tokens = _add(self.output_tokens, usage.output_tokens)


def _add(total: int | None, value: int | None) -> int | None:
    return None if total is None or value is None else total + value


class SummaryService:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        extraction: ExtractionService,
        orchestrator: AIOrchestrator,
        *,
        chunk_chars: int = DEFAULT_CHUNK_CHARS,
        max_chunks: int = DEFAULT_MAX_CHUNKS,
    ) -> None:
        self._session_factory = session_factory
        self._extraction = extraction
        self._orchestrator = orchestrator
        self.chunk_chars = chunk_chars
        self.max_chunks = max_chunks

    # -- public ----------------------------------------------------------------

    def generate(self, course_id: str, resource_id: str) -> dict[str, Any]:
        """Summarize the resource and store the summary as a new row."""
        with self._session_factory() as db:
            resource = resource_in_course_or_404(db, course_id, resource_id)
            source = load_resource_text(db, self._extraction, resource)
        chunks = chunk_blocks(
            source.blocks,
            resource_id=source.resource_id,
            resource_title=source.title,
            max_chars=self.chunk_chars,
        )
        if len(chunks) > self.max_chunks:
            raise AppError(
                f"This resource is too long to summarize ({source.char_count:,} characters; "
                f"the limit is about {self.max_chunks * self.chunk_chars:,}).",
                code="source_too_long",
                status_code=413,
            )
        calls = _Calls(operation_ids=[])
        ref = f"resource:{source.resource_id}"
        if len(chunks) == 1:
            final = self._call(
                "Summarize this course resource.\n\n"
                + material("course_material", chunks[0].text, title=source.title),
                ref,
                calls,
            )
        else:
            partials = [
                self._call(
                    f"Summarize part {c.index + 1} of {len(chunks)} of a course resource. "
                    "It will be combined with summaries of the other parts, so do not add an "
                    "introduction or conclusion.\n\n"
                    + material(
                        "course_material",
                        c.text,
                        title=source.title,
                        part=f"{c.index + 1} of {len(chunks)}",
                    ),
                    ref,
                    calls,
                ).text
                for c in chunks
            ]
            final = self._combine(partials, source.title, ref, calls)

        with self._session_factory() as db, db.begin():
            if db.get(Resource, source.resource_id) is None:
                raise AppError(
                    "The resource was deleted while it was being summarized.",
                    code="not_found",
                    status_code=404,
                )
            row = ResourceSummary(
                resource_id=source.resource_id,
                extraction_id=source.extraction_id,
                extraction_status=source.extraction_status,
                source_partial=source.partial,
                source_char_count=source.char_count,
                chunk_count=len(chunks),
                text=final.text,
                prompt_version=PROMPT_VERSION,
                provider_kind=final.response.provider,
                model=final.response.model,
                operation_ids=calls.operation_ids,
                input_tokens=calls.input_tokens,
                output_tokens=calls.output_tokens,
            )
            db.add(row)
            db.flush()
            return summary_json(row, course_id=course_id, title=source.title, latest=True)

    def list(self, course_id: str, resource_id: str) -> list[dict[str, Any]]:
        """Every stored summary of the resource, newest first."""
        with self._session_factory() as db:
            resource = resource_in_course_or_404(db, course_id, resource_id)
            rows = db.scalars(
                select(ResourceSummary)
                .where(ResourceSummary.resource_id == resource.id)
                .order_by(ResourceSummary.created_at.desc(), ResourceSummary.id.desc())
            ).all()
            return [
                summary_json(row, course_id=course_id, title=resource.title, latest=i == 0)
                for i, row in enumerate(rows)
            ]

    # -- internals -------------------------------------------------------------

    def _combine(self, partials: list[str], title: str, ref: str, calls: _Calls) -> TaskResult:
        level = partials
        while True:
            groups = _group(level, self.chunk_chars)
            final_round = len(groups) == 1
            results = []
            for group in groups:
                if len(group) == 1 and not final_round:
                    results.append(group[0])  # nothing to combine it with in this round
                    continue
                result = self._call(
                    (
                        "Combine these summaries of consecutive parts of one course resource "
                        "into a single coherent summary. Remove repetition and keep the order "
                        "of topics."
                        if final_round
                        else "Combine these summaries of consecutive parts of one course "
                        "resource into one shorter summary of those parts, keeping the order."
                    )
                    + "\n\n"
                    + "\n\n".join(
                        material("course_material", text, title=title, part=str(i + 1))
                        for i, text in enumerate(group)
                    ),
                    ref,
                    calls,
                )
                if final_round:
                    return result
                results.append(result.text)
            level = results

    def _call(self, user: str, ref: str, calls: _Calls) -> TaskResult:
        result = self._orchestrator.generate(TASK, user, system=SYSTEM, feature_ref=ref)
        calls.add(result)
        if result.response.truncated:
            raise AIError(
                "output_truncated",
                "The summary was cut off at the output limit, so it was not saved. "
                "Raise APP_AI_COURSE_SUMMARY_MAX_OUTPUT_TOKENS and try again.",
                provider=result.response.provider,
                request_id=result.response.request_id,
                details={"operation_id": result.operation_id},
            )
        return result


def _group(texts: list[str], budget: int) -> list[list[str]]:
    """Consecutive groups within ``budget`` characters, each of at least two texts
    (except a final single one), so every round reduces the count."""
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for text in texts:
        if len(current) >= 2 and size + len(text) > budget:
            groups.append(current)
            current, size = [], 0
        current.append(text)
        size += len(text)
    if current:
        groups.append(current)
    return groups


def summary_json(
    row: ResourceSummary, *, course_id: str, title: str, latest: bool
) -> dict[str, Any]:
    return {
        "id": row.id,
        "course_id": course_id,
        "resource_id": row.resource_id,
        "resource_title": title,
        "is_latest": latest,
        "text": row.text,
        "source": {
            "extraction_id": row.extraction_id,
            "extraction_status": row.extraction_status,
            "partial": row.source_partial,
            "char_count": row.source_char_count,
            "chunk_count": row.chunk_count,
        },
        "provider": row.provider_kind,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "operation_ids": list(row.operation_ids),
        "usage": {"input_tokens": row.input_tokens, "output_tokens": row.output_tokens},
        "created_at": iso(row.created_at),
    }


@lru_cache
def get_summary_service() -> SummaryService:
    return SummaryService(get_session_factory(), get_extraction_service(), get_ai_orchestrator())
