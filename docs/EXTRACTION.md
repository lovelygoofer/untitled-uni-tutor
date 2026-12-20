# Tier-1 document extraction

Deterministic text extraction for the Tier-1 formats of decision F10: issue #30 covers PDF, DOCX and importer HTML, and issue #37 adds plain text, Markdown, code and WebVTT/SRT captions. There is no OCR, no AI, no network access and no API route (U5 comes first). The approved design is `docs/specs/file-ingestion.md` §4–§9. Implementation choices for #30 were approved as D-023 (E1–E10) in `docs/DECISIONS.md`; the #37 choices T1–T2 are still open in `docs/specs/OPEN_QUESTIONS.md`. This page describes what is actually built and its limits.

## Supported formats

| Kind (detected from content) | Parser (`parser` / version recorded) | Output blocks | Not extracted |
|---|---|---|---|
| PDF | `pdf-native`: pypdfium2 5.15.2 with PDFium 159.0.8149 | One `paragraph` per text chunk of each page, `page_break` between pages; location `{page}` | Image-only pages (reported as `no_text_layer`); annotations, forms, attachments, JavaScript (never run or read) |
| DOCX | `docx`: python-docx 1.2.0 | `heading` (with `level`), `paragraph`, `list_item`, `table` (with `rows`); location `{paragraph}` or `{table_index}` | Headers, footers, footnotes, comments, text boxes, images, tracked-change history |
| HTML (importer pages only; F10) | `html-main-content`: beautifulsoup4 4.15.0 with `html.parser` | `heading`, `paragraph`, `list_item`, `table`, `code` (from `<pre>`); links in `attrs.links` (never followed; `javascript:`/`data:` links dropped) | Scripts, styles, `nav`, `header`, `footer`, `aside`, forms, embedded objects, images |
| Text (`.txt`, other text) | `text` (stdlib) | `paragraph` per blank-line-separated chunk; location `{line_start, line_end}` | — |
| Markdown (`.md`, `.markdown`) | `text`, `text_format=markdown` | ATX headings, list items, fenced `code` (with language), paragraphs. Never rendered to HTML | Setext headings, nested list structure, inline formatting |
| Code (`.py`, `.m`, `.c`, `.java`, … see `CODE_LANGUAGES`) | `text`, `text_format=code` | One `code` block with `language` and line range. Never executed | — |
| Captions (WebVTT, SRT) | `captions` (stdlib) | One `cue` per caption: location `{start_ms, end_ms}`, `attrs.speaker` from a `<v Name>` tag; formatting tags removed | Styling, positioning, NOTE/STYLE blocks |

- **Text, Markdown and code** share the detected kind `text`. The bytes cannot tell them apart, so the file's name picks the format. That is either the `source_name` argument or the `original_filename` on the file's oldest reference.
- **Images** become `needs_ocr`, since no OCR engine is enabled (F3).
- **Other recognised formats** (zip, legacy `.doc` OLE files, …) become `unsupported`.
- **Anything unrecognised** becomes `rejected`.

## Data flow

1. **Ingest:** `FileStore.ingest` stores the bytes and sniffs the content (`app/services/files/sniff.py`). It records `detected_kind` and `detected_mime` on `stored_files`.
   - Sniffing uses `filetype` magic numbers plus format checks: the `%PDF-` header; a zip containing `word/document.xml`, with macro-enabled packages refused; the OLE `EncryptedPackage` marker for password-protected Office files; UTF-8 or UTF-16-with-BOM text with no NUL characters; WebVTT and SRT starts; and HTML starts.
   - Names and declared types are never used here.
2. **Intake check:** callers then run `intake.check_declared_type(...)` (spec §5 step 3).
   - Uploads are refused on a type mismatch, on unrecognised content, or when the content is HTML.
   - Course resources are kept, but with `parse_allowed=False`.
   - Nothing calls this yet; uploads and the importer will.
