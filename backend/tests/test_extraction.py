"""Tier-1 extraction (#30): PDF, DOCX, HTML, text/Markdown/code and captions.

All tests use a temporary database, storage folder and work folder. Most run the
parser in-process (``isolation="inline"``) for speed; the worker-process path has its
own tests at the end.
"""

import inspect
import io
import logging
import multiprocessing
import os
import socket
import subprocess
import sys
import time
import warnings
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import docx.oxml.parser
import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.session import create_db_engine
from app.models import Extraction, ExtractionBlock
from app.services.extraction import worker as worker_module
from app.services.extraction.parsers.pdf import PdfParser, math_looks_unreliable
from app.services.extraction.service import ExtractionService, sweep_parse_workspaces
from app.services.extraction.types import ExtractionLimits, ParseHints
from app.services.extraction.worker import WorkerJob, run_in_worker
from app.services.files import FileOwnerRef, FileStore, VerifyStatus
from tests.conftest import assert_not_real_data
from tests.fixtures.extraction.make_fixtures import make_pdf

FIXTURES = Path(__file__).parent / "fixtures" / "extraction"


@pytest.fixture
def engine(migrated_database_url: str) -> Iterator[Engine]:
    engine = create_db_engine(migrated_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def store(tmp_path: Path, session_factory) -> FileStore:
    return FileStore(tmp_path / "storage", session_factory)


@pytest.fixture
def make_settings(tmp_path: Path, migrated_database_url: str) -> Callable[..., Settings]:
    def build(**overrides: Any) -> Settings:
        settings = Settings(
            env="test",
            database_url=migrated_database_url,
            storage_dir=tmp_path / "storage",
            work_dir=tmp_path / "work",
            **overrides,
        )
        assert_not_real_data(settings)
        return settings

    return build


@pytest.fixture
def make_service(store, session_factory, make_settings) -> Callable[..., ExtractionService]:
    def build(isolation: str = "inline", **overrides: Any) -> ExtractionService:
        return ExtractionService(
            store, session_factory, make_settings(**overrides), isolation=isolation
        )

    return build


@pytest.fixture
def service(make_service) -> ExtractionService:
    return make_service()


@pytest.fixture
def add_file(store, session_factory) -> Callable[..., str]:
    counter = iter(range(10_000))

    def add(data: bytes | str, name: str | None = None) -> str:
        if isinstance(data, str):  # a fixture name
            name = name or data
            data = (FIXTURES / data).read_bytes()
        file_id = store.ingest(io.BytesIO(data), max_bytes=50 * 1024 * 1024).file.id
        with session_factory() as session:
            owner = FileOwnerRef("user_upload", f"upload-{next(counter)}")
            store.add_reference(session, file_id, owner, original_filename=name)
            session.commit()
        return file_id

    return add


def codes(summary) -> list[str]:
    return [warning["code"] for warning in summary.warnings]


def texts(service: ExtractionService, extraction_id: str) -> str:
    return "\n".join(block.text for block in service.blocks(extraction_id))


def count_rows(session_factory, model) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


# ----------------------------------------------------------------- sniffing


@pytest.mark.parametrize(
    ("fixture", "kind"),
    [
        ("sample.pdf", "pdf"),
        ("sample.docx", "docx"),
        ("encrypted.docx", "docx"),
        ("truncated.docx", "docx"),
        ("macro.docx", "unknown"),
        ("page.html", "html"),
        ("notes.md", "text"),
        ("area.py", "text"),
        ("lecture.vtt", "captions"),
        ("lecture.srt", "captions"),
    ],
)
def test_ingest_detects_kind_from_content(store, add_file, fixture, kind):
    assert store.get(add_file(fixture)).detected_kind == kind


def test_detection_ignores_the_filename(store, add_file):
    file_id = add_file((FIXTURES / "sample.pdf").read_bytes(), name="looks-like.docx")
    info = store.get(file_id)
    assert (info.detected_kind, info.detected_mime) == ("pdf", "application/pdf")


def test_binary_and_image_detection(store, add_file):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    assert store.get(add_file(png, "x.png")).detected_kind == "image"
    assert store.get(add_file(b"\x00\x01\x02\x03 binary", "x.bin")).detected_kind == "unknown"
    assert store.get(add_file("bad\xff".encode("latin-1"), "x.txt")).detected_kind == "unknown"


# ---------------------------------------------------------------------- PDF


def test_pdf_extraction(service, add_file):
    result = service.extract(add_file("sample.pdf"))

    assert result.status == "succeeded"
    assert result.parser == "pdf-native"
    assert "pypdfium2 5.15.2" in result.parser_version
    assert result.method == "native"
    assert (result.page_count, result.pages_with_text) == (2, 2)
    assert result.completeness == 1.0
    assert result.recognition_confidence_raw is None
    assert result.metadata["title"] == "Synthetic PDF"
    blocks = service.blocks(result.id)
    assert [b.block_type for b in blocks] == ["paragraph", "page_break", "paragraph"]
    assert blocks[0].location == {"page": 1} and blocks[2].location == {"page": 2}
    assert "Calculus studies change." in blocks[0].text
    assert result.char_count == sum(len(b.text) for b in blocks)


def test_pdf_without_text_layer_needs_ocr(service, add_file):
    result = service.extract(add_file("scanned.pdf"))
    assert result.status == "needs_ocr"
    assert result.completeness == 0.0
    assert codes(result) == ["no_text_layer", "no_text_layer"]


def test_pdf_with_some_image_pages_is_partial(service, add_file):
    result = service.extract(add_file("mixed.pdf"))
    assert result.status == "partial"
    assert result.completeness == 0.5
    assert result.warnings[0]["location"] == {"page": 2}


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("encrypted.pdf", "encrypted"),
        ("truncated.pdf", "truncated"),
        ("malformed.pdf", "malformed"),
    ],
)
def test_broken_pdfs_fail_with_distinct_codes(service, add_file, fixture, code):
    result = service.extract(add_file(fixture))
    assert result.status == "failed"
    assert codes(result) == [code]
    assert service.blocks(result.id) == []


