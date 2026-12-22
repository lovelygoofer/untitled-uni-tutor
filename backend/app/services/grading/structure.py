"""The question structure an evaluation grades against (spec §3, decision G7).

The structure is confirmed by the user: it is sent with the evaluation request
(or reused from the evaluation being reassessed), never guessed by the model.
It is validated here before anything is sent to a provider:

* keys are unique and use a small character set;
* a question either has parts or is graded itself;
* marks are given for every part of a question or for none of them, and a
  question's marks equal the sum of its parts' marks.

A question without marks is graded with a verdict only, so no numeric score is
invented. A total score exists only when every question has marks.

With no structure, the whole submission is graded as one item (``whole``), and
the evaluation is provisional with reason ``no_question_structure``.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from app.core.errors import AppError

MAX_QUESTIONS = 30
MAX_PARTS = 26
MAX_PROMPT_CHARS = 4000
MAX_ITEM_MARKS = 1000.0
WHOLE_KEY = "whole"
_KEY_RE = re.compile(r"^[A-Za-z0-9()\-_' ]{1,20}$")
_EPSILON = 1e-6


@dataclass(frozen=True)
class Leaf:
    """One gradable unit: a part, or a question without parts."""

    key: str  # "2" or "2.b"
    question_key: str
    part_key: str | None
    prompt: str | None
    max_marks: float | None


@dataclass(frozen=True)
class Question:
    key: str
    prompt: str | None
    max_marks: float | None
    leaves: tuple[Leaf, ...]
    has_parts: bool

    @property
    def marks_known(self) -> bool:
        return self.max_marks is not None


@dataclass(frozen=True)
class Structure:
    questions: tuple[Question, ...]
    source: str  # user / previous_evaluation / none

    @property
    def is_whole(self) -> bool:
        return self.source == "none"

    @property
    def max_total(self) -> float | None:
        if not self.questions or any(q.max_marks is None for q in self.questions):
            return None
        return sum(q.max_marks or 0.0 for q in self.questions)

    def snapshot(self) -> list[dict[str, Any]]:
        """The structure as stored on the evaluation (and reusable by a reassessment)."""
        return [
            {
                "key": q.key,
                "prompt": q.prompt,
                "max_marks": q.max_marks,
                "parts": [
                    {"key": leaf.part_key, "prompt": leaf.prompt, "max_marks": leaf.max_marks}
                    for leaf in q.leaves
                ]
                if q.has_parts
                else [],
            }
            for q in self.questions
        ]


def whole_submission() -> Structure:
    leaf = Leaf(WHOLE_KEY, WHOLE_KEY, None, None, None)
    return Structure((Question(WHOLE_KEY, None, None, (leaf,), False),), source="none")


def _invalid(errors: list[str]) -> AppError:
    return AppError(
        "The question structure cannot be used for grading: " + "; ".join(errors[:5]),
        code="invalid_structure",
        status_code=422,
        details={"errors": errors[:50]},
    )


def _key(value: Any, where: str, errors: list[str]) -> str:
    if not isinstance(value, str) or not _KEY_RE.match(value.strip() or "?"):
        errors.append(f"{where}: a key must be 1–20 letters, digits, spaces or ( ) - _ ' (no dots)")
        return str(value)
    return value.strip()


def _prompt(value: Any, where: str, errors: list[str]) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > MAX_PROMPT_CHARS:
        errors.append(f"{where}: the prompt must be text of at most {MAX_PROMPT_CHARS} characters")
        return None
    return value.strip() or None


def _marks(value: Any, where: str, errors: list[str]) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value <= 0
        or value > MAX_ITEM_MARKS
    ):
        errors.append(f"{where}: marks must be a number above 0 and at most {MAX_ITEM_MARKS:g}")
        return None
    return float(value)


def parse_structure(raw: list[dict[str, Any]], *, source: str) -> Structure:
    """Validate a structure from a request or a stored snapshot. Raises
    ``AppError(invalid_structure)`` listing every problem found."""
    errors: list[str] = []
    if not raw:
        raise _invalid(["give at least one question"])
    if len(raw) > MAX_QUESTIONS:
        raise _invalid([f"at most {MAX_QUESTIONS} questions can be graded at once"])
    questions: list[Question] = []
    seen: set[str] = set()
    for q_index, q in enumerate(raw, start=1):
        where = f"question {q_index}"
        q_key = _key(q.get("key"), where, errors)
        if q_key.lower() in seen:
            errors.append(f"{where}: the key {q_key!r} is used twice")
        seen.add(q_key.lower())
        if q_key.lower() == WHOLE_KEY:
            errors.append(f"{where}: the key {WHOLE_KEY!r} is reserved")
        q_prompt = _prompt(q.get("prompt"), where, errors)
        q_marks = _marks(q.get("max_marks"), where, errors)
        parts = q.get("parts") or []
        if len(parts) > MAX_PARTS:
            errors.append(f"{where}: at most {MAX_PARTS} parts per question")
            parts = parts[:MAX_PARTS]
        if not parts:
            leaf = Leaf(q_key, q_key, None, q_prompt, q_marks)
            questions.append(Question(q_key, q_prompt, q_marks, (leaf,), False))
            continue
        leaves: list[Leaf] = []
        part_seen: set[str] = set()
        for p_index, p in enumerate(parts, start=1):
            p_where = f"{where}, part {p_index}"
            p_key = _key(p.get("key"), p_where, errors)
            if p_key.lower() in part_seen:
                errors.append(f"{p_where}: the key {p_key!r} is used twice in this question")
            part_seen.add(p_key.lower())
            if p.get("parts"):
                errors.append(f"{p_where}: parts cannot have their own parts (two levels only)")
            leaves.append(
                Leaf(
                    f"{q_key}.{p_key}",
                    q_key,
                    p_key,
                    _prompt(p.get("prompt"), p_where, errors),
                    _marks(p.get("max_marks"), p_where, errors),
                )
            )
        with_marks = [leaf for leaf in leaves if leaf.max_marks is not None]
        if with_marks and len(with_marks) != len(leaves):
            errors.append(f"{where}: give marks for every part or for none of them")
            q_total = None
        elif with_marks:
            q_total = sum(leaf.max_marks or 0.0 for leaf in leaves)
            if q_marks is not None and abs(q_marks - q_total) > _EPSILON:
                errors.append(
                    f"{where}: the question is worth {q_marks:g} marks but its parts add up "
                    f"to {q_total:g}"
                )
        else:
            q_total = None
            if q_marks is not None:
                errors.append(
                    f"{where}: the question has marks but its parts do not; give each "
                    "part's marks so partial credit is not guessed"
                )
        questions.append(Question(q_key, q_prompt, q_total, tuple(leaves), True))
    if errors:
        raise _invalid(errors)
    return Structure(tuple(questions), source=source)
