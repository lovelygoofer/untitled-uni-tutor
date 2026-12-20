"""Finding OCW course editions by URL, course number or title (§4).

OCW has no search API we may use, so candidates come from the public sitemap index
(cached for 24 hours) and each candidate's ``data.json`` (also cached), fetched
politely through :class:`SafeFetcher`. Nothing is written to the database here.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from app.services.net.safe_http import FetchError, SafeFetcher
from app.services.providers.base import EditionCandidate
from app.services.providers.ocw.classify import (
    html_to_text,
    parse_instructors,
    string_list,
)

OCW_BASE = "https://ocw.mit.edu"
SITEMAP_INDEX_URL = f"{OCW_BASE}/sitemap.xml"
CACHE_TTL_SECONDS = 24 * 3600
MAX_NUMBER_CANDIDATES = 15
MAX_TITLE_CANDIDATES = 10
SITEMAP_MAX_BYTES = 8 * 1024 * 1024
COURSE_JSON_MAX_BYTES = 4 * 1024 * 1024

_COURSE_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?ocw\.mit\.edu/courses/([a-z0-9][a-z0-9.\-]*?)(?:/.*)?$",
    re.IGNORECASE,
)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9\-]*[a-z0-9]$")
_NUMBER = re.compile(
    r"^(?:(res|cms|sts|wgs|ids|esd|hst|mas|cc|ec|sp|ocw|pe)[\s.\-])?"
    r"(\d{1,2}[a-z]?|[a-z]{2,4})[\s.\-](\d{1,4}[a-z]{0,3})$",
    re.IGNORECASE,
)
_YEAR = re.compile(r"-(\d{4})$")
_STOPWORDS = {"the", "and", "of", "to", "in", "for", "a", "an", "with", "on", "mit", "ocw"}


class CourseNotFound(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class JsonFileCache:
    """Small on-disk cache for public OCW metadata under ``data/cache/ocw``."""

    def __init__(self, root: Path, ttl: float = CACHE_TTL_SECONDS) -> None:
        self.root = root
        self.ttl = ttl
        self._lock = threading.Lock()

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:32]
        return self.root / f"{digest}.json"

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        try:
            if time.time() - path.stat().st_mtime > self.ttl:
                return None
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, key: str, value: Any) -> None:
        path = self._path(key)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(value), "utf-8")
            tmp.replace(path)


def normalize_course_number(query: str) -> str | None:
    """``18.01SC`` / ``18-01sc`` / ``18 01`` → slug prefix ``18-01sc``; else ``None``."""
    match = _NUMBER.match(query.strip())
    if not match:
        return None
    prefix, dept, num = match.groups()
    parts = [p.lower() for p in (prefix, dept, num) if p]
    return "-".join(parts)


def slug_from_url(text: str) -> str | None:
    match = _COURSE_URL.match(text.strip())
    if not match:
        return None
    slug = match.group(1).lower().rstrip(".")
    return slug if _SLUG.match(slug) else None


def course_url(slug: str) -> str:
    return f"{OCW_BASE}/courses/{slug}/"


def _number_key(number: str) -> str:
    return re.sub(r"[\s.\-]+", "-", number.strip().lower())


class OcwDiscovery:
    def __init__(self, fetcher: SafeFetcher, cache_dir: Path) -> None:
        self.fetcher = fetcher
        self.cache = JsonFileCache(cache_dir / "ocw" / "meta")

    # -- sources -------------------------------------------------------------------

    def course_slugs(self) -> list[str]:
        cached = self.cache.get("sitemap-index")
        if isinstance(cached, list):
            return cached
        raw = self.fetcher.get(SITEMAP_INDEX_URL, max_bytes=SITEMAP_MAX_BYTES).content
        slugs = parse_sitemap_index(raw)
        self.cache.put("sitemap-index", slugs)
        return slugs

    def course_json(self, slug: str) -> dict[str, Any]:
        key = f"course:{slug}"
        cached = self.cache.get(key)
        if isinstance(cached, dict):
            return cached
        try:
            data = self.fetcher.get_json(
                f"{course_url(slug)}data.json", max_bytes=COURSE_JSON_MAX_BYTES
            )
        except FetchError as exc:
            if exc.unavailable:
                raise CourseNotFound(f"No OCW course was found at {course_url(slug)}.") from exc
            raise
        if not isinstance(data, dict) or not data.get("site_uid"):
            raise CourseNotFound(f"{course_url(slug)} does not look like an OCW course.")
        self.cache.put(key, data)
        return data

    # -- public API -----------------------------------------------------------------

    def resolve(self, url_or_slug: str) -> EditionCandidate:
        slug = slug_from_url(url_or_slug)
        if slug is None and _SLUG.match(url_or_slug.strip().lower()):
            slug = url_or_slug.strip().lower()
        if slug is None:
            raise CourseNotFound(
                "Enter an OCW course address such as https://ocw.mit.edu/courses/<course>/."
            )
        return candidate_from_json(slug, self.course_json(slug), match="url")

    def search(self, query: str) -> list[EditionCandidate]:
        query = query.strip()
        if not query:
            return []
        if slug_from_url(query):
            return [self.resolve(query)]
        number = normalize_course_number(query)
        if number:
            return self._search_number(number)
        return self._search_title(query)

    def _search_number(self, prefix: str) -> list[EditionCandidate]:
        pattern = re.compile(rf"^{re.escape(prefix)}(?:-|[a-z]+-)")
        slugs = [s for s in self.course_slugs() if pattern.match(s)]
        # Exact number first (``18-01-…``), then variants (``18-01sc-…``); newest first.
        slugs.sort(key=lambda s: (not s.startswith(prefix + "-"), -_year(s), s))
        candidates = []
        for slug in slugs[:MAX_NUMBER_CANDIDATES]:
            try:
                data = self.course_json(slug)
            except CourseNotFound:
                continue
            numbers = [_number_key(str(data.get("primary_course_number", "")))]
            extra = str(data.get("extra_course_numbers") or "").split(",")
            numbers += [_number_key(n) for n in extra if n.strip()]
            match = "exact" if prefix in numbers else "related"
            candidates.append(candidate_from_json(slug, data, match=match))
        candidates.sort(key=lambda c: (c.match != "exact", -int(c.year or 0)))
        _annotate_shared_numbers(candidates)
        return candidates

    def _search_title(self, query: str) -> list[EditionCandidate]:
        tokens = [
            t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1 and t not in _STOPWORDS
        ]
        if not tokens:
            return []
        scored = []
        for slug in self.course_slugs():
            words = set(slug.split("-"))
            score = sum(1 for t in tokens if t in words)
            if score:
                scored.append((score, _year(slug), slug))
        if not scored:
            return []
        best = max(s for s, _, _ in scored)
        threshold = max(1, (len(tokens) + 1) // 2) if best >= 2 else 1
        scored = [x for x in scored if x[0] >= min(best, threshold)]
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        candidates = []
        for _score, _y, slug in scored[:MAX_TITLE_CANDIDATES]:
            try:
                candidates.append(candidate_from_json(slug, self.course_json(slug), match="title"))
            except CourseNotFound:
                continue
        _annotate_shared_numbers(candidates)
        return candidates


def _year(slug: str) -> int:
    match = _YEAR.search(slug)
    return int(match.group(1)) if match else 0


def _annotate_shared_numbers(candidates: list[EditionCandidate]) -> None:
    counts: dict[str, int] = {}
    for c in candidates:
        counts[c.course_number] = counts.get(c.course_number, 0) + 1
    for c in candidates:
        n = counts[c.course_number]
        notes = []
        if n > 1:
            notes.append(
                f"{n} editions share course number {c.course_number}; check term and year."
            )
        if c.match == "related":
            notes.append("Related course: the number differs from your search.")
        c.note = " ".join(notes) or None


def parse_sitemap_index(raw: bytes) -> list[str]:
    """Course slugs listed in the OCW sitemap index."""
    if b"<!DOCTYPE" in raw[:2048].upper() or b"<!ENTITY" in raw[:4096].upper():
        raise FetchError("invalid_sitemap", "The sitemap contains a DTD.", url=SITEMAP_INDEX_URL)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FetchError(
            "invalid_sitemap", "The sitemap is not valid XML.", url=SITEMAP_INDEX_URL
        ) from exc
    slugs: list[str] = []
    for loc in root.iter():
        if not loc.tag.endswith("loc") or not loc.text:
            continue
        slug = slug_from_url(loc.text.strip())
        if slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def candidate_from_json(slug: str, data: dict[str, Any], *, match: str) -> EditionCandidate:
    level = data.get("level")
    level_text = ", ".join(string_list(level)) if level else None
    extra = [n.strip() for n in str(data.get("extra_course_numbers") or "").split(",") if n.strip()]
    description = data.get("course_description") or html_to_text(
        data.get("course_description_html")
    )
    return EditionCandidate(
        provider="ocw",
        provider_course_uid=str(data["site_uid"]),
        course_number=str(data.get("primary_course_number") or slug.split("-")[0]),
        title=str(data.get("course_title") or slug),
        term=data.get("term") or None,
        year=str(data.get("year")) if data.get("year") else None,
        level=level_text or None,
        instructors=parse_instructors(data.get("instructors")),
        resource_types=string_list(data.get("learning_resource_types")),
        download_available=not bool(data.get("hide_download")),
        source_url=course_url(slug),
        match=match,
        extra_course_numbers=extra,
        description=(description or "")[:1200] or None,
        license_url=data.get("license") or None,
    )
