"""Resource ordering preserving verified source sequence with natural-sort fallback."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Protocol, TypeVar

VERIFIED_SEQUENCE_SOURCES = frozenset({"user", "nav", "page_links"})
_ASCII_DIGITS = re.compile(r"([0-9]+)")


class OrderedSyllabusRef(Protocol):
    id: str
    provider_uid: str
    sequence_number: int | None


class OrderableResource(Protocol):
    category: str
    title: str
    syllabus_item_id: str | None
    sequence_number: int | None
    sequence_source: str | None
    source_metadata: dict[str, Any] | None


def natural_title_key(title: str) -> tuple[tuple[int, int | str], ...]:
    """Build a type-safe natural-sort key that preserves text-prefix grouping.

    ASCII digit runs compare numerically only when preceding text matches, so
    comparable series (for example ``Lecture 2``, ``Lecture 10``, ``Lecture 19``,
    ``Lecture 100``) order numerically while unrelated series stay grouped by
    prefix rather than being globally ranked by number.
    """
    normalized = " ".join(title.split()).casefold()
    parts: list[tuple[int, int | str]] = []
    for token in _ASCII_DIGITS.split(normalized):
        if not token:
            continue
        if token.isascii() and token.isdigit():
            parts.append((0, int(token)))
        else:
            parts.append((1, token))
    return tuple(parts)


T = TypeVar("T", bound=OrderableResource)


def sort_resources(
    resources: Iterable[T],
    syllabus_items: Iterable[OrderedSyllabusRef] = (),
) -> list[T]:
    """Return resources ordered by category, syllabus page, source order, then title.

    Python's ``sorted`` is stable, so ties retain the caller's input order.
    """
    seq_by_id: dict[str, tuple[int | None, str]] = {}
    seq_by_uid: dict[str, int | None] = {}
    for item in syllabus_items:
        seq_by_id[item.id] = (item.sequence_number, item.provider_uid)
        seq_by_uid[item.provider_uid] = item.sequence_number

    def key(res: T) -> tuple[Any, ...]:
        page_bucket: tuple[int, int, str] = (1, 0, "")
        if res.syllabus_item_id and res.syllabus_item_id in seq_by_id:
            page_seq, page_uid = seq_by_id[res.syllabus_item_id]
            if page_seq is not None:
                page_bucket = (0, page_seq, page_uid)
        else:
            fallback_uid = (res.source_metadata or {}).get("sequence_page_uid")
            if isinstance(fallback_uid, str) and fallback_uid in seq_by_uid:
                page_seq = seq_by_uid[fallback_uid]
                if page_seq is not None:
                    page_bucket = (0, page_seq, fallback_uid)

        if res.sequence_number is not None and res.sequence_source in VERIFIED_SEQUENCE_SOURCES:
            order_bucket = (0, res.sequence_number)
            title_bucket: tuple[tuple[int, int | str], ...] = ()
        else:
            order_bucket = (1, 0)
            title_bucket = natural_title_key(res.title)

        return (res.category, page_bucket, order_bucket, title_bucket)

    return sorted(resources, key=key)
