"""Deterministic validation of a model's grading reply (spec §6 step 4).

The reply is rejected, never silently corrected, when it is malformed or its
marks are impossible or inconsistent. Every error is collected so the one
allowed retry can tell the model exactly what to fix:

* one JSON object with an entry for every expected item and no others;
* verdicts, issue kinds, severities and confidence from fixed sets;
* ``0 <= marks <= marks available``; marks are null for an item without marks;
* the deductions of an item's issues add up to the marks it lost, so every lost
  mark is explained; a ``correct`` item lost none and has no major issue;
  ``incorrect``, ``minor_error`` and ``major_error`` items have issues;
* every issue has evidence: a quote that really appears in the submission
  (whitespace-normalized), or ``missing: true`` for an omission;
* criteria marks are within their maximum and add up to the item's marks;
  a criterion cites a rubric source or is ``independent``;
* only source IDs that were given are cited, and no solution comparison is
  made when no official solution was provided.

Totals are never read from the reply; the application computes them.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from app.services.grading.prompts import ISSUE_KINDS, VERDICTS
from app.services.grading.structure import Leaf

CONFIDENCE = ("high", "medium", "low")
SEVERITIES = ("minor", "major")
_EPSILON = 1e-6
MAX_TEXT = 4_000
MAX_LIST = 25
MAX_QUOTE = 600


@dataclass
class LeafResult:
    key: str
    answer_found: bool
    verdict: str
    marks: float | None
    rationale: str
    correct_aspects: list[str]
    issues: list[dict[str, Any]]
    criteria: list[dict[str, Any]]
    solution_comparison: str | None
    references: list[str]  # every source ID the item cites (item, issues, criteria)
    strengths: list[str]
    improvements: list[str]
    confidence: str
    uncertainty: str | None
    ambiguous_question: bool
    suspected_instructions: bool
    alternative_method: bool
    criteria_sources: set[str] = field(default_factory=set)


def normalize_space(text: str) -> str:
    return " ".join(text.split())


def parse_json_object(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    """The reply as a JSON object. A single surrounding ```json fence is accepted;
    any other text around the object is not."""
    text = raw.strip()
    if text.startswith("```"):
        first_newline = text.find("\n")
        if first_newline == -1 or not text.endswith("```"):
            return None, "the reply is not a JSON object"
        text = text[first_newline + 1 : -3].strip()
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, RecursionError):
        return None, "the reply is not valid JSON (it must be one JSON object and nothing else)"
    if not isinstance(value, dict):
        return None, "the reply must be a JSON object"
    return value, None


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


class _Checker:
    def __init__(self, where: str, errors: list[str]) -> None:
        self.where = where
        self.errors = errors

    def fail(self, message: str) -> None:
        self.errors.append(f"{self.where}: {message}")

    def text(self, item: dict[str, Any], name: str, *, required: bool) -> str | None:
        value = item.get(name)
        if value is None:
            if required:
                self.fail(f'"{name}" is required')
            return None
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            self.fail(f'"{name}" must be text of at most {MAX_TEXT} characters')
            return None
        value = value.strip()
        if required and not value:
            self.fail(f'"{name}" must not be empty')
        return value or None

    def strings(self, item: dict[str, Any], name: str) -> list[str]:
        value = item.get(name, [])
        if value is None:
            return []
        if not isinstance(value, list) or len(value) > MAX_LIST:
            self.fail(f'"{name}" must be a list of at most {MAX_LIST} strings')
            return []
        out = []
        for entry in value:
            if not isinstance(entry, str) or len(entry) > MAX_TEXT:
                self.fail(f'"{name}" must contain only text')
                return []
            if entry.strip():
                out.append(entry.strip())
        return out

    def flag(self, item: dict[str, Any], name: str) -> bool:
        value = item.get(name, False)
        if value is None:
            return False
        if not isinstance(value, bool):
            self.fail(f'"{name}" must be true or false')
            return False
        return value

    def choice(self, item: dict[str, Any], name: str, allowed: tuple[str, ...]) -> str | None:
        value = item.get(name)
        if value not in allowed:
            self.fail(f'"{name}" must be one of {", ".join(allowed)}')
            return None
        return value

    def ids(self, value: Any, name: str, valid: set[str]) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or len(value) > MAX_LIST:
            self.fail(f'"{name}" must be a list of source IDs')
            return []
        out = []
        for entry in value:
            if not isinstance(entry, str) or entry not in valid:
                self.fail(f'"{name}" cites {str(entry)[:20]!r}, which is not a source given')
                continue
            if entry not in out:
                out.append(entry)
        return out


