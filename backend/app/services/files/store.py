"""The shared, content-addressed local FileStore.

Implements ``docs/specs/file-ingestion.md`` sections 4.1, 4.2 and 5.1/5.4/5.5. The
storage layout, failure windows and recovery behaviour are described in
``docs/STORAGE.md``.

Summary:

* Bytes live at ``<storage root>/blobs/<sha[0:2]>/<sha[2:4]>/<sha256>``. Paths are
  derived from the SHA-256 only; filenames supplied by users or websites are
  metadata and never touch the filesystem.
* ``ingest`` streams into ``<storage root>/tmp/<random>.part``, enforces the size
  limit while streaming, fsyncs, then renames into place. Identical content is
  stored once.
* ``add_reference``/``remove_reference`` run inside the caller's transaction. When
  the last reference goes, the ``stored_files`` row is deleted in that same
  transaction, and the blob is unlinked only after the commit succeeds.
* There is deliberately no unconditional ``delete(file_id)``: removing bytes that
  something still refers to is impossible through this interface.

Concurrency: one ``threading.RLock`` per store serialises "finalise blob + insert or
reuse row" against "unlink blob". This is correct for a single process (one uvicorn
worker plus in-process jobs, decision D3). Running several processes against the same
storage folder is not supported. Use ``get_file_store()`` so every caller in the
process shares the same instance and lock.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import os
import re
import stat
import threading
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import Engine, event, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_session_factory
from app.db.types import utc_now
from app.models.stored_file import FileReference, StoredFile
from app.services.files.errors import (
    BlobMissingError,
    FileStoreError,
    FileTooLargeError,
    InvalidFileMetadataError,
    StorageFullError,
    StorageIntegrityError,
    StorageUnavailableError,
    StoredFileNotFoundError,
)
from app.services.files.sniff import detect
from app.services.files.types import (
    MAX_ORIGINAL_FILENAME_LENGTH,
    OWNER_TYPES,
    FileOwnerRef,
    GcReport,
    IngestResult,
    StoredFileInfo,
    VerifyStatus,
)

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024
BLOBS_DIR = "blobs"
TMP_DIR = "tmp"
TMP_SUFFIX = ".part"
DEFAULT_GC_MIN_AGE = timedelta(hours=1)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SHARD_RE = re.compile(r"^[0-9a-f]{2}$")
_O_BINARY = getattr(os, "O_BINARY", 0)  # Windows only
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)  # POSIX only; lstat checks cover Windows
_PENDING_UNLINKS_KEY = "file_store_pending_unlinks"


def blob_relpath(sha256: str) -> str:
    """The storage path for a hash, relative to the storage root (POSIX separators)."""
    _require_sha256(sha256)
    return f"{BLOBS_DIR}/{sha256[0:2]}/{sha256[2:4]}/{sha256}"


def _require_sha256(value: str) -> None:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise StorageIntegrityError("A stored file has an invalid content hash.")


def _translate_os_error(exc: OSError) -> FileStoreError:
    # Log details server-side; the raised error never includes the absolute path.
    logger.warning(
        "Local storage operation failed: %s (errno %s)",
        exc.strerror or type(exc).__name__,
        exc.errno,
    )
    if exc.errno in {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}:
        return StorageFullError()
    return StorageUnavailableError()


@contextmanager
def _fs_errors() -> Iterator[None]:
    """Turn low-level ``OSError``s from our own filesystem calls into FileStore errors."""
    try:
        yield
    except FileStoreError:
        raise
    except OSError as exc:
        raise _translate_os_error(exc) from None


def _iter_chunks(source: BinaryIO | Iterable[bytes]) -> Iterator[bytes]:
    read = getattr(source, "read", None)
    if callable(read):
        while True:
            chunk = read(CHUNK_SIZE)
            if not chunk:
                return
            yield bytes(chunk)
    else:
        for chunk in source:  # type: ignore[union-attr]
            if not isinstance(chunk, bytes | bytearray | memoryview):
                raise TypeError("FileStore.ingest expects a binary stream or an iterable of bytes.")
            if chunk:
                yield bytes(chunk)


def _open_readonly(path: Path) -> BinaryIO:
    """Open an existing file read-only without following a final symlink (POSIX)."""
    fd = os.open(path, os.O_RDONLY | _O_BINARY | _O_NOFOLLOW)
    try:
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with _open_readonly(path) as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_dir(path: Path) -> None:
    # Makes the rename durable on POSIX. Windows cannot open directories this way.
    if os.name != "posix":
        return
    with suppress(OSError):
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _to_info(row: StoredFile) -> StoredFileInfo:
    return StoredFileInfo(
        id=row.id,
        sha256=row.sha256,
        size_bytes=row.size_bytes,
        detected_mime=row.detected_mime,
        detected_kind=row.detected_kind,
        storage_relpath=row.storage_relpath,
        created_at=row.created_at,
    )


def _validate_owner(owner: FileOwnerRef) -> None:
    if owner.owner_type not in OWNER_TYPES:
        raise InvalidFileMetadataError(f"Unknown file owner type: {owner.owner_type!r}.")
    if not isinstance(owner.owner_id, str) or not owner.owner_id.strip():
        raise InvalidFileMetadataError("A file owner id must be a non-empty string.")


def _validate_text_metadata(value: str | None, name: str) -> None:
    if value is None:
        return
    if not isinstance(value, str):
        raise InvalidFileMetadataError(f"{name} must be a string.")
    if "\x00" in value:
        raise InvalidFileMetadataError(f"{name} must not contain NUL characters.")
    if len(value) > MAX_ORIGINAL_FILENAME_LENGTH:
        raise InvalidFileMetadataError(
            f"{name} is longer than {MAX_ORIGINAL_FILENAME_LENGTH} characters."
        )


class FileStore:
    """Owns every byte under the storage root. See the module docstring."""

    def __init__(self, storage_root: Path, session_factory: sessionmaker[Session]) -> None:
        # The configured root itself may be a symlink (the user chose it); nothing
        # *inside* it may be. Folders are created lazily on first use.
        self._root = Path(os.path.abspath(storage_root))
        self._session_factory = session_factory
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ paths

    def _ensure_layout(self) -> Path:
        """Create the root, ``blobs/`` and ``tmp/`` if needed; return the real root."""
        with _fs_errors():
            self._root.mkdir(parents=True, exist_ok=True)
            real_root = self._root.resolve(strict=True)
            if not real_root.is_dir():
                raise StorageUnavailableError()
            for name in (BLOBS_DIR, TMP_DIR):
                path = self._root / name
                path.mkdir(exist_ok=True)
                self._require_real_dir(path)
        return real_root

    @staticmethod
    def _require_real_dir(path: Path) -> None:
        mode = os.lstat(path).st_mode
        if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
            raise StorageIntegrityError("Local storage contains an unexpected link or file.")

    def _blob_path(self, sha256: str, *, create_dirs: bool = False) -> Path:
        """Absolute blob path for a hash, after checking every folder on the way."""
        _require_sha256(sha256)
        real_root = self._ensure_layout()
        shard1 = self._root / BLOBS_DIR / sha256[0:2]
        shard2 = shard1 / sha256[2:4]
        with _fs_errors():
            for shard in (shard1, shard2):
                if create_dirs:
                    shard.mkdir(exist_ok=True)
                if os.path.lexists(shard):
                    self._require_real_dir(shard)
        path = shard2 / sha256
        if not Path(os.path.realpath(shard2)).is_relative_to(real_root):
            raise StorageIntegrityError("A storage path resolves outside the storage folder.")
        return path

    def _checked_row_path(self, row: StoredFile) -> Path:
        # Database contents count as untrusted too: rebuild the path from the hash and
        # make sure the recorded relative path agrees with it.
        _require_sha256(row.sha256)
        if row.storage_relpath != blob_relpath(row.sha256):
            raise StorageIntegrityError("A stored file's recorded path does not match its hash.")
        return self._blob_path(row.sha256)

    # ----------------------------------------------------------------- ingest

    def ingest(self, source: BinaryIO | Iterable[bytes], *, max_bytes: int) -> IngestResult:
        """Store bytes from a binary stream or an iterable of byte chunks.

        Reads in 1 MiB chunks and stops as soon as more than ``max_bytes`` arrive
        (``FileTooLargeError``). Identical content reuses the existing row
        (``deduplicated=True``). The ``stored_files`` row is committed in the store's
        own short transaction; the caller then records ownership with
        ``add_reference`` in its own transaction. A file nobody references is
        removed by ``collect_garbage``.

        Errors raised by ``source`` itself propagate unchanged. On any failure the
        temporary file is removed and no row is created.
        """
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise ValueError("max_bytes must be a positive integer.")

        self._ensure_layout()
        tmp_path = self._root / TMP_DIR / f"{uuid.uuid4().hex}{TMP_SUFFIX}"
        try:
            digest = hashlib.sha256()
            size = 0
            with _fs_errors():
                fd = os.open(
                    tmp_path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW,
                    0o600,
                )
                try:
                    out = os.fdopen(fd, "wb")
                except BaseException:
                    os.close(fd)
                    raise
            try:
                chunks = _iter_chunks(source)
                while (chunk := next(chunks, None)) is not None:  # source errors propagate
                    size += len(chunk)
                    if size > max_bytes:
                        raise FileTooLargeError(max_bytes)
                    digest.update(chunk)
                    with _fs_errors():
                        out.write(chunk)
                with _fs_errors():
                    out.flush()
                    os.fsync(out.fileno())
            finally:
                with _fs_errors():
                    out.close()

            sha256 = digest.hexdigest()
            with self._lock:
                return self._finalize(tmp_path, sha256, size)
        finally:
            with suppress(OSError):
                tmp_path.unlink(missing_ok=True)

    def _finalize(self, tmp_path: Path, sha256: str, size: int) -> IngestResult:
        """Move the temp file into place and insert or reuse the row. Caller holds the lock."""
        blob = self._blob_path(sha256, create_dirs=True)
        with self._session_factory() as session:
            row = session.scalar(select(StoredFile).where(StoredFile.sha256 == sha256))
            if row is not None and row.size_bytes != size:
                raise StorageIntegrityError("A stored file's size does not match its hash.")

            with _fs_errors():
                existing = self._lstat_or_none(blob)
                if existing is not None and not stat.S_ISREG(existing.st_mode):
                    raise StorageIntegrityError("Storage contains an unexpected link or file.")
                if (
                    existing is not None
                    and existing.st_size == size
                    and _sha256_of_file(blob) == sha256
                ):
                    # The exact bytes are already on disk (checked by hash, not just
                    # size): keep them and refresh the mtime so a concurrent garbage
                    # collection sees the blob as recent.
                    os.utime(blob)
                else:
                    # New content, or an existing blob that is damaged (even if it kept
                    # its size): atomically replace it with the bytes we just hashed.
                    os.replace(tmp_path, blob)
                    _fsync_dir(blob.parent)

            if row is not None:
                return IngestResult(file=_to_info(row), deduplicated=True)

            # Content sniffing (spec section 5): from the bytes only, never from names.
            detection = detect(blob)
            row = StoredFile(
                sha256=sha256,
                size_bytes=size,
                storage_relpath=blob_relpath(sha256),
                detected_kind=detection.kind,
                detected_mime=detection.mime,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError:
                # Another process inserted the same hash first. Reuse its row.
                session.rollback()
                row = session.scalar(select(StoredFile).where(StoredFile.sha256 == sha256))
                if row is None:
                    raise
                return IngestResult(file=_to_info(row), deduplicated=True)
            return IngestResult(file=_to_info(row), deduplicated=False)

    @staticmethod
    def _lstat_or_none(path: Path) -> os.stat_result | None:
        try:
            return os.lstat(path)
        except FileNotFoundError:
            return None

    # ------------------------------------------------------------- references

    def add_reference(
        self,
        session: Session,
        file_id: str,
        owner: FileOwnerRef,
        *,
        original_filename: str | None = None,
        declared_mime: str | None = None,
    ) -> None:
        """Record that ``owner`` uses ``file_id``. Runs in the caller's session; never commits.

        Idempotent per (file, owner): a second call keeps the first metadata.
        ``original_filename`` and ``declared_mime`` are stored as metadata only.
        """
        _validate_owner(owner)
        _validate_text_metadata(original_filename, "original_filename")
        _validate_text_metadata(declared_mime, "declared_mime")
        if session.get(StoredFile, file_id) is None:
            raise StoredFileNotFoundError(file_id)
        if self._find_reference(session, file_id, owner) is not None:
            return
        session.add(
            FileReference(
                file_id=file_id,
                owner_type=owner.owner_type,
                owner_id=owner.owner_id,
                original_filename=original_filename,
                declared_mime=declared_mime,
            )
        )
        session.flush()

    def remove_reference(self, session: Session, file_id: str, owner: FileOwnerRef) -> bool:
        """Remove ``owner``'s reference. Runs in the caller's session; never commits.

        If no references remain, the ``stored_files`` row is deleted in the same
        transaction and the blob is unlinked after that transaction commits. Returns
        True when the file became unreferenced. Removing a reference that does not
        exist is a no-op that returns False.
        """
        _validate_owner(owner)
        reference = self._find_reference(session, file_id, owner)
        if reference is None:
            return False
        session.delete(reference)
        session.flush()

        still_used = session.scalar(select(exists().where(FileReference.file_id == file_id)))
        if still_used:
            return False
        row = session.get(StoredFile, file_id)
        if row is None:
            return False
        _require_sha256(row.sha256)
        sha256 = row.sha256
        session.delete(row)
        session.flush()
        self._schedule_unlink_after_commit(session, sha256)
        return True

    @staticmethod
    def _find_reference(
        session: Session, file_id: str, owner: FileOwnerRef
    ) -> FileReference | None:
        return session.scalar(
            select(FileReference).where(
                FileReference.file_id == file_id,
                FileReference.owner_type == owner.owner_type,
                FileReference.owner_id == owner.owner_id,
            )
        )

    def _schedule_unlink_after_commit(self, session: Session, sha256: str) -> None:
        pending: set[str] = session.info.setdefault(_PENDING_UNLINKS_KEY, set())
        pending.add(sha256)
        if not event.contains(session, "after_commit", self._after_commit):
            event.listen(session, "after_commit", self._after_commit)
            event.listen(session, "after_rollback", self._after_rollback)

    def _after_commit(self, session: Session) -> None:
        pending: set[str] = session.info.pop(_PENDING_UNLINKS_KEY, set())
        for sha256 in pending:
            try:
                self._unlink_if_unreferenced(sha256)
            except Exception:  # never break the caller's commit; GC retries later
                logger.exception("Could not remove an unreferenced blob; garbage collection will.")

    @staticmethod
    def _after_rollback(session: Session) -> None:
        session.info.pop(_PENDING_UNLINKS_KEY, None)

    def _unlink_if_unreferenced(self, sha256: str) -> bool:
        """Unlink a blob if no ``stored_files`` row has its hash. Takes the lock."""
        with self._lock:
            with self._session_factory() as session:
                if session.scalar(select(exists().where(StoredFile.sha256 == sha256))):
                    return False  # re-ingested meanwhile; the bytes are in use again
            blob = self._blob_path(sha256)
            try:
                blob.unlink()
            except FileNotFoundError:
                return False
            except OSError as exc:  # e.g. a Windows file lock; GC removes it later
                _translate_os_error(exc)
                return False
            return True

    # ----------------------------------------------------------------- reading

    def get(self, file_id: str) -> StoredFileInfo:
        """Metadata for a stored file, or ``StoredFileNotFoundError``."""
        with self._session_factory() as session:
            row = session.get(StoredFile, file_id)
            if row is None:
                raise StoredFileNotFoundError(file_id)
            return _to_info(row)

    def open(self, file_id: str) -> BinaryIO:
        """Open a stored file read-only. The caller must close the returned handle.

        Raises ``BlobMissingError`` if the bytes are gone and ``StorageIntegrityError``
        if the blob is not a regular file or its size disagrees with the record. The
        hash is not recomputed on every open; use ``verify`` for that.
        """
        with self._session_factory() as session:
            row = session.get(StoredFile, file_id)
            if row is None:
                raise StoredFileNotFoundError(file_id)
            path = self._checked_row_path(row)
            expected_size = row.size_bytes

        with _fs_errors():
            st = self._lstat_or_none(path)
            if st is None:
                raise BlobMissingError(file_id)
            if not stat.S_ISREG(st.st_mode):
                raise StorageIntegrityError("A stored file is not a regular file.")
            handle = _open_readonly(path)
        try:
            if os.fstat(handle.fileno()).st_size != expected_size:
                raise StorageIntegrityError("A stored file's size does not match its record.")
        except BaseException:
            handle.close()
            raise
        return handle

    def local_path(self, file_id: str) -> Path:
        """Absolute path of a stored file, for handing to a parser worker (spec section 8).

        Internal use only: never put the result in an API response, log line or error
        message. The same checks as ``open`` apply (regular file, size matches). The
        file must be treated as read-only.
        """
        with self._session_factory() as session:
            row = session.get(StoredFile, file_id)
            if row is None:
                raise StoredFileNotFoundError(file_id)
            path = self._checked_row_path(row)
            expected_size = row.size_bytes
        with _fs_errors():
            st = self._lstat_or_none(path)
            if st is None:
                raise BlobMissingError(file_id)
            if not stat.S_ISREG(st.st_mode):
                raise StorageIntegrityError("A stored file is not a regular file.")
            if st.st_size != expected_size:
                raise StorageIntegrityError("A stored file's size does not match its record.")
        return path

    def verify(self, file_id: str) -> VerifyStatus:
        """Re-hash a stored file and compare it with its record. Never modifies anything."""
        with self._session_factory() as session:
            row = session.get(StoredFile, file_id)
            if row is None:
                raise StoredFileNotFoundError(file_id)
            path = self._checked_row_path(row)
            expected_size, expected_sha = row.size_bytes, row.sha256

        with _fs_errors():
            st = self._lstat_or_none(path)
            if st is None:
                return VerifyStatus.MISSING
            if not stat.S_ISREG(st.st_mode):
                return VerifyStatus.NOT_REGULAR_FILE
            if st.st_size != expected_size:
                return VerifyStatus.SIZE_MISMATCH
            actual_sha = _sha256_of_file(path)
        return VerifyStatus.OK if actual_sha == expected_sha else VerifyStatus.HASH_MISMATCH

    # --------------------------------------------------------- garbage collection

    def collect_garbage(self, *, min_age: timedelta = DEFAULT_GC_MIN_AGE) -> GcReport:
        """Reconcile the database and the storage folder (spec section 4.2).

        Removes, if older than ``min_age``: leftover temp files, ``stored_files`` rows
        with no references (and their blobs), and blobs with no row. Rows whose blob
        is missing or damaged, and names the store did not create, are only reported.
        Use ``min_age=timedelta(0)`` only when nothing else is using the store, e.g. at
        startup.
        """
        report = GcReport()
        self._ensure_layout()
        cutoff = utc_now() - min_age
        cutoff_ts = cutoff.timestamp()

        self._gc_temp_files(report, cutoff_ts)
        self._gc_unreferenced_rows(report, cutoff, cutoff_ts)
        self._gc_blobs(report, cutoff_ts)
        return report

    def _gc_temp_files(self, report: GcReport, cutoff_ts: float) -> None:
        with _fs_errors():
            entries = list(os.scandir(self._root / TMP_DIR))
        for entry in entries:
            relpath = f"{TMP_DIR}/{entry.name}"
            with _fs_errors():
                if not entry.name.endswith(TMP_SUFFIX) or not entry.is_file(follow_symlinks=False):
                    report.unexpected_entries.append(relpath)
                    continue
                if entry.stat(follow_symlinks=False).st_mtime > cutoff_ts:
                    continue
                with suppress(FileNotFoundError):
                    os.unlink(entry.path)
            report.temp_files_removed += 1

    def _gc_unreferenced_rows(self, report: GcReport, cutoff: datetime, cutoff_ts: float) -> None:
        with self._session_factory() as session:
            candidates = session.scalars(
                select(StoredFile.id).where(
                    ~exists().where(FileReference.file_id == StoredFile.id),
                    StoredFile.created_at <= cutoff,
                )
            ).all()

        for file_id in candidates:
            with self._lock, self._session_factory() as session:
                row = session.get(StoredFile, file_id)
                if row is None:
                    continue
                if session.scalar(select(exists().where(FileReference.file_id == file_id))):
                    continue
                _require_sha256(row.sha256)
                sha256 = row.sha256
                with _fs_errors():
                    st = self._lstat_or_none(self._blob_path(sha256))
                if st is not None and st.st_mtime > cutoff_ts:
                    continue  # recently re-ingested; give its caller time to add a reference
                session.delete(row)
                try:
                    session.commit()
                except IntegrityError:  # a reference appeared meanwhile (RESTRICT)
                    session.rollback()
                    continue
                self._unlink_if_unreferenced(sha256)
                report.unreferenced_files_removed += 1

    def _gc_blobs(self, report: GcReport, cutoff_ts: float) -> None:
        blobs_root = self._root / BLOBS_DIR
        with self._session_factory() as session:
            rows = {
                sha: (file_id, size)
                for file_id, sha, size in session.execute(
                    select(StoredFile.id, StoredFile.sha256, StoredFile.size_bytes)
                )
            }
        seen: set[str] = set()

        with _fs_errors():
            for shard1 in os.scandir(blobs_root):
                rel1 = f"{BLOBS_DIR}/{shard1.name}"
                if not _SHARD_RE.fullmatch(shard1.name) or not shard1.is_dir(follow_symlinks=False):
                    report.unexpected_entries.append(rel1)
                    continue
                for shard2 in os.scandir(shard1.path):
                    rel2 = f"{rel1}/{shard2.name}"
                    if not _SHARD_RE.fullmatch(shard2.name) or not shard2.is_dir(
                        follow_symlinks=False
                    ):
                        report.unexpected_entries.append(rel2)
                        continue
                    for blob in os.scandir(shard2.path):
                        rel3 = f"{rel2}/{blob.name}"
                        name = blob.name
                        if (
                            not _SHA256_RE.fullmatch(name)
                            or name[0:2] != shard1.name
                            or name[2:4] != shard2.name
                            or not blob.is_file(follow_symlinks=False)
                        ):
                            report.unexpected_entries.append(rel3)
                            continue
                        if name in rows:
                            seen.add(name)
                            if blob.stat(follow_symlinks=False).st_size != rows[name][1]:
                                report.missing_blobs.append(rows[name][0])
                            continue
                        if blob.stat(follow_symlinks=False).st_mtime > cutoff_ts:
                            continue
                        if self._unlink_if_unreferenced(name):
                            report.orphan_blobs_removed += 1

        for sha, (file_id, _size) in rows.items():
            if sha not in seen:
                report.missing_blobs.append(file_id)


def build_file_store(settings: Settings) -> tuple[FileStore, Engine | None]:
    """A FileStore for the given settings.

    For the application's own settings this is the shared ``get_file_store()`` and no
    engine is returned. For other settings (tests, tools) it gets its own engine,
    which the caller should dispose of when done.
    """
    if settings is get_settings():
        return get_file_store(), None
    engine = create_db_engine(settings.resolved_database_url)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return FileStore(settings.resolved_storage_dir, factory), engine


@lru_cache
def get_file_store() -> FileStore:
    """The process-wide FileStore, so every caller shares one lock."""
    return FileStore(get_settings().resolved_storage_dir, get_session_factory())
