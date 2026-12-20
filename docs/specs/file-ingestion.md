# Specification: File Ingestion, Parsing and OCR

**Issue:** #6 · **Parent:** #4 · **Status:** Approved at specification level (D-014 in `docs/DECISIONS.md`); not yet implemented
**Depends on:** application framework (#13), course importer (#5) · **Feeds:** AI summaries and Q&A (#7), grading (#8)

This document turns issue #6 into an implementable design. The owner answered the decisions in section 11 on PR #26 (recorded as D-014). Approval is at specification level only: it does not authorize implementing optional or deferred parts early.

> **Revision 2** addresses the owner review of #15: a file store contract shared with the importer (§4.1); deletion and retention, including reference-aware cleanup (§4.2); a precise active-extraction rule (§4.3); separate confidence and completeness, with raw engine values (§6); "process separation" instead of "isolation", with honest limits (§8); and limits enforced before expensive work (§5, §7).

## 1. What this layer does
It takes a file, either downloaded by the importer or uploaded by the user, and:
1. stores the original bytes, which never change afterwards;
2. works out what the file really is;
3. produces **derived, structured text** with locations (page, line, timestamp), a record of how it was produced, warnings and confidence;
4. keeps every extraction made for a file for as long as the file is kept, so reprocessing never destroys history (deletion is a separate, explicit act; see §4.2).

It does **not** summarize, answer questions or grade (#7, #8), and it never executes anything found in a file.

## 2. What the first course needs
Most choices below follow from MIT 18.01SC:
- **Course materials are mostly PDFs**: lecture notes, problem sets, solutions, exams and transcripts. They are typeset, so their text can be extracted natively without OCR, **but the mathematical notation extracts badly** (symbols come out jumbled or flattened, fractions and exponents lose their layout).
- **Captions are `.vtt`/`.srt` files**, about 1,400 of them in the 18.01SC package. They are the most reliable grounding for lecture summaries, because no video processing is involved (SPEC §7).
- **Student submissions for calculus** will often be photos or scans of handwritten math. Local OCR engines handle handwriting and equations poorly. That is a real limitation the design has to state honestly rather than hide.

## 3. Formats and tiers
Answers open question 1.

| Tier | Formats | Extraction |
|---|---|---|
| **1: first usable release** | PDF with a text layer · DOCX · HTML course pages from the importer · TXT · Markdown · source code (`.py .js .ts .java .c .cpp .h .m .r .jl .sql .sh`) · captions (`.vtt`, `.srt`) | Native extraction |
| **2** | Images (PNG, JPEG, WebP) · scanned PDFs (pages with no text layer) | Through the OCR adapter (section 6) |
| **3: later** | Jupyter `.ipynb` · PPTX · HEIC · LaTeX source `.tex` · handwriting through vision models as a first-class path | Separate decisions |

Some files are **refused** at intake: executables and scripts meant to run on Windows (`.exe .dll .bat .cmd .ps1 .msi .vbs .lnk`), macro-enabled Office files (`.docm .xlsm .pptm`), archives as submissions (`.zip .7z .rar`), and HTML **as an upload or submission**. They are refused with a clear reason. HTML is accepted only from the importer (course pages and the `content` field of OCW `data.json`), where it arrives with its source URL and is never rendered as-is (decision F10). Course archives are handled only by the importer's own zip reader.

## 4. Data model
These are proposed models, delivered as Alembic migrations.

**`stored_files`**: each original file, stored once.
`id`, `sha256` (unique), `size_bytes`, `detected_mime`, `detected_kind` (`pdf`/`docx`/`html`/`text`/`code`/`captions`/`image`/`unknown`), `storage_relpath`, `created_at`.
The file itself lives in a content-addressed store: `data/storage/blobs/<sha256[0:2]>/<sha256[2:4]>/<sha256>`. It is written as a temporary file, hashed, then renamed into place, and the application never opens it for writing again.

**References to files:** `resources.file_id` (course materials, #5), `submission_files.file_id` (#8) and `user_uploads.file_id` (other user material). Each reference keeps its own `original_filename`, `declared_mime` and context. **The same bytes are stored once while every course or submission association stays separate** (#6 architecture note).

> This replaces the per-resource folder layout proposed in the first revision of the importer spec (#5, section 6). If both specs are approved, the importer writes through this store. The difference matters only for implementation order, not for importer behavior.

**`extractions`**: one row per extraction attempt. Reprocessing never removes earlier rows; they are removed only when the file itself is purged (§4.2).
`id`, `file_id`, `parser` (e.g. `pdf-native`, `vtt`, `ocr-rapidocr`, `manual`), `parser_version`, `method` (`native`/`ocr`/`vision`/`manual`), `status`, `page_count`, `pages_with_text`, `char_count`, `completeness` (see §6), `recognition_confidence_raw` and `recognition_confidence_source` (see §6), `warnings_json`, `settings_json` (e.g. OCR language, engine options), `external_processing_json` (provider, model and a record of consent, when anything left the machine), `metadata_json` (document metadata reported by the parser; never the DOCX author; D-023 E2), `fingerprint` (SHA-256 of parser name and version, method and limits, used to reuse identical work; D-023 E3), `based_on_extraction_id` (for manual corrections), `created_at`, `finished_at`. `file_id` and `based_on_extraction_id` cascade on delete, so purging a file removes all its extractions, corrections and blocks (D-023 E4).

`status` is one of:
- `succeeded`: text was extracted with no material warnings;
- `partial`: some pages or sections could not be read (warnings say which);
- `needs_ocr`: no text layer was found and no OCR engine is configured;
- `empty`: the parser ran and found no text;
- `unsupported`: the format is recognized but there is no parser for it yet;
- `failed`: an error, recorded in the warnings (for example `encrypted` or `malformed`, below);
- `rejected`: the file failed validation.

`empty` and `partial` are **never** reported as success (functional requirement 9).

Each problem has its own warning code, so the UI and tests can tell cases apart even when they share a status:

| Case | Status | Warning code |
|---|---|---|
| No text found | `empty` | — |
| Password-protected or encrypted (PDF, DOCX) | `failed` | `encrypted` (never decrypted, no password prompt in v1) |
| Corrupt or unparseable file | `failed` | `malformed` |
| Truncated file (unexpected end of data) | `partial` if some pages or sections were read, otherwise `failed` | `truncated` |
| Some pages or sections unreadable | `partial` | `unreadable_section` with the location |
| Output over the extraction limit | `partial` | `output_truncated` |
| Over a size, page or complexity limit before parsing | `rejected` | `limit_exceeded` with the limit name |
| Format known but no parser yet | `unsupported` | `unsupported_format` |
| Content not recognized as any format | `rejected` | `unrecognized_format` |
| Macro-enabled document (`.docm`, `vbaProject.bin`) | `rejected` | `macro_enabled` |
| PDF page without a text layer | `partial`, or `needs_ocr` if no page has text | `no_text_layer` |
| Parser exceeded its time limit | `failed` | `timeout` |
| Parser process died or ran out of memory | `failed` | `worker_crashed` |
| Required parser memory limit could not be applied (Linux, Windows) | `failed` | `memory_limit_unavailable` (nothing is parsed) |

The codes from `unsupported_format` down were added by D-023: E5 approved six of them, and `memory_limit_unavailable` implements the E9 clarification.

**`extraction_blocks`**: the normalized content (open question 3).
`id`, `extraction_id`, `sequence`, `block_type`, `text`, `location_json`, `confidence` (nullable), `attrs_json`.

| `block_type` | `location_json` | `attrs_json` |
|---|---|---|
| `heading` | `{page, bbox?}` or `{paragraph}` | `{level}` |
| `paragraph`, `list_item` | `{page, bbox?}` · `{paragraph}` · `{line_start, line_end}` | — |
| `table` | `{page}` · `{table_index}` | `{rows: [[cell, …], …]}`; `text` holds a readable fallback |
| `code` | `{line_start, line_end}` | `{language}` |
| `equation` | `{page, bbox?}` | `{latex?, source: "vision" \| "manual" \| "native-guess"}` |
| `cue` (captions) | `{start_ms, end_ms}` | `{speaker?}` |
| `image` | `{page, bbox?}` | `{described: false}`; image description belongs to #7 |
| `page_break` | `{page}` | — |

Equations: native PDF extraction cannot recover reliable math. When a page looks math-heavy (many symbol characters, or many characters from math fonts), the parser adds a `math_extraction_unreliable` warning for that page. LaTeX appears **only** when it came from a vision model or a manual correction, and `attrs.source` always says which. Text from the parser is never presented as if it were authoritative LaTeX.

**Choosing which extraction to use:** see §4.3.

### 4.1 The file store (shared with the importer)
One service, `FileStore` in `backend/app/services/files/`, owns everything about stored bytes. The importer (#5), submissions (#8) and uploads all go through it; no other code writes to `data/storage/`.

| `FileStore` owns | Others own |
|---|---|
| Writing blobs (temporary file → SHA-256 → rename), size limits while streaming | Their own records (`resources`, `submission_files`, `user_uploads`) |
| `stored_files` rows: hash, size, detected type, storage path | Context of a use: source URL, licence, course or assignment links (on their own records, e.g. `resources.source_url`) |
| `file_references` rows, including each use's original filename and declared MIME type | — |
| Deduplication by hash | Deciding *when* to add or remove a reference |
| Reference bookkeeping and blob cleanup (§4.2) | — |

```python
class FileStore:
    # Bytes only: streams, enforces max_bytes, hashes, deduplicates.
    def ingest(self, source, *, max_bytes) -> IngestResult: ...   # §5 intake
    # Per-use metadata lives on the reference; both run in the caller's transaction.
    def add_reference(self, session, file_id, owner: FileOwnerRef, *,
                      original_filename=None, declared_mime=None) -> None: ...
    def remove_reference(self, session, file_id, owner: FileOwnerRef) -> bool: ...
    def get(self, file_id) -> StoredFileInfo: ...
    def open(self, file_id) -> BinaryIO: ...   # read-only
    def verify(self, file_id) -> VerifyStatus: ...
    def collect_garbage(self, *, min_age) -> GcReport: ...  # §4.2
```

`ingest` owns the bytes; the reference owns per-use metadata. Callers pass the applicable size limit (`APP_UPLOAD_MAX_BYTES` or `APP_COURSE_RESOURCE_MAX_BYTES`) as `max_bytes`. Source URLs are not FileStore data: they stay on the owning record (for the importer, `resources.source_url`). Implementation details, failure windows and recovery: `docs/STORAGE.md`.

References are recorded in **`file_references`** (`file_id`, `owner_type`, `owner_id`, `original_filename`, `declared_mime`, `created_at`), so cleanup can see every live use of a blob regardless of which feature created it. The importer spec (#5, revision 2) uses this interface for all its storage.

### 4.2 Deletion and retention
Users must be able to remove their material and know what happens to it. Deletion is always an explicit user action, in two steps:

| Step | What happens | Reversible |
|---|---|---|
| **Move to trash** (default "Delete") | The course, submission or upload is hidden everywhere and excluded from search and AI context. Nothing is removed yet. | Yes, "Restore" from Settings → Trash |
| **Delete permanently** (from the trash, or "Empty trash") | Its reference rows are removed. Any blob no longer referenced by anything is deleted with all its extractions and blocks. | No |

- **Reference-aware cleanup:** a blob is deleted only when it has **no remaining references**, checked inside the same transaction that removes the last reference. Identical files used by two courses survive deleting one of them.
- **Academic records** (evaluations, reviews, the audit log; grading spec #8) are not removed by database cascades. Foreign keys from these records use `RESTRICT`, so deleting rows by accident fails loudly. Permanent deletion of a submission goes through one service function. It removes the submission's files and extractions, and replaces its evaluations' content (rationales, evidence quotes, feedback) with a **tombstone** that keeps only the assignment, date, basis labels and score or verdict summary, plus "content deleted by user on <date>". The audit log records the deletion without content.
- **What is never kept silently:** after permanent deletion, no copy of the uploaded bytes or extracted text remains in the database or in `data/storage/`. The Trash page says exactly what will be kept as a tombstone.
- **Retention otherwise:** while a file is not deleted, all its extractions are kept. A user can delete individual old extractions of a file, except the active or pinned one and any extraction an evaluation or summary refers to (the UI explains why it can't be deleted).
- **Garbage collection** also runs at startup to remove blobs left by an interrupted write (temporary files) or with zero references after a crash.

### 4.3 Active extraction
Consumers (#7, #8) use a file's **active extraction**, chosen by this rule (first match wins):

1. The **pinned** extraction, if the user pinned one (`stored_files.pinned_extraction_id`).
2. The **newest `manual`** extraction, because the user corrected the text on purpose.
3. Among the remaining extractions with status `succeeded` or `partial`, the best by:
   1. status: `succeeded` before `partial`;
   2. then higher `completeness`;
   3. then newer `created_at`.
4. Otherwise **none**: the file has no usable text, and consumers show "No usable text" with the reason from the latest attempt.

Consequences: reprocessing that ends `partial`, `failed`, `empty` or `needs_ocr` **never replaces** an existing `succeeded` extraction. A new `succeeded` extraction becomes active over an older `succeeded` one. The UI shows which extraction is active and why ("pinned", "your correction", "best result"), and offers "Use this one" (pin) and "Unpin".

Consumers always record the extraction ID they used, so later reprocessing never changes the record of what an AI summary or a grade was based on.

**Search** (answers open question 4): start with **SQLite FTS5** over `extraction_blocks.text` for active extractions. FTS5 is built into the SQLite that ships with Python (checked: SQLite 3.53 in the development container; python.org Windows builds are expected to include it, to be confirmed on a Windows machine). The app checks for it at startup and turns search off with a visible warning if it is missing. Embeddings and semantic search belong to #7 and can be added later without changing this schema.

## 5. Intake and validation
Every file goes through the same intake path, whether it was uploaded or imported:

1. **Size limit**, checked while streaming, before the whole file is accepted. Configurable defaults: 50 MiB per upload (`APP_UPLOAD_MAX_BYTES`), 200 MiB per course resource (`APP_COURSE_RESOURCE_MAX_BYTES`).
2. **Content sniffing** with `filetype` (magic bytes), plus specific checks: `%PDF-` header; DOCX is a zip containing `word/document.xml`; text must be valid UTF-8 (or UTF-16 with a BOM) with no NUL bytes; captions must start with `WEBVTT` or match the SRT pattern.
   **Ambiguity:** if the checks disagree (for example magic bytes say zip but the name says `.pdf`, or a file matches no kind), the file is treated as the *more restrictive* outcome: refused for uploads, `rejected` for course resources. Text and code are both plain text, so choosing between them never affects safety; the extension decides the language label.
3. **Consistency check:** the declared extension and MIME type must agree with the detected kind. A **mismatch is refused** for uploads (e.g. a `.pdf` that is really a zip). Course resources with a mismatch are kept and marked `rejected` for parsing, with the reason recorded.
4. **Names and paths:** the storage path is derived from the SHA-256 only. The original filename is metadata, shown escaped and never used as a path. This removes path traversal entirely (functional requirement 7).
5. **Deduplication:** a matching hash reuses the existing `stored_files` row and adds a new reference.

## 6. OCR and vision
Answers open question 2.

There is one interface, so the engine can be replaced:

```python
class OcrEngine(Protocol):
    name: str
    version: str
    is_local: bool
    def recognize(self, image: Image, *, languages: list[str]) -> list[OcrLine]: ...  # text, bbox, confidence
```

| Engine | Local | Install on Windows | Quality on our content |
|---|---|---|---|
| `none` (default) | — | — | Scanned pages and images become `needs_ocr`, and the UI says so plainly |
| `rapidocr` (Apache-2.0) | yes | `pip install` only; it runs on ONNX Runtime with no separate program to install | Good on printed text. Poor on handwriting and equations |
| `tesseract` (Apache-2.0) | yes | Needs the separate Tesseract program installed | Good on printed text. Poor on handwriting and equations |
| `vision` (through the #7 AI adapter) | no | API key | By far the best on handwriting and math, and can output LaTeX. **Sends the image to a provider** |

**Recommendation:** ship with `none` as the default and offer **RapidOCR as the optional local engine**, because it installs with `pip` and needs nothing else on Windows. Add the `vision` route when #7 lands.

For handwritten calculus submissions, the UI should state clearly that local OCR is not reliable for handwriting or equations. It should suggest either typed answers (Markdown with LaTeX) or the vision route.

**Consent for external processing** (security requirement): a file is never sent to an external OCR or vision provider unless (a) the setting `allow_external_file_processing` is on, *and* (b) the user confirms for that file or submission, with the provider and model named. The confirmation is stored in `extractions.external_processing_json`. Nothing is sent automatically in the background.

**Completeness and confidence are separate measures:**

- **Completeness** answers "how much of the file did we get text from?": `pages_with_text / page_count` for PDFs (1.0 for single-unit files that produced text). It does not depend on any engine and is comparable across extractions of the same file.
- **Recognition confidence** answers "how sure was the engine about the text it produced?". It exists only for OCR and vision. Engine scores are **not calibrated probabilities and are not comparable between engines**, so:
  - the raw value is stored with its source (`recognition_confidence_raw`, `recognition_confidence_source` = engine name and version), per line in block `confidence` and per page in the warnings;
  - the warning threshold is **per engine** (configuration, e.g. `rapidocr: 0.6`, `tesseract: 60` on its 0–100 scale), chosen from testing, and documented as a heuristic for flagging pages to check, not as a probability of correctness;
  - a page below its engine's threshold gets a `low_confidence_page` warning. The extraction keeps the *lowest* page value, so one unreadable page cannot be averaged away;
  - values from different engines are never averaged or compared with each other. The active-extraction rule (§4.3) uses status and completeness, not engine confidence.
- Native extraction has no recognition confidence (null). Its known weakness, mathematical notation, is reported through the `math_extraction_unreliable` warning instead.

## 7. Parsers
There is a registry, so new formats are added in one place:

```python
class Parser(Protocol):
    name: str
    version: str
    kinds: frozenset[str]          # detected_kind values it handles
    def parse(self, path: Path, *, limits: Limits, ocr: OcrEngine | None) -> ParseOutput: ...
```

| Kind | Library | Notes |
|---|---|---|
| PDF | **`pypdfium2`** (BSD-3/Apache-2.0) | Text per page with positions; renders pages to images for OCR. A page with no text gets OCR or becomes part of `needs_ocr`. Embedded JavaScript and attachments are never run or extracted. A file that fails to open, or reports an impossible page count, is `failed` with the parser's error. |
| DOCX | `python-docx` (MIT) | Paragraphs, headings, tables. `.docm` is refused. The zip is checked *before* parsing (below). python-docx 1.2.0 parses XML with entity resolution turned off (`resolve_entities=False`, checked in its source); a regression test keeps it that way. |
| Text, Markdown | stdlib | Markdown headings become `heading` blocks. Markdown is never rendered to HTML here. |
| Code | stdlib | One `code` block with line locations; language from the extension. Never executed. |
| Captions | stdlib (a small parser) | One `cue` block per caption, with timestamps; formatting tags removed. |
| HTML (importer only) | `beautifulsoup4` with the built-in `html.parser` (the importer's choice, D7) | Conservative main-content extraction: `script`, `style`, `nav`, `header`, `footer`, forms and embedded objects are dropped; headings, paragraphs, list items and tables become blocks; links are kept in `attrs_json` (`{href}`) and never followed. The source URL is on the reference row. The HTML is never rendered or executed; where the UI shows formatted course text, it uses the importer's `nh3`-sanitized copy (#5). |
| Images | Pillow | Dimensions are read from the header (`Image.open` does not decode pixels) and checked *before* decoding. EXIF orientation fixed, then sent to the OCR engine. |

**Limits enforced before expensive work:**

| Input | Checked before | Limit (configurable) |
|---|---|---|
| Any file | Accepting the upload | Size while streaming (§5) |
| PDF | Rendering or extracting pages | Page count ≤ 1,000. For OCR, render size is computed from each page's dimensions first: at most 300 DPI and 40 megapixels per page, scaling DPI down to fit |
| DOCX | Parsing any XML | Entry count ≤ 1,000; total declared uncompressed size ≤ 100 MB; compression ratio ≤ 100:1 per entry; no encrypted entries; no duplicate names. Actual bytes are counted while inflating |
| Images | Decoding pixels | Width × height ≤ 40 megapixels from the header; Pillow's `DecompressionBombError` is turned into a refusal, never just a warning |
| Text, code, captions | Building blocks | Size limit above; lines over 100,000 characters are truncated with a warning |
| HTML | Building blocks | Size ≤ 10 MB; at most 200,000 elements, counted while parsing; deeper than 512 levels is `rejected` |
| Any extraction | Storing blocks | Total extracted text ≤ 5 million characters; beyond that the extraction stops, keeps what it has and is `partial` with `output_truncated` |

**PyMuPDF vs pypdfium2 (decision F2):** `docs/ARCHITECTURE.md` currently lists PyMuPDF. PyMuPDF is licensed **AGPL-3.0** (or commercially), and that obligation applies if the project is ever distributed. `pypdfium2` gives the text, positions and page rendering we need under BSD/Apache. The repository has no LICENSE file yet, so the owner should choose deliberately. The owner chose pypdfium2 (F2), on condition that the bundled binaries are audited too, not just the Python wrapper.

**Licence audit of pypdfium2 and its bundled PDFium** (first pass, 2026-12-18, on the `pypdfium2-5.15.2-py3-none-win_amd64` wheel; not legal advice):
- The wheel contains one native library, `pypdfium2_raw/pdfium.dll` (PDFium build 159.0.8149, built from source by the pypdfium2 project). It imports only Windows system DLLs (`KERNEL32`, `USER32`, `GDI32`, `ADVAPI32`), so no compiler runtime (such as libgcc) is bundled on Windows.
- pypdfium2 itself is Apache-2.0 / BSD-3-Clause; its documentation and examples are CC-BY-4.0. PDFium is BSD-3-Clause.
- Third-party components shipped inside the binary, with their licence texts in the wheel's `BUILD_LICENSES/`: FreeType (FreeType Project License, the non-copyleft option of its dual licence), HarfBuzz, Little CMS, fast_float, simdutf (MIT-style), ICU (Unicode licence), libjpeg-turbo (IJG + BSD), OpenJPEG (BSD-2), libpng, libtiff, zlib, Abseil and Highway (Apache-2.0), Dragonbox (Apache-2.0 with LLVM exception, or Boost), and Anti-Grain Geometry 2.3 (permissive notice). All permissive; none is copyleft.
- Copyleft appears only in builds this project would not use on Windows: the musl-Linux wheels link libgcc/libstdc++ (GPL with the GCC runtime exception). The V8/XFA licences in the folder belong to optional builds that are not in this wheel.
- **Obligation:** if the application is ever distributed with pypdfium2 bundled (for example a packaged installer), all of these notices must be shipped with it (`THIRD_PARTY_NOTICES`). Using it from `pip` in a local checkout creates no extra obligation.
- **Re-check** whenever the pinned pypdfium2 version changes, and on each platform wheel actually used, because PDFium's dependencies change over time (the pypdfium2 maintainers say the same).

## 8. Running parsers safely
- **Process separation, not a sandbox.** Parsing runs in a **separate worker process** (`multiprocessing` with the `spawn` start method, which works the same on Windows) with a time limit (120 s per file, configurable). This **contains crashes, hangs and memory blow-ups** so they cannot take down the API: the process is killed on timeout and the extraction is marked `failed` with the reason `timeout`.

  It is **not a security sandbox.** The worker runs as the same user as the app, with the same filesystem and network access. The protection against malicious files comes from the choice of parsers (maintained libraries, nothing executed, macros refused) and from the limits above. Stronger OS isolation (restricted tokens or AppContainers on Windows, seccomp or namespaces on Linux) is out of scope for now. It would be reconsidered if a parser with a worse security record were ever needed.

  Containment measures that *are* applied:
  - **Least data:** the worker gets a read-only path to one blob and returns blocks to the parent through the process pipe. It never receives database access, API keys or settings beyond its limits.
  - **Restricted working directory:** each job runs in a fresh temporary directory under `data/tmp/parse/<job_id>/`, deleted when the job ends, whether it succeeds, fails or times out (and swept at startup).
  - **No network, best effort:** before parsing, the worker replaces Python's socket creation with a function that raises an error. This stops accidental network use by Python code, but native code inside a library could bypass it. None of the chosen parsers use the network.
  - **Limits:** time, page, pixel and size limits as above, plus a memory limit (default 2 GB, `APP_EXTRACTION_MEMORY_LIMIT_MB`; D-023 E9):
    - **Linux:** an address-space limit, `RLIMIT_AS`.
    - **Windows:** a Job Object with a per-process committed-memory limit.
    - On both, the limit is required. If it cannot be applied, the worker parses nothing and the extraction is `failed` with `memory_limit_unavailable`. Time and size limits are not treated as a substitute for memory protection.
    - **macOS:** no memory limit is enforced, and macOS is unsupported for this target.
- **Resource limits:** at most 1,000 PDF pages per file, 200 pages sent to OCR per run, the image pixel cap above, and the memory limit on Linux and Windows (D-023 E9).
- **Jobs:** extraction jobs use the same in-process job worker as the importer (#5, decision D3), with job state in SQLite. Imports queue extraction for downloaded resources automatically. A submission's extraction starts as soon as it is uploaded.
- **No content in logs:** logs include file IDs, sizes, types and errors, never document text.
- **Patched dependencies:** pinned versions, plus `pip-audit` in the development checks.

## 9. Reprocessing and correction
- **Reprocess** (after a parser upgrade, or with another engine): creates a new `extractions` row. Older rows stay, and the active-extraction rule picks the new one only if it is at least as good (`succeeded` beats `partial` beats anything else). Otherwise the user decides.
- **Manual correction:** the user edits the extracted text in the UI. This creates a `method = manual` extraction with `based_on_extraction_id` set. Blocks are copied and edited, keeping their locations where possible. The original extraction is never modified.
- **What the user sees** (SPEC §9): each file shows its extraction status, warnings (low-confidence pages, unreadable pages, unreliable math), and actions to "View text", "Reprocess", "Run OCR" and "Correct".

## 10. API (summary)
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/uploads` | Multipart upload → intake → `{file_id, reference_id, extraction_job}` |
| `GET` | `/api/files/{id}` | Metadata and extraction history |
| `GET` | `/api/files/{id}/content` | The original bytes (with `Content-Disposition`, `X-Content-Type-Options: nosniff`) |
| `GET` | `/api/extractions/{id}` | Status, warnings and blocks (paginated) |
| `POST` | `/api/files/{id}/extractions` | Reprocess: `{parser?, ocr_engine?, external_consent?}` |
| `POST` | `/api/extractions/{id}/corrections` | Create a manual extraction |
| `PUT` | `/api/files/{id}/pinned-extraction` | Pin or unpin |
| `GET` | `/api/search?q=&course_id=` | Full-text search over active extractions |

## 11. Decisions
Answered by the owner on PR #26 and recorded as D-014 in `docs/DECISIONS.md`.

| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| F1 | Formats in the first release (open question 1) | Tier 1 in section 3 (PDF text, TXT, Markdown, code, captions). DOCX and OCR in tier 2. | **Accepted, then amended by F10.** |
| F2 | PDF library | `pypdfium2` instead of the AGPL-licensed PyMuPDF. Update `docs/ARCHITECTURE.md`. | **Accepted, with a condition:** also audit the licensing of the pypdfium2 package and its bundled PDFium binaries, not just the Python wrapper (first audit in §7). |
| F3 | Default local OCR engine (open question 2) | None enabled by default. RapidOCR as the optional local engine. Vision through #7 with per-file consent. | **Accepted.** |
| F4 | How tables, equations, handwriting and code are represented (open question 3) | The block schema in section 4. Math as LaTeX only from vision or manual input, always labelled with its source. | **Accepted.** |
| F5 | Search index (open question 4) | SQLite FTS5 now. Semantic search deferred to #7. | **Accepted.** |
| F6 | Shared file store | Yes: a content-addressed store owned by `FileStore` (§4.1), used by the importer, submissions and uploads. The importer spec (revision 2) already uses it. | **Accepted.** |
| F7 | Running parsers | Process separation with time, page, pixel and size limits and the containment measures in §8. Explicitly not a sandbox. | **Accepted.** |
| F8 | Deletion and retention | Trash, then explicit permanent deletion; reference-aware blob cleanup; academic records tombstoned rather than cascaded away (§4.2). | **Accepted.** Originals stay immutable and extraction provenance is preserved. |
| F9 | Active extraction | The rule in §4.3. A worse reprocessing result never replaces a successful one. | **Accepted.** |
| F10 | Tier-1 formats for Phase 0 (prompted by issue #30) | Tier 1 = the union of F1 and issue #30: PDF, DOCX, HTML course pages from the importer, TXT/Markdown, captions and code. HTML uploads and submissions stay refused. | **Accepted** (owner, 2026-12-18). |

**Implementation decisions for #30**, approved by the owner on 2026-12-20 and recorded as D-023 in `docs/DECISIONS.md`. They add detail to the decisions above and change none of them. What was built is described in `docs/EXTRACTION.md`.

| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| E1 | Scope of #30 | PDF, DOCX and importer HTML. Text, Markdown, code and captions follow in #37 / PR #38, and are `unsupported` until then. | **Accepted.** |
| E2 | Document metadata | `extractions.metadata_json` for parser-reported metadata; never the DOCX author. | **Accepted.** |
| E3 | Reusing identical work | `extractions.fingerprint`: a SHA-256 of parser name and version, method and limits. Reuse the latest matching non-`failed` extraction unless forced. Failed results are retried; `force=True` creates a new record. | **Accepted.** |
| E4 | Deleting derivatives | Extractions and blocks cascade with their stored file. Academic records referencing extractions use `RESTRICT`. | **Accepted.** |
| E5 | Warning codes | `no_text_layer`, `macro_enabled`, `unrecognized_format`, `unsupported_format`, `timeout`, `worker_crashed` (table in §4). | **Accepted.** |
| E6 | Settings | `APP_WORK_DIR` (default `./data/tmp`; jobs in `parse/<job>/`) and the validated limits and defaults in `docs/EXTRACTION.md`. | **Accepted.** |
| E7 | Parser file access | Internal `FileStore.local_path(file_id)` with integrity checks; never exposed through an API. | **Accepted.** |
| E8 | Content sniffing | `filetype` plus the format checks of §5. An encrypted Office file is kind `docx`, MIME `application/x-encrypted-ooxml`, reported `encrypted`. | **Accepted.** |
| E9 | Worker memory limit | `RLIMIT_AS` on Linux, a Job Object memory limit on Windows, none on macOS. If the limit can't be set, keep parsing. | **Accepted with a change:** on Linux and Windows, fail safely (`memory_limit_unavailable`) instead of parsing without the limit. macOS is unsupported for this target (§8). |
| E10 | lxml / GNU libiconv (LGPL-2.1) | Keep lxml, document the finding, and run the repeatable audit in CI. | **Accepted.** A separate compliance review is required before distributing a bundled application. |

**Implementation notes for #37 (pending owner answers to T1–T2 in `OPEN_QUESTIONS.md`):**
- `Parser.parse` takes a `hints` argument next to `limits` and `ocr`: plain / Markdown / code, and the language for code. It is chosen from the file's name, the only signal, since the bytes can't tell these formats apart. It is part of the extraction fingerprint.
- Text lines longer than `APP_TEXT_MAX_LINE_CHARS` (default 100,000) are cut, with the warning `line_truncated` (status `partial`).

`ARCHITECTURE.md` now lists pypdfium2 (F2). Implementation order (first in the overall order, per D-021): `FileStore`, `stored_files`, `file_references` and intake (issue #29) → tier-1 parsers and blocks: PDF, DOCX, HTML (issue #30), then text, Markdown, code and captions (issue #37) → extraction jobs and API → file view in the UI → FTS search → OCR adapter.

## 12. Testing
Fixtures are generated in the tests; no copyrighted course files are committed:
- PDFs made with a small generator: text only, a text layer on some pages but not others, a page with no text layer, a math-heavy page, a 0-page PDF, a truncated or corrupted PDF, a PDF with embedded JavaScript (it must be ignored).
- DOCX files built with `python-docx`: headings and tables, an empty document, a zip bomb (refused), a `.docm` (refused).
- Captions: valid VTT and SRT files, malformed timestamps, empty files.
- HTML (importer only): a synthetic OCW-like page with navigation and scripts (only main content kept), a page with nested tables, an over-deep or over-large document (`rejected`), links kept as attributes and never fetched; an HTML file offered as an upload is refused.
- Distinct outcomes: an encrypted PDF and DOCX (`encrypted`), a truncated PDF (`truncated`), a document over the output cap (`output_truncated`).
- Text: UTF-8, UTF-16 with BOM, binary content disguised as `.txt` (refused), an extension that doesn't match the content (refused).
- Images: a small rendered text image (only when OCR is installed; otherwise the test checks for `needs_ocr`), an oversized image (refused), EXIF rotation.
- Behaviour: originals are unchanged after parsing (hash checked); reprocessing keeps history; manual corrections; uploads with path-traversal filenames; external processing refused without consent; FTS search returning block locations.
- Active extraction: each rule in §4.3, including a `partial` reprocess not replacing a `succeeded` one, pinning and unpinning, and a manual correction taking over.
- Deletion: trash and restore; permanent deletion removes blobs with no references but keeps a blob still used by another course; evaluation tombstones; deleting a submission row directly fails because of `RESTRICT`; startup garbage collection after a simulated crash.
- Limits before work: a PDF with an absurd page count, a page whose render would exceed the pixel cap (DPI scaled down), a DOCX zip bomb rejected from its central directory alone, a DOCX with an XML entity expansion attempt (entities not resolved), an image header claiming 100,000 × 100,000 pixels refused without decoding, ambiguous sniffing results.
- Containment: a parser that hangs is killed at the time limit and its temporary directory removed; a parser that tries to open a socket fails.
- Confidence: per-engine thresholds; raw values stored with their source; completeness computed independently of the engine.