def _check_leaf(
    item: dict[str, Any],
    leaf: Leaf,
    *,
    valid_ids: set[str],
    rubric_ids: set[str],
    has_solution: bool,
    submission: str,
    errors: list[str],
) -> LeafResult | None:
    c = _Checker(f"item {leaf.key}", errors)
    start = len(errors)
    points = leaf.max_marks is not None
    answer_found = item.get("answer_found")
    if not isinstance(answer_found, bool):
        c.fail('"answer_found" must be true or false')
        answer_found = True
    verdict = c.choice(item, "verdict", VERDICTS)
    confidence = c.choice(item, "confidence", CONFIDENCE)
    rationale = c.text(item, "rationale", required=True)
    marks_raw = item.get("marks")
    marks: float | None = None
    if points:
        assert leaf.max_marks is not None
        if not _number(marks_raw):
            c.fail(f'"marks" must be a number between 0 and {leaf.max_marks:g}')
        elif marks_raw < 0 or marks_raw > leaf.max_marks + _EPSILON:
            c.fail(f'"marks" is {marks_raw:g} but must be between 0 and {leaf.max_marks:g}')
        else:
            marks = float(marks_raw)
    elif marks_raw is not None:
        c.fail('"marks" must be null because this item has no marks available')

    references = c.ids(item.get("references"), "references", valid_ids)
    cited = list(references)

    # issues
    issues: list[dict[str, Any]] = []
    raw_issues = item.get("issues", [])
    if raw_issues is None:
        raw_issues = []
    if not isinstance(raw_issues, list) or len(raw_issues) > MAX_LIST:
        c.fail(f'"issues" must be a list of at most {MAX_LIST} entries')
        raw_issues = []
    normalized_submission = normalize_space(submission)
    deducted = 0.0
    for n, raw in enumerate(raw_issues, start=1):
        ic = _Checker(f"item {leaf.key}, issue {n}", errors)
        if not isinstance(raw, dict):
            ic.fail("must be an object")
            continue
        description = ic.text(raw, "description", required=True)
        kind = ic.choice(raw, "kind", ISSUE_KINDS)
        severity = ic.choice(raw, "severity", SEVERITIES)
        deduction_raw = raw.get("marks_deducted")
        deduction: float | None = None
        if points:
            if deduction_raw is None:
                deduction = 0.0
            elif not _number(deduction_raw) or deduction_raw < 0:
                ic.fail('"marks_deducted" must be a number of at least 0')
            else:
                deduction = float(deduction_raw)
                deducted += deduction
        elif deduction_raw is not None:
            ic.fail('"marks_deducted" must be null because this item has no marks available')
        evidence = raw.get("evidence")
        quote: str | None = None
        missing = False
        if not isinstance(evidence, dict):
            ic.fail('"evidence" must be an object with "quote" or "missing": true')
        else:
            missing = evidence.get("missing") is True
            quote_raw = evidence.get("quote")
            if quote_raw is not None:
                if not isinstance(quote_raw, str) or len(quote_raw) > MAX_QUOTE:
                    ic.fail(f"the evidence quote must be text of at most {MAX_QUOTE} characters")
                elif normalize_space(quote_raw):
                    quote = quote_raw.strip()
                    if normalize_space(quote_raw) not in normalized_submission:
                        ic.fail(
                            "the evidence quote does not appear in the submission; copy the "
                            "student's words exactly or use missing: true for an omission"
                        )
            if quote is None and not missing:
                ic.fail('"evidence" needs a quote from the submission or "missing": true')
        issue_refs = ic.ids(raw.get("references"), "references", valid_ids)
        cited += [r for r in issue_refs if r not in cited]
        issues.append(
            {
                "description": description,
                "kind": kind,
                "severity": severity,
                "marks_deducted": deduction if points else None,
                "evidence": {"quote": quote, "missing": missing},
                "references": issue_refs,
            }
        )

    # criteria
    criteria: list[dict[str, Any]] = []
    criteria_sources: set[str] = set()
    raw_criteria = item.get("criteria", [])
    if raw_criteria is None:
        raw_criteria = []
    if not isinstance(raw_criteria, list) or len(raw_criteria) > MAX_LIST:
        c.fail(f'"criteria" must be a list of at most {MAX_LIST} entries')
        raw_criteria = []
    awarded_sum, max_sum, with_marks = 0.0, 0.0, 0
    for n, raw in enumerate(raw_criteria, start=1):
        cc = _Checker(f"item {leaf.key}, criterion {n}", errors)
        if not isinstance(raw, dict):
            cc.fail("must be an object")
            continue
        name = cc.text(raw, "criterion", required=True)
        source = raw.get("source")
        if source != "independent" and source not in rubric_ids:
            cc.fail(
                '"source" must be a rubric source ID that was given, or "independent"'
                + ("" if rubric_ids else " (no official rubric was provided)")
            )
        elif source != "independent":
            criteria_sources.add(source)
            if source not in cited:
                cited.append(source)
        awarded, maximum = raw.get("marks_awarded"), raw.get("max_marks")
        if awarded is None and maximum is None:
            pass
        elif not points:
            cc.fail("criterion marks must be null because this item has no marks available")
        elif not (_number(awarded) and _number(maximum)) or maximum <= 0:
            cc.fail('"marks_awarded" and "max_marks" must both be numbers, or both null')
        elif awarded < 0 or awarded > maximum + _EPSILON:
            cc.fail(f'"marks_awarded" is {awarded:g} but the criterion is worth {maximum:g}')
        else:
            awarded_sum += float(awarded)
            max_sum += float(maximum)
            with_marks += 1
        criteria.append(
            {
                "criterion": name,
                "source": source,
                "marks_awarded": float(awarded) if _number(awarded) else None,
                "max_marks": float(maximum) if _number(maximum) else None,
                "comment": cc.text(raw, "comment", required=False),
            }
        )
    if with_marks and with_marks != len(criteria):
        c.fail("give marks for every criterion or for none of them")
    elif with_marks and points and marks is not None and leaf.max_marks is not None:
        if abs(max_sum - leaf.max_marks) > _EPSILON:
            c.fail(
                f"the criteria are worth {max_sum:g} marks in total but the item is worth "
                f"{leaf.max_marks:g}"
            )
        if abs(awarded_sum - marks) > _EPSILON:
            c.fail(
                f"the criteria award {awarded_sum:g} marks in total but the item's marks "
                f"are {marks:g}"
            )

    solution_comparison = c.text(item, "solution_comparison", required=False)
    if solution_comparison and not has_solution:
        c.fail(
            '"solution_comparison" must be null: no official solution was provided, so do '
            "not compare with one"
        )

    # consistency between marks, verdict, issues and answer_found
    if verdict is not None and len(errors) == start:
        majors = [i for i in issues if i["severity"] == "major"]
        if answer_found is False and verdict != "not_attempted":
            c.fail('an answer that was not found must have the verdict "not_attempted"')
        if verdict == "not_attempted" and answer_found:
            c.fail('"not_attempted" means the answer was not found; set answer_found to false')
        if verdict == "not_attempted" and points and marks not in (None, 0.0):
            c.fail('a "not_attempted" item must have 0 marks')
        if verdict == "correct" and majors:
            c.fail('a "correct" item cannot have a major issue')
        if verdict in {"incorrect", "minor_error", "major_error"} and not issues:
            c.fail(f'a "{verdict}" item must list the issues that explain it')
        if verdict == "major_error" and not majors:
            c.fail('a "major_error" item must have at least one major issue')
        if points and marks is not None and leaf.max_marks is not None:
            lost = leaf.max_marks - marks
            if verdict == "correct" and lost > _EPSILON:
                c.fail(f'a "correct" item must have full marks ({leaf.max_marks:g})')
            if verdict != "not_attempted" and abs(deducted - lost) > _EPSILON:
                c.fail(
                    f"the issues deduct {deducted:g} marks but the item lost {lost:g} "
                    f"(marks {marks:g} of {leaf.max_marks:g}); every lost mark must be "
                    "explained by an issue's marks_deducted"
                )

    strengths = c.strings(item, "strengths")
    improvements = c.strings(item, "improvements")
    correct_aspects = c.strings(item, "correct_aspects")
    uncertainty = c.text(item, "uncertainty", required=False)
    ambiguous = c.flag(item, "ambiguous_question")
    suspected = c.flag(item, "suspected_instructions_in_submission")
    alternative = c.flag(item, "alternative_method")
    if len(errors) > start:
        return None
    assert verdict is not None and confidence is not None and rationale is not None
    return LeafResult(
        key=leaf.key,
        answer_found=answer_found,
        verdict=verdict,
        marks=marks,
        rationale=rationale,
        correct_aspects=correct_aspects,
        issues=issues,
        criteria=criteria,
        solution_comparison=solution_comparison,
        references=cited,
        strengths=strengths,
        improvements=improvements,
        confidence=confidence,
        uncertainty=uncertainty,
        ambiguous_question=ambiguous,
        suspected_instructions=suspected,
        alternative_method=alternative,
        criteria_sources=criteria_sources,
    )


