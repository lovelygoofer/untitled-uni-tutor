# Local file storage (FileStore)

All original files the app keeps (imported course materials, uploads, submission files) go through one service: `FileStore` in `backend/app/services/files/`. No other code writes to the storage folder. This document covers what is implemented for #29. The approved design is in `docs/specs/file-ingestion.md` §4.1, §4.2 and §5.

## Where files live

The storage root is `APP_STORAGE_DIR` (default `./data/storage`, relative paths resolved against the repository root). `data/` is git-ignored, so stored content is never committed.

```
<storage root>/
├── blobs/<sha256[0:2]>/<sha256[2:4]>/<sha256>   original bytes, one file per distinct content, no extension
└── tmp/<random>.part                            in-progress writes; cleaned up by garbage collection
```

- The path comes **only** from the SHA-256 of the content. Original filenames, declared MIME types and URLs are metadata in the database and never become part of a path.
- `tmp/` sits inside the storage root so the final rename stays on the same volume, even if you move `APP_STORAGE_DIR` to another drive.
- Folders are created on first use.
- The configured root itself may be a symlink, because you chose it. Nothing *inside* it may be. A symlinked `blobs/`, `tmp/`, shard folder or blob is refused with `StorageIntegrityError`.

## Database

Migration `0002` creates two tables (see `backend/app/models/stored_file.py`):

| Table | Holds |
|---|---|
| `stored_files` | One row per distinct content: `id`, `sha256` (unique), `size_bytes`, `detected_mime`, `detected_kind`, `storage_relpath` (relative POSIX path), `created_at`. |
| `file_references` | One row per use of a stored file: `file_id` (FK, `ON DELETE RESTRICT`), `owner_type`, `owner_id`, `original_filename`, `declared_mime`, `created_at`. Unique per (file, owner). |