3. **Extract:** `ExtractionService.extract(file_id, source_name=None, force=False)` (`app/services/extraction/service.py`):
   1. Reads the file's metadata from the FileStore and picks a parser (or a parse-free outcome for unsupported kinds).
   2. Builds a **fingerprint**: a SHA-256 of the parser name and version, the method, every limit, and (for text files) the format hint. Unless `force=True`, an earlier extraction of the same file with the same fingerprint and a status other than `failed` is returned with `reused=True`.
   3. Runs cheap preflight checks with no parsing: overall size, HTML size, and unsupported kinds.
   4. Runs the parser in a **separate worker process** (below). The worker gets the blob's read-only path from `FileStore.local_path`, an internal method that is never exposed.
   5. Writes one `extractions` row and its `extraction_blocks` in one transaction.
4. **Read:** `get`, `list_for_file`, `blocks(offset, limit)` and `active_extraction` (§4.3 rule, without pinning: there is no pin column yet).

Originals are never modified. `extractions.file_id` links each derivative to its source bytes, and `settings_json` records exactly how it was produced. When the last reference to a file is removed, its `stored_files` row goes, and the database cascades to all its extractions (corrections that point at an earlier extraction included) and their blocks (spec §4.2: deleted "with all its extractions").

## Status and warnings

`status` is one of `succeeded`, `partial`, `needs_ocr`, `empty`, `unsupported`, `failed`, `rejected` (spec §4). `empty` and `partial` are never success. Each warning in `warnings_json` is `{code, message, location?, details?}`.

| Code | Status | When |
|---|---|---|
| `encrypted` | `failed` | Password-protected PDF; password-protected Office file (OLE `EncryptedPackage`); zip entries with the encryption flag. Never decrypted, no password prompt |
| `malformed` | `failed` (or `rejected` for duplicate zip entries) | The parser cannot open or read the file; also used when a library raises unexpectedly (`details.error` has the exception type, never the content) |
| `truncated` | `failed` if nothing was read; `partial` otherwise | PDF without `%%EOF` near the end; zip with a missing directory or damaged entries |
| `unreadable_section` | `partial` | A PDF page that errors; a caption with a broken timestamp |
| `no_text_layer` *(D-023)* | `partial`, or `needs_ocr` when no page has text | A PDF page with no text layer; images |
| `math_extraction_unreliable` | unchanged | A page whose text is at least 2% (and at least 5 characters) math symbols, Greek letters or unmapped glyphs. A heuristic |
| `output_truncated` | `partial` | Total text reached `APP_EXTRACTION_MAX_CHARS`; what was read is kept |
| `line_truncated` *(added)* | `partial` | A text line over `APP_TEXT_MAX_LINE_CHARS` was cut |
| `limit_exceeded` | `rejected` | A preflight limit; `details.limit` names it |
| `macro_enabled` *(D-023)* | `rejected` | `.docm` or a package with `word/vbaProject.bin` |
| `unrecognized_format` *(D-023)* | `rejected` | Content matches no known kind |
| `unsupported_format` *(D-023)* | `unsupported` | Known format, no parser (zip, legacy `.doc`, …) |
| `timeout` *(D-023)* | `failed` | The worker exceeded `APP_EXTRACTION_TIMEOUT_SECONDS` and was killed |
| `worker_crashed` *(D-023)* | `failed` | The worker died or ran out of memory |
| `memory_limit_unavailable` *(D-023, E9)* | `failed` | On Linux or Windows, the worker could not apply its memory limit, so nothing was parsed (`details`: `limit`, `max`, `platform`) |

- **Completeness** is `pages_with_text / page_count` for PDFs and `1.0` for other files that succeeded. It is `null` where it can't be measured (empty, failed, or partial non-PDF output).
- **Recognition confidence** is always `null`: native extraction has none (spec §6).
- **`failed` results are never reused**, because a timeout or crash may be transient. A repeat call tries again.

## Limits (all `APP_*` settings, validated)