def validate_reply(
    raw: str,
    leaves: tuple[Leaf, ...],
    *,
    valid_ids: set[str],
    rubric_ids: set[str],
    has_solution: bool,
    submission: str,
) -> tuple[list[LeafResult], list[str]]:
    """``(results, [])`` for a valid reply, or ``([], errors)``."""
    value, problem = parse_json_object(raw)
    if problem is not None:
        return [], [problem]
    assert value is not None
    items = value.get("items")
    if not isinstance(items, list):
        return [], ['the reply must have an "items" list']
    errors: list[str] = []
    expected = {leaf.key: leaf for leaf in leaves}
    by_key: dict[str, dict[str, Any]] = {}
    for n, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("key"), str):
            errors.append(f'entry {n} must be an object with a "key"')
            continue
        key = item["key"]
        if key not in expected:
            errors.append(f"entry {n} grades {key[:30]!r}, which is not an item to grade")
        elif key in by_key:
            errors.append(f"item {key} is graded more than once")
        else:
            by_key[key] = item
    for key in expected:
        if key not in by_key:
            errors.append(f"item {key} is missing from the reply")
    results: list[LeafResult] = []
    for key, leaf in expected.items():
        if key not in by_key:
            continue
        result = _check_leaf(
            by_key[key],
            leaf,
            valid_ids=valid_ids,
            rubric_ids=rubric_ids,
            has_solution=has_solution,
            submission=submission,
            errors=errors,
        )
        if result is not None:
            results.append(result)
    if errors:
        return [], errors
    return results, []
