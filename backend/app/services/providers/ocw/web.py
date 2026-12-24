"""Web mode (D9): read a course from its public OCW pages, one request per second.

The course ``sitemap.xml`` lists every page and resource. The ``/download/`` page gives
the navigation order and the learning-resource-type groups. Each page's and
resource's ``data.json`` gives its metadata and licence.

A full pass over a large course is slow (18.01SC lists about 2,400 URLs, ~40 minutes
at one request per second). By default we therefore fetch metadata for every page and
for every resource that the course links to (its download page and page bodies). Other
resources, mostly video caption, transcript and thumbnail files, are kept in the
inventory as links with unknown rights, unless the course is small or the user asks for
a full scan. Fetched metadata is cached for 24 hours, so a retry or resume is fast.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.services.net.safe_http import FetchError
from app.services.providers.base import (
    ParsedCourse,
    ParsedPage,
    ParsedResource,
    ProgressSink,
)
from app.services.providers.ocw.classify import (
    CATEGORY_BY_LRT,
    attribution,
    category_for,
    classify_rights,
    html_to_blocks,
    html_to_text,
    kind_for,
    pair_assignments,
    parse_instructors,
    parse_python_literal,
    string_list,
)
from app.services.providers.ocw.discovery import (
    OCW_BASE,
    CourseNotFound,
    OcwDiscovery,
    course_url,
    parse_sitemap_index,  # noqa: F401  (re-exported for tests)
)

PAGE_JSON_MAX_BYTES = 4 * 1024 * 1024
HTML_MAX_BYTES = 8 * 1024 * 1024
FULL_SCAN_THRESHOLD = 400  # fetch every resource's metadata for courses this small
MAX_CONSECUTIVE_FAILURES = 8

_LRT_NAMES = {k for k in CATEGORY_BY_LRT}


def _natural_key(text: str) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


class OcwWebImporter:
    def __init__(self, discovery: OcwDiscovery) -> None:
        self.discovery = discovery
        self.fetcher = discovery.fetcher
        self.cache = discovery.cache

    def _json(self, url: str) -> Any:
        cached = self.cache.get(f"json:{url}")
        if cached is not None:
            return cached
        data = self.fetcher.get_json(url, max_bytes=PAGE_JSON_MAX_BYTES)
        self.cache.put(f"json:{url}", data)
        return data

    def _text(self, url: str) -> bytes:
        cached = self.cache.get(f"text:{url}")
        if isinstance(cached, str):
            return cached.encode("utf-8")
        raw = self.fetcher.get(url, max_bytes=HTML_MAX_BYTES).content
        self.cache.put(f"text:{url}", raw.decode("utf-8", "replace"))
        return raw

    def acquire(self, slug: str, sink: ProgressSink, *, full_scan: bool = False) -> ParsedCourse:
        base = course_url(slug)
        sink.report("metadata", 0, 3)
        course = self.discovery.course_json(slug)
        sink.check()

        sitemap_raw = self._text(base + "sitemap.xml")
        page_paths, resource_names = parse_course_sitemap(sitemap_raw, slug)
        sink.report("metadata", 1, 3)
        sink.check()

        warnings: list[str] = []
        try:
            nav_order, download_listing = parse_download_page(self._text(base + "download/"), slug)
        except FetchError as exc:
            nav_order, download_listing = [], {}
            warnings.append(f"The course download page could not be read ({exc.code}).")
        sink.report("metadata", 2, 3)

        # Pages → syllabus.
        pages: list[ParsedPage] = []
        page_link_order: dict[str, list[str]] = {}
        page_resource_order: dict[str, list[str]] = {}
        referenced: set[str] = set(download_listing)
        failures = 0
        for i, path in enumerate(page_paths):
            sink.check()
            sink.report("pages", i, len(page_paths))
            url = f"{base}pages/{path}/" if path else base
            try:
                data = self._json(url + "data.json")
                failures = 0
            except FetchError as exc:
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise
                warnings.append(f"Page {url} could not be read ({exc.code}).")
                continue
            if not isinstance(data, dict):
                warnings.append(f"Page {url} has unexpected metadata.")
                continue
            page = page_from_json(data, url, path)
            if page is None:
                warnings.append(f"Page {url} has no identifier; skipped.")
                continue
            content = data.get("content")
            referenced.update(resource_links(content, slug))
            page_link_order[page.uid] = ordered_page_links(content, slug)
            page_resource_order[page.uid] = ordered_resource_links(content, slug)
            pages.append(page)
        sink.report("pages", len(page_paths), len(page_paths))
        order_pages(pages, nav_order, page_link_order)

        # Resources.
        fetch_all = full_scan or len(resource_names) <= FULL_SCAN_THRESHOLD
        to_fetch = [n for n in resource_names if fetch_all or n in referenced]
        if not fetch_all:
            skipped = len(resource_names) - len(to_fetch)
            if skipped:
                warnings.append(
                    f"{skipped} resources that no page links to (mostly video captions, "
                    "transcripts and thumbnails) were listed without fetching their details; "
                    "they stay as links. Run a full scan to fetch them."
                )
        course_license = course.get("license") or None
        instructors = parse_instructors(course.get("instructors"))
        number = str(course.get("primary_course_number") or slug)
        title = str(course.get("course_title") or slug)
        term = course.get("term") or None
        year = str(course.get("year")) if course.get("year") else None
        hide_download = bool(course.get("hide_download"))
        course_rights, course_license_name = classify_rights(course_license)

        resources: list[ParsedResource] = []
        fetch_set = set(to_fetch)
        failures = 0
        for name in resource_names:
            url = f"{base}resources/{name}/"
            if name not in fetch_set:
                resources.append(unfetched_resource(name, url, download_listing.get(name)))
                continue
            sink.check()
            sink.report("resources", len(resources), len(resource_names))
            try:
                data = self._json(url + "data.json")
                failures = 0
            except FetchError as exc:
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise
                res = unfetched_resource(name, url, download_listing.get(name))
                res.metadata["fetch_error"] = exc.code
                resources.append(res)
                continue
            res = resource_from_json(
                data, url, name, course_license=course_license, lrt_hint=download_listing.get(name)
            )
            if res is None:
                resources.append(unfetched_resource(name, url, download_listing.get(name)))
                continue
            res.hide_download = hide_download
            res.attribution_text = attribution(
                instructors, number, title, term, year, res.license_name
            )
            resources.append(res)
        sink.report("resources", len(resource_names), len(resource_names))
        order_resources(resources, pages, page_resource_order)

        if not pages:
            warnings.append("No syllabus pages were found; the course has resources only.")
        description = course.get("course_description") or html_to_text(
            course.get("course_description_html")
        )
        level = ", ".join(string_list(course.get("level"))) or None
        return ParsedCourse(
            provider="ocw",
            provider_course_uid=str(course["site_uid"]),
            course_number=number,
            title=title,
            term=term,
            year=year,
            level=level,
            instructors=instructors,
            description=description,
            original_url=base,
            license_url=course_license,
            license_raw=course_license,
            attribution_text=attribution(
                instructors, number, title, term, year, course_license_name
            ),
            hide_download=hide_download,
            pages=pages,
            resources=resources,
            assignments=pair_assignments(resources),
            warnings=warnings,
            source_metadata={
                "slug": slug,
                "site_short_id": course.get("site_short_id"),
                "learning_resource_types": string_list(course.get("learning_resource_types")),
                "topics": course.get("topics"),
                "department_numbers": course.get("department_numbers"),
                "extra_course_numbers": course.get("extra_course_numbers"),
                "course_rights": course_rights,
                "full_scan": fetch_all,
            },
        )


def parse_course_sitemap(raw: bytes, slug: str) -> tuple[list[str], list[str]]:
    """Return ``(page paths, resource names)`` from a course ``sitemap.xml``."""
    import xml.etree.ElementTree as ET

    if b"<!DOCTYPE" in raw[:2048].upper() or b"<!ENTITY" in raw[:4096].upper():
        raise CourseNotFound("The course sitemap is not usable.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise CourseNotFound("The course sitemap is not valid XML.") from exc
    prefix = f"/courses/{slug}/"
    pages: list[str] = []
    resources: list[str] = []
    for el in root.iter():
        if not el.tag.endswith("loc") or not el.text:
            continue
        parts = urlsplit(el.text.strip())
        if (parts.hostname or "").lower() not in {"ocw.mit.edu", "www.ocw.mit.edu"}:
            continue
        path = parts.path
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix) :].strip("/")
        if rest.startswith("pages/"):
            p = rest[len("pages/") :]
            if p and p not in pages:
                pages.append(p)
        elif rest.startswith("resources/"):
            name = rest[len("resources/") :]
            if name and "/" not in name and name not in resources:
                resources.append(name)
    return pages, resources


def parse_download_page(raw: bytes, slug: str) -> tuple[list[str], dict[str, str]]:
    """Navigation order (page paths) and ``resource name → learning resource type``."""
    soup = BeautifulSoup(raw, "html.parser")
    prefix = f"/courses/{slug}/"
    nav: list[str] = []
    listing: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if href.startswith(OCW_BASE):
            href = href[len(OCW_BASE) :]
        if not href.startswith(prefix):
            continue
        rest = href[len(prefix) :].split("#")[0].split("?")[0].strip("/")
        if rest.startswith("pages/"):
            p = rest[len("pages/") :]
            if p and p not in nav:
                nav.append(p)
        elif rest.startswith("resources/"):
            name = rest[len("resources/") :]
            if not name or "/" in name or name in listing:
                continue
            heading = a.find_previous(
                lambda t: (
                    t.name in {"h2", "h3", "h4", "h5", "button"}
                    and t.get_text(" ", strip=True).lower() in _LRT_NAMES
                )
            )
            listing[name] = heading.get_text(" ", strip=True) if heading else ""
    return nav, listing


def resource_links(html: Any, slug: str) -> set[str]:
    if not isinstance(html, str) or "/resources/" not in html:
        return set()
    pattern = re.compile(rf"/courses/{re.escape(slug)}/resources/([a-z0-9][a-z0-9_.\-]*)", re.I)
    return {m.group(1).lower().rstrip(".") for m in pattern.finditer(html)}


def _course_subpath(href: str, slug: str) -> str | None:
    """Return the path below ``/courses/<slug>/`` for a safe OCW link, else None."""
    parts = urlsplit(href.strip())
    if parts.scheme and parts.scheme.lower() not in {"http", "https"}:
        return None
    if parts.username or parts.password:
        return None
    if parts.netloc and (parts.hostname or "").lower() not in {"ocw.mit.edu", "www.ocw.mit.edu"}:
        return None
    prefix = f"/courses/{slug}/"
    if not parts.path.startswith(prefix):
        return None
    return parts.path[len(prefix) :].strip("/")


def _ordered_links(html: Any, slug: str, section: str) -> list[str]:
    if not isinstance(html, str) or f"/{section}/" not in html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "template", "noscript"]):
        tag.decompose()
    seen: set[str] = set()
    ordered: list[str] = []
    marker = f"{section}/"
    for a in soup.find_all("a", href=True):
        subpath = _course_subpath(str(a["href"]), slug)
        if not subpath or not subpath.startswith(marker):
            continue
        target = subpath[len(marker) :]
        if section == "resources":
            target = target.lower().rstrip(".")
            if not target or "/" in target:
                continue
        elif not target:
            continue
        if target not in seen:
            seen.add(target)
            ordered.append(target)
    return ordered


def ordered_page_links(html: Any, slug: str) -> list[str]:
    """Return unique linked page paths in HTML document order."""
    return _ordered_links(html, slug, "pages")


def ordered_resource_links(html: Any, slug: str) -> list[str]:
    """Return unique linked resource names in HTML document order."""
    return _ordered_links(html, slug, "resources")


def page_from_json(data: dict[str, Any], url: str, path: str) -> ParsedPage | None:
    uid = data.get("uid")
    if not uid:
        return None
    title = str(data.get("title") or path.rsplit("/", 1)[-1] or "Untitled")
    low = title.lower()
    if "syllabus" in low:
        item_type = "syllabus"
    elif re.search(r"\b(exam|quiz|midterm|final)\b", low):
        item_type = "exam"
    elif re.search(r"\b(lecture|session|class)\b", low):
        item_type = "lecture"
    elif re.search(r"\b(assignment|problem set|homework|pset)s?\b", low):
        item_type = "assignment"
    else:
        item_type = "section"
    return ParsedPage(
        uid=str(uid),
        title=title,
        url=url,
        path=path,
        parent_uid=data.get("parent_uid") or None,
        description=data.get("description") or None,
        body_text=html_to_text(data.get("content")),
        blocks=html_to_blocks(data.get("content")),
        ocw_type=data.get("ocw_type") or None,
        item_type=item_type,
    )


def order_pages(
    pages: list[ParsedPage],
    nav_order: list[str],
    page_link_order: dict[str, list[str]] | None = None,
) -> None:
    """Number pages by navigation order, page links, then natural sort; link parents by path."""
    by_path = {p.path: p for p in pages}
    for page in pages:
        if page.parent_uid is None and "/" in page.path:
            parent = by_path.get(page.path.rsplit("/", 1)[0])
            if parent is not None:
                page.parent_uid = parent.uid

    position = {path: i for i, path in enumerate(nav_order)}
    links = page_link_order or {}
    ordered: list[tuple[ParsedPage, str]] = []
    placed: set[str] = set()

    def add(page: ParsedPage, source: str) -> None:
        if page.uid in placed:
            return
        placed.add(page.uid)
        ordered.append((page, source))

    def add_linked_children(root: ParsedPage) -> None:
        stack = [root]
        while stack:
            current = stack.pop()
            children: list[ParsedPage] = []
            for target_path in links.get(current.uid, ()):
                child = by_path.get(target_path)
                if child is None or child.uid in placed or child.path in position:
                    continue
                if child.parent_uid == current.uid:
                    add(child, "page_links")
                    children.append(child)
            stack.extend(reversed(children))

    in_nav = sorted((p for p in pages if p.path in position), key=lambda p: position[p.path])
    for page in in_nav:
        add(page, "nav")
        add_linked_children(page)

    idx = 0
    while idx < len(ordered):
        current = ordered[idx][0]
        idx += 1
        for target_path in links.get(current.uid, ()):
            target = by_path.get(target_path)
            if target is None or target.uid in placed:
                continue
            add(target, "page_links")
            add_linked_children(target)

    rest = sorted((p for p in pages if p.uid not in placed), key=lambda p: _natural_key(p.path))
    for page in rest:
        add(page, "natural_sort")

    for i, (page, source) in enumerate(ordered, start=1):
        page.sequence_number = i
        page.sequence_source = source


def order_resources(
    resources: list[ParsedResource],
    pages: list[ParsedPage],
    page_resource_order: dict[str, list[str]],
) -> None:
    """Number resources from verified syllabus-page HTML link order where available."""
    ordered_pages = sorted(
        (p for p in pages if p.sequence_number is not None),
        key=lambda p: p.sequence_number or 0,
    )
    page_uids = {p.uid for p in ordered_pages}
    link_pos_by_page: dict[str, dict[str, int]] = {
        p.uid: {name: idx for idx, name in enumerate(page_resource_order.get(p.uid, ()), start=1)}
        for p in ordered_pages
    }
    first_link_by_resource: dict[str, tuple[str, int]] = {}
    for page in ordered_pages:
        for name, pos in link_pos_by_page[page.uid].items():
            if name not in first_link_by_resource:
                first_link_by_resource[name] = (page.uid, pos)

    for res in resources:
        key = res.uid.lower()
        if res.parent_uid in page_uids:
            pos = link_pos_by_page.get(res.parent_uid, {}).get(key)
            if pos is not None:
                res.sequence_number = pos
                res.sequence_source = "page_links"
                res.metadata["sequence_page_uid"] = res.parent_uid
            continue
        fallback = first_link_by_resource.get(key)
        if fallback is not None:
            page_uid, pos = fallback
            res.sequence_number = pos
            res.sequence_source = "page_links"
            res.metadata["sequence_page_uid"] = page_uid


def _filename(url: str | None) -> str:
    return (url or "").rstrip("/").rsplit("/", 1)[-1]


def resource_from_json(
    data: Any,
    url: str,
    name: str,
    *,
    course_license: str | None,
    lrt_hint: str | None,
) -> ParsedResource | None:
    if not isinstance(data, dict) or not data.get("uid"):
        return None
    title = str(data.get("title") or name)
    file_path = data.get("file") or None
    file_url: str | None = None
    if isinstance(file_path, str) and file_path:
        if file_path.startswith("/courses/"):
            file_url = OCW_BASE + file_path
        elif file_path.startswith(("https://", "http://")):
            file_url = file_path
    lrts = string_list(data.get("learning_resource_types"))
    if not lrts and lrt_hint:
        lrts = [lrt_hint]
    mime = data.get("file_type") or None
    kind = kind_for(data.get("resourcetype"), mime, title, _filename(file_url))
    category, category_source = category_for(lrts, title, _filename(file_url) or name)
    if kind in {"captions", "transcript"}:
        category, category_source = kind, "heuristic"
    elif kind == "video" and category == "other":
        category = "video"
    license_raw = data.get("license") or None
    rights_source = "resource"
    if not license_raw:
        license_raw, rights_source = course_license, "course_fallback"
    rights_class, license_name = classify_rights(license_raw)
    external: dict[str, str] = {}
    video_files = parse_python_literal(data.get("video_files")) or {}
    video_meta = parse_python_literal(data.get("video_metadata")) or {}
    if isinstance(video_meta, dict) and video_meta.get("youtube_id"):
        external["youtube"] = f"https://www.youtube.com/watch?v={video_meta['youtube_id']}"
    if isinstance(video_files, dict):
        for key in ("archive_url", "video_transcript_file", "video_captions_file"):
            value = video_files.get(key)
            if isinstance(value, str) and value:
                external[key.replace("video_", "").replace("_file", "")] = (
                    OCW_BASE + value if value.startswith("/") else value
                )
    size = data.get("file_size")
    return ParsedResource(
        uid=name,  # the URL name is stable per edition, fetched or not
        title=title,
        kind=kind,
        category=category,
        category_source=category_source,
        original_url=url,
        source_file_url=file_url,
        learning_resource_types=lrts,
        parent_uid=data.get("parent_uid") or None,
        description=(data.get("description") or None),
        expected_size_bytes=int(size) if isinstance(size, int | float) and size >= 0 else None,
        expected_mime_type=mime,
        external_urls=external,
        rights_class=rights_class,
        rights_source=rights_source,
        license_name=license_name,
        license_url=license_raw if license_raw and license_raw.startswith("http") else None,
        license_raw=license_raw,
        metadata={
            "resourcetype": data.get("resourcetype"),
            "ocw_type": data.get("ocw_type"),
            "parent_title": data.get("parent_title"),
            "name": name,
            "ocw_uid": str(data["uid"]),
        },
    )


def unfetched_resource(name: str, url: str, lrt_hint: str | None) -> ParsedResource:
    title = name.replace("-", " ").replace("_", " ").strip() or name
    lrts = [lrt_hint] if lrt_hint else []
    category, source = category_for(lrts, title, name)
    return ParsedResource(
        uid=name,
        title=title,
        kind="other",
        category=category,
        category_source=source,
        original_url=url,
        source_file_url=None,
        learning_resource_types=lrts,
        rights_class="unknown",
        rights_source=None,
        metadata_fetched=False,
        metadata={"name": name},
    )