| Setting | Default | Checked before |
|---|---|---|
| `APP_UPLOAD_MAX_BYTES` / `APP_COURSE_RESOURCE_MAX_BYTES` | 50 MiB / 200 MiB | Ingest (while streaming). Extraction also refuses any file larger than the bigger of the two |
| `APP_PDF_MAX_PAGES` | 1,000 | Extracting any page |
| `APP_DOCX_MAX_ENTRIES` | 1,000 | Parsing any XML |
| `APP_DOCX_MAX_UNCOMPRESSED_BYTES` | 100 MiB (declared, then counted while inflating) | Parsing any XML |
| `APP_DOCX_MAX_COMPRESSION_RATIO` | 100:1 per entry | Parsing any XML |
| `APP_HTML_MAX_BYTES` | 10 MiB | Starting the worker |
| `APP_HTML_MAX_ELEMENTS` / `APP_HTML_MAX_DEPTH` | 200,000 / 512 | Building the tree (a streaming pre-pass counts them) |
| `APP_TEXT_MAX_LINE_CHARS` | 100,000 | Building blocks |
| `APP_EXTRACTION_MAX_CHARS` | 5,000,000 | Storing blocks |
| `APP_EXTRACTION_TIMEOUT_SECONDS` | 120 | Wall clock per parse |
| `APP_EXTRACTION_MEMORY_LIMIT_MB` | 2,048 | Parsing in the worker. Linux: address space (`RLIMIT_AS`); Windows: committed memory (Job Object); required on both, so the extraction fails if it can't be applied. Not enforced on macOS |
| `APP_WORK_DIR` | `./data/tmp` | Parser job folders live in `<work dir>/parse/<job>/` |

Changing a limit changes the fingerprint, so the next `extract` call creates a new extraction instead of reusing one made under different limits.

## Running parsers: process separation, not a sandbox

Each parse runs in a fresh `multiprocessing` **spawn** process (`app/services/extraction/worker.py`). This contains crashes, hangs and memory blow-ups so they can't take down the API.

**It is not a security sandbox.** The worker runs as the same user, with the same filesystem access. Protection against hostile files comes from the choice of parsers (maintained libraries; nothing executed; macros refused; XML entities not resolved) and from the limits.

What *is* applied:
- the timeout, after which the process is killed;
- a memory limit of `APP_EXTRACTION_MEMORY_LIMIT_MB`:
  - **Linux:** `RLIMIT_AS` (address space);
  - **Windows:** the worker puts itself in a Job Object with a per-process committed-memory limit;
  - on Linux and Windows the limit is **required** (D-023, E9). If it can't be applied (for example, Windows refusing a nested Job Object), the worker parses nothing and the extraction is `failed` with `memory_limit_unavailable`. Like every `failed` result, it is retried on the next call. Timeouts and size limits are not a substitute for memory protection. If an existing hard `RLIMIT_AS` is already lower than the setting, that stricter limit stays and counts as applied;
  - **macOS:** not enforced (`RLIMIT_AS` is accepted but ignored). macOS is unsupported for this target, and extraction there runs without a memory limit;
  - allocations past the limit raise `MemoryError`, recorded as `failed` with `worker_crashed`. A CI test checks this on Linux and Windows;
  - `ExtractionService(isolation="inline")` parses in the calling process without any of these protections. It is for tests only; the app always uses the worker;
- a best-effort network block: Python socket creation raises, but native code could bypass it, and none of the parsers use the network;
- a fresh working folder per job, removed afterwards; leftovers older than an hour are swept at app startup;
- least data: one read-only file path, the limits and the hints; no database, settings or keys.

The parent trusts the worker's pickled result. A file that achieved code execution in the worker could also tamper with that result, but such a file would already be running as the same user. This is part of why it's not a sandbox.

Logs contain file ids, kinds, statuses and warning codes, never document text.

## Dependencies and licences

Pinned in `backend/requirements.txt`. Audited on 2026-12-19 for the Linux (`manylinux`, x86_64) and Windows (`win_amd64`) wheels, extending the Windows audit in spec §7. Not legal advice.

| Package | Licence | Bundled native code | Notes |
|---|---|---|---|
| pypdfium2 5.15.2 | Apache-2.0 / BSD-3-Clause | `libpdfium.so` / `pdfium.dll` (PDFium 159.0.8149, BSD-3-Clause, plus the permissive third-party libraries listed in spec §7) | Linux build links `libgcc_s.so.1` **dynamically** from the system (GCC runtime exception); nothing GPL is bundled. Windows wheel audited in spec §7 |
| python-docx 1.2.0 | MIT | — | Parses XML with `resolve_entities=False` (test-guarded) |
| lxml 6.2.1 (required by python-docx) | BSD-3-Clause | **Statically links** libxml2 2.14.6 (MIT), libxslt 1.1.43 (MIT), zlib (zlib), and **GNU libiconv (LGPL-2.1)**, on both the Linux and Windows wheels (checked) | See the finding below |
| beautifulsoup4 4.15.0 | MIT | — | Uses the stdlib `html.parser` |
| soupsieve 4.1.5 (required by beautifulsoup4) | MIT | — | |
| typing_extensions 4.16.0 (required by python-docx) | PSF-2.0 | — | |
| filetype 1.2.0 | MIT | — | Pure Python |