- `owner_type` is one of `resource`, `submission_file`, `user_upload`. It is checked in Python, so adding a type needs no migration. The owner tables arrive with their features.
- **Content sniffing (#30):** `ingest` classifies new content from its bytes only (`app/services/files/sniff.py`) and records `detected_kind` and `detected_mime`. Comparing that with declared names and types is a separate step, `app/services/files/intake.py` (spec §5 step 3). Declared types and filename extensions are never treated as proof of what a file is, and nothing in the FileStore makes a file "safe". See `docs/EXTRACTION.md`.
- The source URL and other provenance are not FileStore data. They belong on the owning record (for the importer, `resources.source_url`).
- No absolute path is stored anywhere. `storage_relpath` is always rebuilt from the hash and cross-checked before use, so a tampered database row cannot point outside the storage folder.

## Interface

```python
store = get_file_store()   # one shared instance per process

result = store.ingest(stream_or_chunks, max_bytes=settings.upload_max_bytes)   # -> IngestResult(file, deduplicated)
store.add_reference(session, result.file.id, FileOwnerRef("user_upload", upload_id),
                    original_filename="notes.pdf", declared_mime="application/pdf")
session.commit()

store.get(file_id)          # -> StoredFileInfo (no absolute paths)
store.open(file_id)         # -> read-only binary handle; caller closes it
store.verify(file_id)       # -> VerifyStatus: ok / missing / not_regular_file / size_mismatch / hash_mismatch
store.local_path(file_id)   # internal: absolute path for the parser worker; never expose it
store.remove_reference(session, file_id, owner)   # in the caller's transaction
store.collect_garbage(min_age=timedelta(hours=1)) # -> GcReport
```

`ingest` commits the `stored_files` row in its own short transaction. `add_reference` and `remove_reference` run in the caller's session and never commit, so a feature can record its own rows and the reference atomically.

## Behaviour by case

| Case | Behaviour |
|---|---|
| New content | Streamed to `tmp/`, hashed, fsynced, renamed into `blobs/`, row inserted. |
| Duplicate content | Existing row reused (`deduplicated=True`). The blob on disk is re-hashed first: if it matches, the temp file is discarded; if it was damaged (even with its size unchanged), it is atomically replaced with the fresh bytes. Each owner still gets its own reference. |
| Oversized | `max_bytes` is required on every call; there is no implicit default. Reading stops at the first chunk that goes over the limit, and `FileTooLargeError` (413) is raised. Nothing is kept. Callers pass the applicable setting: `APP_UPLOAD_MAX_BYTES` (default 50 MiB) or `APP_COURSE_RESOURCE_MAX_BYTES` (default 200 MiB). Both must be positive and at most 10 GiB. |
| Source stream fails | The source's error propagates unchanged. The temp file is removed and no row is created. |
| Disk full / permission denied | `StorageFullError` (507) / `StorageUnavailableError` (503). Messages never include absolute paths; details are logged server-side. |
| Unknown id | `StoredFileNotFoundError` (404). |
| Blob missing | `open` raises `BlobMissingError`; `verify` returns `missing`; garbage collection reports it. The row is **never** deleted automatically. |
| Blob damaged | `verify` returns `size_mismatch` or `hash_mismatch`. `open` refuses a size mismatch; it does not re-hash on every read. Re-ingesting the original bytes repairs the blob. |
| Symlink or path outside the root | `StorageIntegrityError`. Nothing is read or written. |
| Bad filename metadata | Any text is stored as-is, except names containing NUL or longer than 1024 characters, which raise `InvalidFileMetadataError`. |

## Deletion

There is **no unconditional delete**. Bytes go away only through reference-aware cleanup (spec §4.2):

1. `remove_reference` deletes the owner's reference.
2. If no references remain, it deletes the `stored_files` row **in the same transaction**.
3. After that transaction commits, the blob is unlinked, but only if no row with that hash exists at that moment. On rollback nothing is unlinked.

The foreign key is `RESTRICT`, so deleting a row that is still referenced fails. The user-facing trash and permanent-delete flows belong to the features that own the records.

## Failure windows and recovery

Writes put the blob in place before the row; deletes remove the row before the blob. Every crash therefore leaves extra bytes, never a row pointing at nothing (unless something outside the app deletes files).

| Interrupted at | Left behind | Recovered by |
|---|---|---|
| Streaming to `tmp/` | `tmp/*.part` | `collect_garbage` |
| After rename, before the row commits | Blob with no row | `collect_garbage`, or the next ingest of the same bytes |
| After ingest, before the caller adds a reference | Row with no references | `collect_garbage` |
| After the delete commits, before unlink (or unlink fails, e.g. a Windows file lock) | Blob with no row | `collect_garbage` |
| Files deleted or edited outside the app | Row without valid bytes | Reported by `verify` and `collect_garbage`; you decide |

`collect_garbage(min_age=...)` only removes items older than `min_age` (default one hour), so it does not race a caller that has just ingested. Use `min_age=timedelta(0)` only when nothing else is running. It reports, and never deletes, rows whose blob is missing and names it did not create.

**At startup** (spec §4.2) the app runs `collect_garbage` from its FastAPI lifespan with the normal one-hour grace period, never zero-age, using the app's own settings. A failure, for example a database that hasn't been migrated yet, is logged as a warning and never blocks startup. Results are logged as counts only.

**Tests** never touch real data. An autouse fixture in `backend/tests/conftest.py` points `APP_DATABASE_URL` and `APP_STORAGE_DIR` at the test's temporary folder, and the test client asserts its storage is not under the repository's `data/`.

## Concurrency limits

One lock per `FileStore` instance serialises "finalise blob + insert or reuse row" against "unlink blob". That is enough for one process: the single uvicorn worker plus the in-process job worker (decision D3). Always use `get_file_store()` so the whole process shares the lock.

**Running several processes against one storage folder is not supported, and the FileStore is not cross-process safe.** That would need a cross-process file lock. Startup GC's grace period limits the damage if a second instance is started by mistake, but does not make it safe.

One narrow race remains even in one process. An `ingest` can return an existing row just before another transaction removes that row's last reference. The caller's `add_reference` then fails (not found, or a foreign-key error at flush) and can simply ingest again. Data is never lost and no reference ever dangles.

## Platform notes

**Not yet verified on Windows.** The test suite runs on Linux. The protections below are designed for Windows but untested there until a Windows test run exists.

- Atomic rename uses `os.replace`. On POSIX the folder is also fsynced after the rename; Windows has no equivalent, so a power cut right after a rename can lose that rename, leaving only recoverable leftovers.
- Antivirus or indexing on Windows can briefly lock a new file. A failed rename surfaces as `StorageUnavailableError` and can be retried. An open blob cannot be unlinked on Windows; garbage collection removes it later.
- Keep `APP_STORAGE_DIR` reasonably short on Windows: blob paths add about 80 characters to the root.
