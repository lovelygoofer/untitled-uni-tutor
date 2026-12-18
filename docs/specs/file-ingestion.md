# Specification: File Ingestion, Parsing and OCR

**Issue:** #6 · **Parent:** #4 · **Status:** Proposed, awaiting owner approval
**Depends on:** application framework (#13), course importer (proposed in #14) · **Feeds:** AI summaries and Q&A (#7), grading (#8)

This document turns issue #6 into an implementable design. Section 11 lists the decisions the owner needs to make.

## 1. What this layer does
It takes a file, either downloaded by the importer or uploaded by the user, and:
1. stores the original bytes, which never change afterwards;
2. works out what the file really is;
3. produces **derived, structured text** with locations (page, line, timestamp), a record of how it was produced, warnings and confidence;
4. keeps every extraction ever made, so reprocessing never destroys history.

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
| **1: first usable release** | PDF with a text layer · TXT · Markdown · source code (`.py .js .ts .java .c .cpp .h .m .r .jl .sql .sh`) · captions (`.vtt`, `.srt`) | Native extraction |
| **2** | DOCX · images (PNG, JPEG, WebP) · scanned PDFs (pages with no text layer) | DOCX natively; images and scanned pages go through the OCR adapter (section 6) |
| **3: later** | Jupyter `.ipynb` · PPTX · HEIC · LaTeX source `.tex` · handwriting through vision models as a first-class path | Separate decisions |

Some files are **refused** at intake: executables and scripts meant to run on Windows (`.exe .dll .bat .cmd .ps1 .msi .vbs .lnk`), macro-enabled Office files (`.docm .xlsm .pptm`), archives as submissions (`.zip .7z .rar`), HTML. They are refused with a clear reason. Course archives are handled only by the importer's own zip reader.

## 4. Data model
These are proposed models, delivered as Alembic migrations.

**`stored_files`**: each original file, stored once.
`id`, `sha256` (unique), `size_bytes`, `detected_mime`, `detected_kind` (`pdf`/`docx`/`text`/`code`/`captions`/`image`/`unknown`), `storage_relpath`, `created_at`.
The file itself lives in a content-addressed store: `data/storage/blobs/<sha256[0:2]>/<sha256[2:4]>/<sha256>`. It is written as a temporary file, hashed, then renamed into place, and the application never opens it for writing again.

**References to files:** `resources.file_id` (course materials, #5), `submission_files.file_id` (#8) and `user_uploads.file_id` (other user material). Each reference keeps its own `original_filename`, `declared_mime` and context. **The same bytes are stored once while every course or submission association stays separate** (#6 architecture note).

> This replaces the per-resource folder layout proposed in the importer spec (#14, section 6). If both specs are approved, the importer writes through this store. The difference matters only for implementation order, not for importer behavior.

**`extractions`**: one row per extraction attempt, kept forever.
`id`, `file_id`, `parser` (e.g. `pdf-native`, `vtt`, `ocr-tesseract`, `manual`), `parser_version`, `method` (`native`/`ocr`/`vision`/`manual`), `status`, `page_count`, `char_count`, `confidence` (0–1, nullable), `warnings_json`, `settings_json` (e.g. OCR language, engine options), `external_processing_json` (provider, model and a record of consent, when anything left the machine), `based_on_extraction_id` (for manual corrections), `created_at`, `finished_at`.

`status` is one of:
- `succeeded`: text was extracted with no material warnings;
- `partial`: some pages or sections could not be read (warnings say which);
- `needs_ocr`: no text layer was found and no OCR engine is configured;
- `empty`: the parser ran and found no text;
- `unsupported`: the format is recognized but there is no parser for it yet;
- `failed`: an error, recorded in the warnings;
- `rejected`: the file failed validation.

`empty` and `partial` are **never** reported as success (functional requirement 9).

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

**Choosing which extraction to use:** consumers (#7, #8) use the file's **active extraction**: the newest `succeeded`/`partial` one, unless the user pins another (`stored_files.pinned_extraction_id`). Consumers always record the extraction ID they used, so later reprocessing never changes the record of what an AI summary or a grade was based on.

**Search** (answers open question 4): start with **SQLite FTS5** over `extraction_blocks.text` for active extractions. FTS5 is built into the SQLite that ships with Python (checked: SQLite 3.53 in the development container; python.org Windows builds are expected to include it, to be confirmed on a Windows machine). The app checks for it at startup and turns search off with a visible warning if it is missing. Embeddings and semantic search belong to #7 and can be added later without changing this schema.

## 5. Intake and validation
Every file goes through the same intake path, whether it was uploaded or imported:

1. **Size limit**, checked while streaming, before the whole file is accepted. Configurable defaults: 50 MB per upload, 200 MB per course resource.
2. **Content sniffing** with `filetype` (magic bytes), plus specific checks: `%PDF-` header; DOCX is a zip containing `word/document.xml`; text must be valid UTF-8 (or UTF-16 with a BOM) with no NUL bytes; captions must start with `WEBVTT` or match the SRT pattern.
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

**Confidence:** each OCR line keeps its engine confidence. A page's confidence is the character-weighted mean. Pages below 0.6 (configurable) produce a `low_confidence_page` warning. The extraction's confidence is the minimum across pages, so one unreadable page cannot be averaged away.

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
| PDF | **`pypdfium2`** (BSD-3/Apache-2.0) | Text per page with positions; renders pages to images for OCR. A page with no text gets OCR or becomes part of `needs_ocr`. Embedded JavaScript and attachments are never run or extracted. |
| DOCX | `python-docx` (MIT) | Paragraphs, headings, tables. `.docm` is refused. Uncompressed size and compression ratio are checked first, to stop zip bombs. |
| Text, Markdown | stdlib | Markdown headings become `heading` blocks. Markdown is never rendered to HTML here. |
| Code | stdlib | One `code` block with line locations; language from the extension. Never executed. |
| Captions | stdlib (a small parser) | One `cue` block per caption, with timestamps; formatting tags removed. |
| Images | Pillow | Size limit (`MAX_IMAGE_PIXELS` at 40 megapixels), EXIF orientation fixed, then sent to the OCR engine. |

**PyMuPDF vs pypdfium2 (decision F2):** `docs/ARCHITECTURE.md` currently lists PyMuPDF. PyMuPDF is licensed **AGPL-3.0** (or commercially), and that obligation applies if the project is ever distributed. `pypdfium2` gives the text, positions and page rendering we need under BSD/Apache. The repository has no LICENSE file yet, so the owner should choose deliberately. The recommendation is pypdfium2.

## 8. Running parsers safely
- **Isolated processes:** parsing runs in a **separate worker process** (`multiprocessing`, `spawn` start method, which works the same on Windows) with a time limit (120 s per file, configurable). A parser crash or hang therefore cannot take down the API. The process is killed on timeout and the extraction is marked `failed`, with the reason `timeout`.
- **Resource limits:** at most 1,000 PDF pages per file, 200 pages sent to OCR per run, and the image pixel cap above. Memory limits are not enforced on Windows, so the page and pixel caps are the real protection there.
- **Jobs:** extraction jobs use the same in-process job worker as the importer (#14, decision D3), with job state in SQLite. Imports queue extraction for downloaded resources automatically. A submission's extraction starts as soon as it is uploaded.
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

## 11. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| F1 | Formats in the first release (open question 1) | Tier 1 in section 3 (PDF text, TXT, Markdown, code, captions). DOCX and OCR in tier 2. |
| F2 | PDF library | `pypdfium2` instead of the AGPL-licensed PyMuPDF. Update `docs/ARCHITECTURE.md`. |
| F3 | Default local OCR engine (open question 2) | None enabled by default. RapidOCR as the optional local engine. Vision through #7 with per-file consent. |
| F4 | How tables, equations, handwriting and code are represented (open question 3) | The block schema in section 4. Math as LaTeX only from vision or manual input, always labelled with its source. |
| F5 | Search index (open question 4) | SQLite FTS5 now. Semantic search deferred to #7. |
| F6 | Content-addressed blob store shared by resources and submissions | Yes (section 4). It replaces the per-resource folders in the importer spec. |
| F7 | Process isolation for parsers | One worker process per job, with time limit and page/pixel caps. |

After approval, record F1–F7 in `docs/DECISIONS.md` (and update `ARCHITECTURE.md` for F2), then implement: `stored_files` and intake → PDF/text/code/caption parsers and blocks → extraction jobs and API → file view in the UI → FTS search → DOCX → OCR adapter.

## 12. Testing
Fixtures are generated in the tests; no copyrighted course files are committed:
- PDFs made with a small generator: text only, a text layer on some pages but not others, a page with no text layer, a math-heavy page, a 0-page PDF, a truncated or corrupted PDF, a PDF with embedded JavaScript (it must be ignored).
- DOCX files built with `python-docx`: headings and tables, an empty document, a zip bomb (refused), a `.docm` (refused).
- Captions: valid VTT and SRT files, malformed timestamps, empty files.
- Text: UTF-8, UTF-16 with BOM, binary content disguised as `.txt` (refused), an extension that doesn't match the content (refused).
- Images: a small rendered text image (only when OCR is installed; otherwise the test checks for `needs_ocr`), an oversized image (refused), EXIF rotation.
- Behaviour: originals are unchanged after parsing (hash checked), reprocessing keeps history, the active-extraction rule, manual corrections, a parser timeout killing the worker, uploads with path-traversal filenames, external processing refused without consent, and FTS search returning block locations.
