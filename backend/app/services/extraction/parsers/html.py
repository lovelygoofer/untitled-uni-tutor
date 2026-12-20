"""Conservative main-content extraction from HTML (importer pages only, decision F10).

beautifulsoup4 with Python's built-in ``html.parser`` (decision D7). Scripts, styles,
navigation, headers, footers, forms and embedded objects are dropped; headings,
paragraphs, list items, tables and preformatted text become blocks. Links are kept as
attributes and never followed. The HTML is never rendered or executed.

Before the tree is built, a streaming pre-pass counts elements and nesting depth and
refuses documents over the limits (spec section 7).
"""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import bs4
from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.dammit import UnicodeDammit
from bs4.element import Comment, Declaration, Doctype, ProcessingInstruction

from app.services.extraction.types import (
    FAILED,
    REJECTED,
    W_LIMIT_EXCEEDED,
    W_MALFORMED,
    Block,
    BlockCollector,
    ExtractionLimits,
    OutputFull,
    ParseHints,
    ParseOutput,
    failure,
    finish,
)

PARSER_REVISION = "1"
DROPPED_TAGS = frozenset(
    {
        "script", "style", "nav", "header", "footer", "aside", "form", "iframe", "frame",
        "frameset", "object", "embed", "applet", "noscript", "template", "svg", "canvas",
        "button", "input", "select", "textarea", "video", "audio", "source", "track", "img",
        "picture", "map", "link", "meta", "head", "title", "base",
    }
)  # fmt: skip
HEADINGS = {f"h{level}": level for level in range(1, 7)}
CONTAINERS = frozenset(
    {
        "html", "body", "main", "article", "section", "div", "blockquote", "figure",
        "figcaption", "ul", "ol", "dl", "dd", "dt", "center", "details", "summary",
        "address", "fieldset", "hgroup", "caption",
    }
)  # fmt: skip
VOID_TAGS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr",
    }
)  # fmt: skip
SAFE_LINK_SCHEMES = frozenset({"", "http", "https", "mailto"})
_SKIPPED_STRINGS = (Comment, Declaration, Doctype, ProcessingInstruction)
_METADATA_MAX_CHARS = 1000
_MAX_LINKS_PER_BLOCK = 200


class _LimitReached(Exception):
    def __init__(self, limit: str, value: int, maximum: int) -> None:
        super().__init__(limit)
        self.limit, self.value, self.maximum = limit, value, maximum


class _ComplexityCounter(HTMLParser):
    """Streaming pre-pass: element count and (approximate) nesting depth."""

    def __init__(self, max_elements: int, max_depth: int) -> None:
        super().__init__(convert_charrefs=True)
        self.max_elements, self.max_depth = max_elements, max_depth
        self.elements = 0
        self.stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.elements += 1
        if self.elements > self.max_elements:
            raise _LimitReached("html_max_elements", self.elements, self.max_elements)
        if tag not in VOID_TAGS:
            self.stack.append(tag)
            if len(self.stack) > self.max_depth:
                raise _LimitReached("html_max_depth", len(self.stack), self.max_depth)

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        self.elements += 1
        if self.elements > self.max_elements:
            raise _LimitReached("html_max_elements", self.elements, self.max_elements)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass


class HtmlParser:
    name = "html-main-content"
    kinds = frozenset({"html"})
    version = f"{PARSER_REVISION} (beautifulsoup4 {bs4.__version__}; html.parser)"

    def parse(
        self,
        path: Path,
        *,
        limits: ExtractionLimits,
        hints: ParseHints,
        ocr: object | None = None,
    ) -> ParseOutput:
        size = path.stat().st_size
        if size > limits.html_max_bytes:
            return failure(
                REJECTED,
                W_LIMIT_EXCEEDED,
                f"The HTML file is {size} bytes; the limit is {limits.html_max_bytes}.",
                limit="html_max_bytes",
                value=size,
                max=limits.html_max_bytes,
            )
        raw = path.read_bytes()
        markup = UnicodeDammit(raw, is_html=True).unicode_markup
        if markup is None:
            return failure(FAILED, W_MALFORMED, "The HTML text encoding could not be decoded.")

        counter = _ComplexityCounter(limits.html_max_elements, limits.html_max_depth)
        try:
            counter.feed(markup)
            counter.close()
        except _LimitReached as exc:
            return failure(
                REJECTED,
                W_LIMIT_EXCEEDED,
                f"The HTML exceeds {exc.limit} ({exc.maximum}).",
                limit=exc.limit,
                value=exc.value,
                max=exc.maximum,
            )

        soup = BeautifulSoup(markup, "html.parser")
        metadata = _metadata(soup, counter.elements)
        root = (
            soup.find("main")
            or soup.find(attrs={"role": "main"})
            or soup.find("article")
            or soup.body
            or soup
        )
        walker = _Walker(BlockCollector(limits.max_chars))
        try:
            walker.walk(root)
            walker.flush()
        except OutputFull:
            pass
        return finish(walker.collector, [], metadata=metadata)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _links(node: Tag) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    anchors = [node] if node.name == "a" else node.find_all("a", href=True)
    for anchor in anchors:
        href = str(anchor.get("href") or "").strip()
        if not href:
            continue
        try:
            scheme = urlsplit(href).scheme.lower()
        except ValueError:
            continue
        if scheme not in SAFE_LINK_SCHEMES:
            continue  # javascript:, data:, vbscript: ... are dropped
        found.append({"href": href, "text": _clean(anchor.get_text(" "))})
        if len(found) >= _MAX_LINKS_PER_BLOCK:
            break
    return found