**Finding: LGPL in the lxml wheels.** Installing from `pip` for local use creates no obligation. If the app is ever *distributed* with lxml bundled (for example a packaged installer), LGPL-2.1 obligations apply to libiconv:
- ship its licence and source (or a written offer);
- allow relinking;
- in addition to the notices already required for pypdfium2.

No distribution model or software licence has been chosen for the app. **Before the app is distributed in any bundled form, a separate licence compliance review is required.** lxml stays (D-023, E10). lxml can be built against a system libxml2 without libiconv, but that is not the wheel `pip` installs.

**Repeatable audit.** `backend/scripts/audit_dependencies.py` compares the installed extraction stack with the reviewed baseline in `backend/dependency-audit.json` and fails when any of these changes:
- a version, or its pin in `requirements.txt`;
- a declared licence;
- a dependency nobody has reviewed;
- the licence markers found inside a bundled binary on this platform. Today the only marker is `libiconv` in lxml, on both Linux and Windows.

It reads metadata and scans binaries as bytes; it never imports or runs them. CI runs it on Linux and Windows. After a person reviews a difference, `python scripts/audit_dependencies.py --update` records the new state. CI also runs `pip-audit` (2.10.1) against `requirements.txt` for known vulnerabilities (spec §8).

## Known limitations

- **Unresolved XML entities in DOCX** are dropped safely, but text after them in the same run can be lost (python-docx ignores entity nodes). Real Word files don't use custom entities.
- **PDF text order** follows PDFium's text layer. Multi-column layouts may interleave, and there is no layout analysis. Paragraph splitting only happens where PDFium reports blank lines, so most pages come out as one paragraph.
- **Blank pages** in a PDF count as pages without text, so the result is `partial` with `no_text_layer`.
- **HTML main content** comes from the first `<main>`, `[role=main]` or `<article>`, otherwise `<body>`.
- **Encrypted Office detection** sees only that the file is an encrypted OOXML package: Word, Excel or PowerPoint are all reported as an encrypted document.
- **Content sniffing runs at ingest.** Rows stored before this change keep `detected_kind='unknown'` (only test data existed then).
- **Concurrency:** one lock per (file, fingerprint) inside the process prevents duplicate work. Several processes are not coordinated (the same single-process assumption as the FileStore).
- **Platform:** CI runs the full suite on Linux (Python 3.11 and 3.13) and Windows (Python 3.13). That covers the spawned worker, timeout and kill, memory limit, job-folder cleanup and migrations. Two FileStore tests that count open file descriptors are skipped on Windows, which has no portable way to count them. macOS is not tested.

## Tests

CI (`.github/workflows/ci.yml`) runs on every pull request and every push to `main`:
- on `ubuntu-latest` (Python 3.11 and 3.13) and `windows-latest` (Python 3.13): `pip check`, `ruff check`, `ruff format --check`, `pytest` and the licence audit;
- on Linux: `pip-audit -r requirements.txt`.

To run the same checks locally, from `backend/` with the dev requirements installed:

```bash
python -m pip check
```

```bash
python -m ruff check . && python -m ruff format --check .
```

```bash
python -m pytest
```

```bash
python scripts/audit_dependencies.py --report
```

- **Test files:** extraction tests are in `tests/test_extraction.py`, intake checks in `tests/test_intake.py`, and the startup sweep in `tests/test_storage_startup.py`.
- **Fixtures:** they are synthetic and committed under `tests/fixtures/extraction/`. Regenerate them with `python tests/fixtures/extraction/make_fixtures.py`. The DOCX files embed a timestamp, so regenerating them changes their bytes but not their content.
- **Isolation:** every test uses a temporary database, storage folder and work folder. An autouse fixture also redirects `APP_DATABASE_URL`, `APP_STORAGE_DIR` and `APP_WORK_DIR`.