def test_pdf_page_limit_is_checked_before_extracting(make_service, add_file):
    result = make_service(pdf_max_pages=1).extract(add_file("sample.pdf"))
    assert result.status == "rejected"
    assert result.warnings[0]["code"] == "limit_exceeded"
    assert result.warnings[0]["details"]["limit"] == "pdf_max_pages"
    assert result.char_count == 0


def test_math_heuristic():
    assert math_looks_unreliable("∫ f(x) dx = ∑ αβγ ≤ ∞ " * 3)
    assert not math_looks_unreliable("Plain prose about limits and derivatives.")


def test_math_heavy_pdf_page_is_flagged(service, add_file):
    # The Symbol font maps ASCII letters to Greek glyphs, as math-heavy PDFs often do.
    pdf = make_pdf([["abgdepqrst" * 3]], font="Symbol")
    result = service.extract(add_file(pdf, "math.pdf"))
    assert "math_extraction_unreliable" in codes(result)


# --------------------------------------------------------------------- DOCX


def test_docx_extraction(service, add_file):
    result = service.extract(add_file("sample.docx"))

    assert result.status == "succeeded"
    assert result.parser == "docx" and "python-docx 1.2.0" in result.parser_version
    assert result.completeness == 1.0
    assert result.metadata["title"] == "Synthetic Lecture Notes"
    assert "author" not in result.metadata  # personal data is not copied
    blocks = service.blocks(result.id)
    assert [(b.block_type, (b.attrs or {}).get("level")) for b in blocks] == [
        ("heading", 1),
        ("paragraph", None),
        ("heading", 2),
        ("list_item", None),
        ("list_item", None),
        ("table", None),
        ("paragraph", None),
    ]
    table = blocks[5]
    assert table.attrs["rows"] == [["Function", "Limit"], ["1/x as x grows", "0"]]
    assert table.location == {"table_index": 1}


def test_empty_docx(service, add_file):
    result = service.extract(add_file("empty.docx"))
    assert result.status == "empty"
    assert result.completeness is None


@pytest.mark.parametrize(
    ("fixture", "status", "code"),
    [
        ("encrypted.docx", "failed", "encrypted"),
        ("truncated.docx", "failed", "truncated"),
        ("macro.docx", "rejected", "macro_enabled"),
    ],
)
def test_broken_docx_cases(service, add_file, fixture, status, code):
    result = service.extract(add_file(fixture))
    assert (result.status, codes(result)) == (status, [code])