def _ancestors_within(descendant: NavigableString, node: Tag) -> list[str]:
    """Tag names between a string and ``node`` (exclusive), innermost first."""
    names: list[str] = []
    parent = descendant.parent
    while parent is not None and parent is not node:
        names.append((parent.name or "").lower())
        parent = parent.parent
    return names


def _text_without(node: Tag, skip: frozenset[str]) -> str:
    """Text of ``node`` minus dropped tags and any ``skip`` tags nested inside it."""
    excluded = skip | DROPPED_TAGS
    parts: list[str] = []
    for descendant in node.descendants:
        if not isinstance(descendant, NavigableString) or isinstance(descendant, _SKIPPED_STRINGS):
            continue
        if any(name in excluded for name in _ancestors_within(descendant, node)):
            continue
        parts.append(str(descendant))
    return _clean(" ".join(parts))


def _has_block_descendant(node: Tag) -> bool:
    return any(
        isinstance(child, Tag)
        and (child.name in CONTAINERS or child.name in HEADINGS or child.name in _BLOCK_TAGS)
        for child in node.descendants
    )


_BLOCK_TAGS = frozenset({"p", "li", "table", "pre"})


class _Walker:
    def __init__(self, collector: BlockCollector) -> None:
        self.collector = collector
        self.buffer: list[str] = []
        self.buffer_links: list[dict[str, str]] = []
        self.paragraphs = 0
        self.tables = 0

    def _emit(self, block_type: str, text: str, attrs: dict[str, Any] | None = None) -> None:
        if not text:
            return
        self.paragraphs += 1
        self.collector.add(Block(block_type, text, {"paragraph": self.paragraphs}, attrs))  # type: ignore[arg-type]

    def flush(self) -> None:
        text = _clean(" ".join(self.buffer))
        links = self.buffer_links
        self.buffer, self.buffer_links = [], []
        self._emit("paragraph", text, {"links": links} if links else None)

    def walk(self, node: Tag | BeautifulSoup) -> None:
        for child in list(node.children):
            if isinstance(child, NavigableString):
                if not isinstance(child, _SKIPPED_STRINGS):
                    self.buffer.append(str(child))
                continue
            if not isinstance(child, Tag):
                continue
            name = (child.name or "").lower()
            if name in DROPPED_TAGS:
                continue
            if name in HEADINGS:
                self.flush()
                self._emit("heading", _text_without(child, frozenset()), {"level": HEADINGS[name]})
            elif name == "p":
                self.flush()
                links = _links(child)
                text = _text_without(child, frozenset())
                self._emit("paragraph", text, {"links": links} if links else None)
            elif name == "li":
                self.flush()
                nested = frozenset({"ul", "ol", "table"})
                links = _links(child)
                text = _text_without(child, nested)
                self._emit("list_item", text, {"links": links} if links else None)
                for sub in child.find_all(["ul", "ol", "table"], recursive=False):
                    if sub.name == "table":
                        self._table(sub)
                    else:
                        self.walk(sub)
            elif name == "table":
                self.flush()
                self._table(child)
            elif name == "pre":
                self.flush()
                text = child.get_text().strip("\n")
                if text.strip():
                    self._emit("code", text, {"language": None})
            elif name == "br":
                self.buffer.append("\n")
            elif name == "hr":
                self.flush()
            elif name in CONTAINERS or _has_block_descendant(child):
                self.flush()
                self.walk(child)
                self.flush()
            else:  # inline element
                self.buffer.append(_text_without(child, frozenset()))
                self.buffer_links.extend(_links(child))

    def _table(self, table: Tag) -> None:
        rows: list[list[str]] = []
        for row in table.find_all("tr"):
            if row.find_parent("table") is not table:
                continue  # nested tables are handled as their own rows of text
            cells = [
                _text_without(cell, frozenset())
                for cell in row.find_all(["td", "th"], recursive=False)
            ]
            if any(cells):
                rows.append(cells)
        if not rows:
            return
        self.tables += 1
        fallback = "\n".join(" | ".join(row) for row in rows)
        self.collector.add(Block("table", fallback, {"table_index": self.tables}, {"rows": rows}))


def _metadata(soup: BeautifulSoup, element_count: int) -> dict[str, Any]:
    metadata: dict[str, Any] = {"element_count": element_count}
    if soup.title and soup.title.string:
        metadata["title"] = _clean(str(soup.title.string))[:_METADATA_MAX_CHARS]
    html = soup.find("html")
    if isinstance(html, Tag) and html.get("lang"):
        metadata["language"] = str(html.get("lang"))[:50]
    description = soup.find("meta", attrs={"name": "description"})
    if isinstance(description, Tag) and description.get("content"):
        metadata["description"] = _clean(str(description.get("content")))[:_METADATA_MAX_CHARS]
    canonical = soup.find("link", attrs={"rel": "canonical"})
    if isinstance(canonical, Tag) and canonical.get("href"):
        metadata["canonical_href"] = str(canonical.get("href"))[:_METADATA_MAX_CHARS]
    return metadata