def test_docx_entities_are_never_resolved(service, add_file):
    # Regression guard: python-docx must keep entity resolution off in its parser.
    assert "resolve_entities=False" in inspect.getsource(docx.oxml.parser)
    result = service.extract(add_file("xxe.docx"))
    text = texts(service, result.id)
    assert "INNER-ENTITY-TEXT" not in text
    assert "before" in text
    hostname = Path("/etc/hostname")
    if hostname.exists() and hostname.read_text().strip():
        assert hostname.read_text().strip() not in text


def _zip(entries: dict[str, bytes], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # duplicate names on purpose
        with zipfile.ZipFile(out, "w", compression) as archive:
            for name, data in entries.items():
                for real_name in name.split("|"):
                    archive.writestr(real_name, data)
    return out.getvalue()


def _docx_with(extra: dict[str, bytes]) -> bytes:
    base = zipfile.ZipFile(FIXTURES / "sample.docx")
    entries = {info.filename: base.read(info.filename) for info in base.infolist()}
    entries.update(extra)
    return _zip(entries)


def test_docx_zip_bomb_ratio_is_refused(service, add_file):
    bomb = _docx_with({"word/media/bomb.bin": b"\x00" * (4 * 1024 * 1024)})
    result = service.extract(add_file(bomb, "bomb.docx"))
    assert result.status == "rejected"
    assert result.warnings[0]["details"]["limit"] == "docx_max_compression_ratio"


def test_docx_entry_count_limit(make_service, add_file):
    result = make_service(docx_max_entries=5).extract(add_file("sample.docx"))
    assert result.status == "rejected"
    assert result.warnings[0]["details"]["limit"] == "docx_max_entries"


def test_docx_uncompressed_size_limit(make_service, add_file):
    result = make_service(docx_max_uncompressed_bytes=10_000).extract(add_file("sample.docx"))
    assert result.status == "rejected"
    assert result.warnings[0]["details"]["limit"] == "docx_max_uncompressed_bytes"


def test_docx_duplicate_entries_are_refused(service, add_file):
    data = _docx_with({"word/extra.xml|word/extra.xml": b"<x/>"})
    result = service.extract(add_file(data, "dup.docx"))
    assert (result.status, codes(result)) == ("rejected", ["malformed"])


# --------------------------------------------------------------------- HTML


def test_html_main_content_extraction(service, add_file):
    result = service.extract(add_file("page.html"))
    assert result.status == "succeeded"
    assert result.parser == "html-main-content"
    assert result.metadata["title"] == "Synthetic Course: Lecture 1"
    assert result.metadata["canonical_href"] == "https://example.org/course/lecture-1"
    blocks = service.blocks(result.id)
    kinds = [b.block_type for b in blocks]
    assert kinds == [
        "heading",
        "paragraph",
        "heading",
        "list_item",
        "list_item",
        "table",
        "code",
        "paragraph",
    ]
    text = texts(service, result.id)
    for forbidden in ("SCRIPT", "HEADER", "NAV", "FORM", "FOOTER", "color: red"):
        assert forbidden not in text
    links = blocks[1].attrs["links"]
    assert links == [{"href": "https://example.org/notes.pdf", "text": "lecture notes"}]
    assert "javascript" not in str(blocks[1].attrs)


def test_html_element_limit(make_service, add_file):
    result = make_service(html_max_elements=10).extract(add_file("page.html"))
    assert result.status == "rejected"
    assert result.warnings[0]["details"]["limit"] == "html_max_elements"


def test_html_depth_limit(service, add_file):
    deep = ("<div>" * 600 + "deep" + "</div>" * 600).encode()
    result = service.extract(add_file(b"<html><body>" + deep + b"</body></html>", "deep.html"))
    assert result.status == "rejected"
    assert result.warnings[0]["details"]["limit"] == "html_max_depth"


def test_html_size_limit_is_checked_without_parsing(make_service, add_file):
    result = make_service(html_max_bytes=100).extract(add_file("page.html"))
    assert result.status == "rejected"
    assert result.parser == "intake"
    assert result.warnings[0]["details"]["limit"] == "html_max_bytes"


# --------------------------------------------------------- text, code, captions


def test_markdown_by_extension(service, add_file):
    result = service.extract(add_file("notes.md"))
    blocks = service.blocks(result.id)
    assert result.settings["hints"]["text_format"] == "markdown"
    assert [b.block_type for b in blocks] == [
        "heading",
        "paragraph",
        "heading",
        "list_item",
        "list_item",
        "code",
    ]
    assert blocks[-1].attrs == {"language": "python"}
    assert blocks[1].location == {"line_start": 3, "line_end": 4}


def test_plain_text(service, add_file):
    result = service.extract(add_file("plain.txt"))
    blocks = service.blocks(result.id)
    assert [b.text for b in blocks] == ["First paragraph line one.\nLine two.", "Second paragraph."]


def test_code_is_one_block_with_language(service, add_file):
    result = service.extract(add_file("area.py"))
    (block,) = service.blocks(result.id)
    assert block.block_type == "code"
    assert block.attrs == {"language": "python"}
    assert block.location == {"line_start": 1, "line_end": 4}


def test_long_lines_are_cut_with_a_warning(make_service, add_file):
    result = make_service(text_max_line_chars=10).extract(add_file("plain.txt"))
    assert result.status == "partial"
    assert set(codes(result)) == {"line_truncated"}


def test_webvtt_cues(service, add_file):
    result = service.extract(add_file("lecture.vtt"))
    blocks = service.blocks(result.id)
    assert [b.block_type for b in blocks] == ["cue", "cue"]
    assert blocks[0].text == "Welcome to the first lecture."
    assert blocks[0].location == {"start_ms": 1000, "end_ms": 4000}
    assert blocks[0].attrs == {"speaker": "Lecturer"}


def test_srt_cues_and_broken_timestamps(service, add_file):
    good = service.extract(add_file("lecture.srt"))
    assert good.status == "succeeded" and good.metadata["cue_count"] == 2
    bad = service.extract(add_file("bad-timestamp.srt"))
    assert bad.status == "partial"
    assert codes(bad) == ["unreadable_section"]


# ----------------------------------------------------- unsupported and oversized


def test_unsupported_and_unrecognized_files(service, add_file):
    png = service.extract(add_file(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "scan.png"))
    assert png.status == "needs_ocr"
    archive = service.extract(add_file(_zip({"a.txt": b"hello"}), "bundle.zip"))
    assert (archive.status, codes(archive)) == ("unsupported", ["unsupported_format"])
    junk = service.extract(add_file(b"\x00\x01\x02 binary junk", "junk.bin"))
    assert (junk.status, codes(junk)) == ("rejected", ["unrecognized_format"])


def test_output_character_cap(make_service, add_file):
    result = make_service(extraction_max_chars=20).extract(add_file("sample.pdf"))
    assert result.status == "partial"
    assert "output_truncated" in codes(result)
    assert result.char_count == 20


def test_oversized_file_is_rejected_before_parsing(make_service, add_file):
    service = make_service(upload_max_bytes=100, course_resource_max_bytes=200)
    result = service.extract(add_file("sample.pdf"))  # about 1 KB
    assert result.status == "rejected"
    assert result.parser == "intake"
    assert result.warnings[0]["details"]["limit"] == "max_file_bytes"


@pytest.mark.parametrize(
    "setting", ["pdf_max_pages", "html_max_depth", "extraction_max_chars", "docx_max_entries"]
)
def test_limits_are_validated_settings(monkeypatch, setting):
    monkeypatch.setenv(f"APP_{setting.upper()}", "0")
    with pytest.raises(ValueError):
        Settings()


# --------------------------------------------------- provenance and originals


def test_original_file_is_unchanged_and_linked(service, store, add_file):
    original = (FIXTURES / "sample.docx").read_bytes()
    file_id = add_file("sample.docx")
    result = service.extract(file_id)

    assert result.file_id == file_id
    with store.open(file_id) as handle:
        assert handle.read() == original
    assert store.verify(file_id) is VerifyStatus.OK
    assert [e.id for e in service.list_for_file(file_id)] == [result.id]
    assert result.settings["parser"] == "docx"
    assert result.settings["limits"]["docx_max_entries"] == 1000
    assert result.created_at <= result.finished_at


def test_removing_the_last_reference_removes_extractions(service, store, session_factory, add_file):
    file_id = add_file("sample.pdf")
    service.extract(file_id)
    assert count_rows(session_factory, ExtractionBlock) > 0
    with session_factory() as session:
        store.remove_reference(session, file_id, FileOwnerRef("user_upload", "upload-0"))
        session.commit()
    assert count_rows(session_factory, Extraction) == 0
    assert count_rows(session_factory, ExtractionBlock) == 0


def test_purging_a_file_removes_corrections_based_on_its_extractions(
    service, store, session_factory, add_file
):
    # D-023 E4: every derivative goes with its file, including a correction that points
    # at an earlier extraction (based_on_extraction_id must not block the cascade).
    file_id = add_file("sample.pdf")
    original = service.extract(file_id)
    correction = service.extract(file_id, force=True)
    with session_factory() as session:
        session.get(Extraction, correction.id).based_on_extraction_id = original.id
        session.commit()
    with session_factory() as session:
        store.remove_reference(session, file_id, FileOwnerRef("user_upload", "upload-0"))
        session.commit()
    assert count_rows(session_factory, Extraction) == 0
    assert count_rows(session_factory, ExtractionBlock) == 0


# --------------------------------------------------------- idempotency / reuse


def test_repeated_extraction_reuses_the_result(service, session_factory, add_file):
    file_id = add_file("sample.pdf")
    first = service.extract(file_id)
    second = service.extract(file_id)

    assert first.reused is False and second.reused is True
    assert second.id == first.id
    assert count_rows(session_factory, Extraction) == 1


def test_force_creates_a_new_extraction(service, session_factory, add_file):
    file_id = add_file("sample.pdf")
    first = service.extract(file_id)
    again = service.extract(file_id, force=True)
    assert again.id != first.id and again.reused is False
    assert count_rows(session_factory, Extraction) == 2
    assert texts(service, again.id) == texts(service, first.id)  # deterministic


def test_changed_settings_or_hints_create_a_new_extraction(make_service, add_file):
    file_id = add_file("plain.txt")
    first = make_service().extract(file_id)
    other_limits = make_service(extraction_max_chars=1000).extract(file_id)
    as_code = make_service().extract(file_id, source_name="plain.py")
    assert len({first.id, other_limits.id, as_code.id}) == 3
    assert as_code.settings["hints"] == {"text_format": "code", "language": "python"}


def test_failed_extractions_are_retried(service, session_factory, add_file):
    file_id = add_file("encrypted.pdf")
    first = service.extract(file_id)
    second = service.extract(file_id)
    assert first.status == second.status == "failed"
    assert second.id != first.id and second.reused is False


def test_identical_bytes_share_one_file_and_one_extraction(service, store, add_file):
    a = add_file("sample.pdf", "copy-a.pdf")
    b = add_file("sample.pdf", "copy-b.pdf")
    assert a == b
    assert service.extract(a).id == service.extract(b).id


def test_active_extraction_rule(make_service, add_file):
    file_id = add_file("sample.pdf")
    assert make_service().active_extraction(file_id) is None
    partial = make_service(extraction_max_chars=20).extract(file_id)
    assert make_service().active_extraction(file_id).id == partial.id
    full = make_service().extract(file_id)
    make_service(extraction_max_chars=30).extract(file_id)  # newer, but only partial
    assert make_service().active_extraction(file_id).id == full.id


# ------------------------------------------------------------------- safety


def test_logs_never_contain_document_text(service, add_file, caplog):
    with caplog.at_level(logging.DEBUG):
        service.extract(add_file("sample.docx"))
    assert "limit describes" not in caplog.text
    assert "Synthetic Lecture Notes" not in caplog.text


def test_network_is_blocked_in_the_worker(monkeypatch):
    for name in ("socket", "create_connection", "getaddrinfo", "socketpair"):
        monkeypatch.setattr(socket, name, getattr(socket, name))  # restored afterwards
    worker_module._block_network()
    with pytest.raises(OSError, match="Network access is disabled"):
        socket.socket()
    with pytest.raises(OSError):
        socket.create_connection(("example.org", 80))


def test_parser_exceptions_become_failed_results(monkeypatch, tmp_path):
    def explode(self, path, **kwargs):
        raise ValueError("library bug")

    monkeypatch.setattr(PdfParser, "parse", explode)
    job = WorkerJob("pdf", str(FIXTURES / "sample.pdf"), ExtractionLimits(), ParseHints(), 2048,
                    str(tmp_path))  # fmt: skip
    output = worker_module.run_parser(job)
    assert output.status == "failed"
    assert output.warnings[0].details == {"error": "ValueError"}


# --------------------------------------------------------- worker process


def test_extraction_in_a_worker_process(make_service, add_file, tmp_path):
    service = make_service(isolation="process")
    result = service.extract(add_file("sample.docx"))
    assert result.status == "succeeded"
    assert "Week 1: Limits" in texts(service, result.id)
    assert list((tmp_path / "work" / "parse").iterdir()) == []  # job folder removed


_MEMORY_PROBE = """
import sys
sys.path.insert(0, sys.argv[1])
from app.services.extraction.worker import _limit_memory
print(_limit_memory(256))
small = bytearray(16 * 1024 * 1024)
try:
    big = bytearray(1024 * 1024 * 1024)
    print("allocated")
except MemoryError:
    print("memory-error")
"""


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not enforce RLIMIT_AS")
def test_worker_memory_limit_stops_large_allocations():
    # Run in a throwaway interpreter: the limit cannot be undone once set.
    backend_root = str(Path(__file__).resolve().parents[1])
    completed = subprocess.run(
        [sys.executable, "-I", "-c", _MEMORY_PROBE, backend_root],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    mechanism, outcome = completed.stdout.split()
    assert mechanism == ("job_object" if sys.platform == "win32" else "rlimit_as")
    assert outcome == "memory-error"


_STRICTER_HARD_LIMIT_PROBE = """
import resource, sys
sys.path.insert(0, sys.argv[1])
hard = 512 * 1024 * 1024
resource.setrlimit(resource.RLIMIT_AS, (hard, hard))
from app.services.extraction.worker import _limit_memory
print(_limit_memory(2048), resource.getrlimit(resource.RLIMIT_AS)[1] == hard)
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS check is Linux-only")
def test_a_stricter_existing_hard_limit_counts_as_applied():
    backend_root = str(Path(__file__).resolve().parents[1])
    completed = subprocess.run(
        [sys.executable, "-I", "-c", _STRICTER_HARD_LIMIT_PROBE, backend_root],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert completed.stdout.split() == ["rlimit_as", "True"]


def test_memory_limit_is_required_on_linux_and_windows(monkeypatch):
    monkeypatch.setattr(worker_module.sys, "platform", "linux")
    assert worker_module.memory_limit_required()
    monkeypatch.setattr(worker_module.sys, "platform", "win32")
    assert worker_module.memory_limit_required()
    monkeypatch.setattr(worker_module.sys, "platform", "darwin")
    assert not worker_module.memory_limit_required()


def test_extraction_fails_safely_when_the_memory_limit_cannot_be_applied(monkeypatch, tmp_path):
    # D-023 E9: on Linux and Windows the worker must not parse without its memory limit.
    monkeypatch.setattr(worker_module, "_limit_memory", lambda megabytes: None)
    monkeypatch.setattr(worker_module, "memory_limit_required", lambda: True)

    def must_not_parse(job):
        raise AssertionError("parsed without the memory limit")

    monkeypatch.setattr(worker_module, "run_parser", must_not_parse)
    receiver, sender = multiprocessing.Pipe(duplex=False)
    job = WorkerJob(
        "pdf", str(FIXTURES / "sample.pdf"), ExtractionLimits(), ParseHints(), 2048, str(tmp_path)
    )
    worker_module._child_main(sender, job)  # returns before touching sockets or the cwd
    output = receiver.recv()
    assert output.status == "failed"
    (warning,) = output.warnings
    assert warning.code == "memory_limit_unavailable"
    assert warning.details["limit"] == "extraction_memory_limit_mb"
    assert warning.details["max"] == 2048


def test_no_memory_limit_is_not_an_error_where_none_is_required(monkeypatch):
    monkeypatch.setattr(worker_module, "_limit_memory", lambda megabytes: None)
    monkeypatch.setattr(worker_module, "memory_limit_required", lambda: False)
    assert worker_module.apply_memory_limit(2048) is None


def test_worker_timeout_kills_the_parse(tmp_path):
    job = WorkerJob("pdf", str(FIXTURES / "sample.pdf"), ExtractionLimits(), ParseHints(), 2048,
                    str(tmp_path))  # fmt: skip
    started = time.monotonic()
    output = run_in_worker(job, timeout_seconds=0.001)
    assert output.status == "failed"
    assert output.warnings[0].code == "timeout"
    assert time.monotonic() - started < 10


def test_parse_workspace_sweep(make_settings, tmp_path):
    settings = make_settings()
    parse_root = tmp_path / "work" / "parse"
    old = parse_root / "old-job"
    fresh = parse_root / "fresh-job"
    for folder in (old, fresh):
        folder.mkdir(parents=True)
        (folder / "leftover").write_text("x")
    past = time.time() - 7200
    os.utime(old, (past, past))

    assert sweep_parse_workspaces(settings) == 1
    assert not old.exists() and fresh.exists()
