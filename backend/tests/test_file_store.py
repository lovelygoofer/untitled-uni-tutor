"""Tests for the shared FileStore (#29).

Every test uses a temporary storage folder and a temporary migrated database.
"""

import errno
import hashlib
import io
import os
import threading
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import REPO_ROOT
from app.db.session import create_db_engine
from app.models import FileReference, StoredFile
from app.services.files import (
    BlobMissingError,
    FileOwnerRef,
    FileStore,
    FileTooLargeError,
    InvalidFileMetadataError,
    StorageFullError,
    StorageIntegrityError,
    StorageUnavailableError,
    StoredFileNotFoundError,
    VerifyStatus,
    blob_relpath,
)
from app.services.files import store as store_module

ZERO = timedelta(0)
OWNER_A = FileOwnerRef("user_upload", "upload-a")
OWNER_B = FileOwnerRef("resource", "resource-b")


@pytest.fixture
def engine(migrated_database_url: str) -> Iterator[Engine]:
    engine = create_db_engine(migrated_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    return tmp_path / "storage"


@pytest.fixture
def store(storage_root: Path, session_factory: sessionmaker[Session]) -> FileStore:
    return FileStore(storage_root, session_factory)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob_path(root: Path, data: bytes) -> Path:
    return root / blob_relpath(sha(data))


def tmp_files(root: Path) -> list[Path]:
    return list((root / "tmp").glob("*")) if (root / "tmp").exists() else []


def count(session_factory: sessionmaker[Session], model: type) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def all_files_under(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


def referenced(store: FileStore, session_factory, data: bytes, owner=OWNER_A, **meta) -> str:
    """Ingest bytes and add a reference, as a real caller would."""
    result = store.ingest(io.BytesIO(data), max_bytes=1024 * 1024)
    with session_factory() as session:
        store.add_reference(session, result.file.id, owner, **meta)
        session.commit()
    return result.file.id


# ---------------------------------------------------------------- store and read


def test_ingest_and_open_round_trip(store, storage_root, session_factory):
    data = b"%PDF-1.7 lecture notes\x00\xff binary bytes"
    result = store.ingest(io.BytesIO(data), max_bytes=1024)

    info = result.file
    assert result.deduplicated is False
    assert info.sha256 == sha(data)
    assert info.size_bytes == len(data)
    assert info.storage_relpath == f"blobs/{info.sha256[:2]}/{info.sha256[2:4]}/{info.sha256}"
    assert not Path(info.storage_relpath).is_absolute()
    # Content sniffing (#30): the bytes start with %PDF-, whatever any name says.
    assert info.detected_kind == "pdf"
    assert info.detected_mime == "application/pdf"
    assert info.created_at.tzinfo is not None
    assert blob_path(storage_root, data).read_bytes() == data

    with store.open(info.id) as handle:
        assert handle.read() == data
    assert store.get(info.id) == info
    assert tmp_files(storage_root) == []


def test_ingest_accepts_an_iterable_of_chunks(store):
    chunks = [b"first ", bytearray(b"second "), memoryview(b"third")]
    result = store.ingest(iter(chunks), max_bytes=100)
    with store.open(result.file.id) as handle:
        assert handle.read() == b"first second third"


def test_ingest_rejects_non_bytes_chunks(store, storage_root, session_factory):
    with pytest.raises(TypeError):
        store.ingest(["text, not bytes"], max_bytes=100)
    assert count(session_factory, StoredFile) == 0
    assert tmp_files(storage_root) == []


def test_empty_file_is_stored(store):
    result = store.ingest(io.BytesIO(b""), max_bytes=10)
    assert result.file.size_bytes == 0
    assert store.verify(result.file.id) is VerifyStatus.OK


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, None])
def test_max_bytes_is_required_and_positive(store, bad):
    with pytest.raises(ValueError):
        store.ingest(io.BytesIO(b"x"), max_bytes=bad)


# ------------------------------------------------------------------ deduplication


def test_identical_content_is_deduplicated(store, storage_root, session_factory):
    first = store.ingest(io.BytesIO(b"same bytes"), max_bytes=100)
    second = store.ingest(iter([b"same ", b"bytes"]), max_bytes=100)

    assert second.deduplicated is True
    assert second.file == first.file
    assert count(session_factory, StoredFile) == 1
    assert len(all_files_under(storage_root / "blobs")) == 1
    assert tmp_files(storage_root) == []


def test_different_content_gets_different_hashes(store, storage_root, session_factory):
    a = store.ingest(io.BytesIO(b"content A"), max_bytes=100).file
    b = store.ingest(io.BytesIO(b"content B"), max_bytes=100).file

    assert a.sha256 != b.sha256
    assert a.id != b.id
    assert count(session_factory, StoredFile) == 2
    assert len(all_files_under(storage_root / "blobs")) == 2


def test_concurrent_duplicate_ingest_creates_one_row(store, storage_root, session_factory):
    data = os.urandom(256 * 1024)
    results, errors = [], []
    barrier = threading.Barrier(8)

    def worker() -> None:
        try:
            barrier.wait()
            results.append(store.ingest(io.BytesIO(data), max_bytes=len(data)))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len({r.file.id for r in results}) == 1
    assert sum(not r.deduplicated for r in results) == 1
    assert count(session_factory, StoredFile) == 1
    assert len(all_files_under(storage_root / "blobs")) == 1
    assert tmp_files(storage_root) == []
    assert store.verify(results[0].file.id) is VerifyStatus.OK


# --------------------------------------------------------------------- size limit


def test_file_at_the_limit_is_accepted(store):
    assert store.ingest(io.BytesIO(b"x" * 10), max_bytes=10).file.size_bytes == 10


def test_oversized_file_is_rejected_without_traces(store, storage_root, session_factory):
    with pytest.raises(FileTooLargeError) as caught:
        store.ingest(io.BytesIO(b"x" * 11), max_bytes=10)

    assert caught.value.status_code == 413
    assert count(session_factory, StoredFile) == 0
    assert all_files_under(storage_root) == []


def test_oversized_stream_is_not_read_to_the_end(store, monkeypatch):
    monkeypatch.setattr(store_module, "CHUNK_SIZE", 4)
    pulled = []

    def endless() -> Iterator[bytes]:
        while True:
            pulled.append(1)
            yield b"abcd"

    with pytest.raises(FileTooLargeError):
        store.ingest(endless(), max_bytes=10)
    assert len(pulled) == 3  # 12 bytes > 10: stopped at the first chunk over the limit


# ------------------------------------------------------ interrupted and failed writes


def test_stream_failure_leaves_no_row_blob_or_temp_file(store, storage_root, session_factory):
    def broken() -> Iterator[bytes]:
        yield b"partial data"
        raise ConnectionError("download interrupted")

    with pytest.raises(ConnectionError):
        store.ingest(broken(), max_bytes=1000)

    assert count(session_factory, StoredFile) == 0
    assert all_files_under(storage_root) == []


def test_rename_failure_leaves_no_row_blob_or_temp_file(
    store, storage_root, session_factory, monkeypatch
):
    def failing_replace(src, dst):
        raise PermissionError(errno.EACCES, "Permission denied", str(dst))

    monkeypatch.setattr(store_module.os, "replace", failing_replace)
    with pytest.raises(StorageUnavailableError) as caught:
        store.ingest(io.BytesIO(b"data"), max_bytes=100)

    assert str(storage_root) not in caught.value.message
    assert count(session_factory, StoredFile) == 0
    assert all_files_under(storage_root) == []


def test_disk_full_is_reported_without_absolute_paths(
    store, storage_root, session_factory, monkeypatch
):
    def full_fsync(fd):
        raise OSError(errno.ENOSPC, "No space left on device", str(storage_root / "tmp" / "x"))

    monkeypatch.setattr(store_module.os, "fsync", full_fsync)
    with pytest.raises(StorageFullError) as caught:
        store.ingest(io.BytesIO(b"data"), max_bytes=100)

    assert caught.value.status_code == 507
    assert str(storage_root) not in caught.value.message
    assert str(storage_root) not in str(caught.value.details)
    assert count(session_factory, StoredFile) == 0
    assert tmp_files(storage_root) == []


def test_row_commit_failure_leaves_only_an_orphan_blob_that_gc_removes(
    store, storage_root, session_factory, monkeypatch
):
    def failing_commit(self):
        raise RuntimeError("database went away")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", failing_commit)
        with pytest.raises(RuntimeError):
            store.ingest(io.BytesIO(b"orphan"), max_bytes=100)

    assert count(session_factory, StoredFile) == 0
    assert blob_path(storage_root, b"orphan").exists()  # the documented failure window
    assert tmp_files(storage_root) == []

    report = store.collect_garbage(min_age=ZERO)
    assert report.orphan_blobs_removed == 1
    assert not blob_path(storage_root, b"orphan").exists()


def test_reingest_repairs_an_orphan_blob_with_wrong_content(store, storage_root):
    path = blob_path(storage_root, b"good bytes")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"damaged!!!")  # same name, wrong content, no row

    result = store.ingest(io.BytesIO(b"good bytes"), max_bytes=100)
    assert path.read_bytes() == b"good bytes"
    assert store.verify(result.file.id) is VerifyStatus.OK


# ---------------------------------------------------------------- unsafe filenames


@pytest.mark.parametrize(
    "name",
    [
        "../../etc/passwd",
        "..\\..\\Windows\\System32\\evil.dll",
        "C:\\Windows\\win.ini",
        "/absolute/path.pdf",
        "CON",
        "a" * 1024,
        "notes <script>alert(1)</script>.pdf",
        "résumé – final (2).pdf",
    ],
)
def test_original_filename_is_metadata_only(store, storage_root, session_factory, tmp_path, name):
    data = b"same content regardless of name"
    file_id = referenced(store, session_factory, data, original_filename=name)

    info = store.get(file_id)
    assert info.storage_relpath == blob_relpath(sha(data))
    assert name not in info.storage_relpath
    assert [p.relative_to(storage_root).as_posix() for p in all_files_under(storage_root)] == [
        info.storage_relpath
    ]
    written_outside = [
        p
        for p in all_files_under(tmp_path)
        if not p.is_relative_to(storage_root) and not p.name.startswith("test.db")
    ]
    assert written_outside == []
    with session_factory() as session:
        reference = session.scalars(select(FileReference)).one()
        assert reference.original_filename == name


@pytest.mark.parametrize("name", ["bad\x00name.pdf", "x" * 1025])
def test_unstorable_filenames_are_refused(store, session_factory, name):
    file_id = store.ingest(io.BytesIO(b"data"), max_bytes=100).file.id
    with session_factory() as session, pytest.raises(InvalidFileMetadataError):
        store.add_reference(session, file_id, OWNER_A, original_filename=name)


def test_unknown_owner_type_is_refused(store, session_factory):
    file_id = store.ingest(io.BytesIO(b"data"), max_bytes=100).file.id
    with session_factory() as session:
        with pytest.raises(InvalidFileMetadataError):
            store.add_reference(session, file_id, FileOwnerRef("course", "c1"))  # type: ignore[arg-type]
        with pytest.raises(InvalidFileMetadataError):
            store.add_reference(session, file_id, FileOwnerRef("resource", "  "))


# ------------------------------------------------------------ integrity and missing


def test_verify_ok_for_unchanged_content(store):
    file_id = store.ingest(io.BytesIO(b"unchanged"), max_bytes=100).file.id
    assert store.verify(file_id) is VerifyStatus.OK


def test_verify_detects_modified_content(store, storage_root):
    file_id = store.ingest(io.BytesIO(b"original!"), max_bytes=100).file.id
    blob_path(storage_root, b"original!").write_bytes(b"tampered!")  # same size
    assert store.verify(file_id) is VerifyStatus.HASH_MISMATCH


def test_verify_and_open_detect_truncated_content(store, storage_root):
    file_id = store.ingest(io.BytesIO(b"original content"), max_bytes=100).file.id
    blob_path(storage_root, b"original content").write_bytes(b"orig")
    assert store.verify(file_id) is VerifyStatus.SIZE_MISMATCH
    with pytest.raises(StorageIntegrityError):
        store.open(file_id)


def test_missing_blob_is_reported_and_never_auto_deleted(store, storage_root, session_factory):
    file_id = referenced(store, session_factory, b"will vanish")
    blob_path(storage_root, b"will vanish").unlink()

    with pytest.raises(BlobMissingError) as caught:
        store.open(file_id)
    assert caught.value.code == "stored_file_missing"
    assert store.verify(file_id) is VerifyStatus.MISSING

    report = store.collect_garbage(min_age=ZERO)
    assert report.missing_blobs == [file_id]
    assert store.get(file_id).id == file_id  # row kept for the user to resolve


def test_unknown_file_id(store, session_factory):
    for call in (store.get, store.open, store.verify):
        with pytest.raises(StoredFileNotFoundError):
            call("does-not-exist")
    with session_factory() as session, pytest.raises(StoredFileNotFoundError):
        store.add_reference(session, "does-not-exist", OWNER_A)


def test_tampered_database_path_is_refused_before_filesystem_access(store, session_factory):
    file_id = store.ingest(io.BytesIO(b"data"), max_bytes=100).file.id
    with session_factory() as session:
        session.get(StoredFile, file_id).storage_relpath = "../../outside"
        session.commit()
    with pytest.raises(StorageIntegrityError):
        store.open(file_id)
    with pytest.raises(StorageIntegrityError):
        store.verify(file_id)


def test_tampered_database_hash_is_refused(store, session_factory):
    file_id = store.ingest(io.BytesIO(b"data"), max_bytes=100).file.id
    with session_factory() as session:
        row = session.get(StoredFile, file_id)
        row.sha256 = "../" + "a" * 61
        row.storage_relpath = "blobs/../../" + "a" * 61
        session.commit()
    with pytest.raises(StorageIntegrityError):
        store.open(file_id)


# --------------------------------------------------------------------- symlinks


def _symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):  # pragma: no cover - e.g. Windows without rights
        pytest.skip("symlinks are not available")


def test_symlinked_shard_folder_is_refused(store, storage_root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    data = b"escape attempt"
    digest = sha(data)
    (storage_root / "blobs").mkdir(parents=True)
    _symlink_or_skip(storage_root / "blobs" / digest[:2], outside)

    with pytest.raises(StorageIntegrityError):
        store.ingest(io.BytesIO(data), max_bytes=100)
    assert list(outside.rglob("*")) == []
    assert tmp_files(storage_root) == []


def test_symlinked_blob_is_refused_on_open(store, storage_root, tmp_path):
    data = b"real content"
    file_id = store.ingest(io.BytesIO(data), max_bytes=100).file.id
    path = blob_path(storage_root, data)
    decoy = tmp_path / "decoy"
    decoy.write_bytes(data)
    path.unlink()
    _symlink_or_skip(path, decoy)

    with pytest.raises(StorageIntegrityError):
        store.open(file_id)
    assert store.verify(file_id) is VerifyStatus.NOT_REGULAR_FILE


def test_symlinked_blobs_folder_is_refused(store, storage_root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    storage_root.mkdir()
    _symlink_or_skip(storage_root / "blobs", outside)
    with pytest.raises(StorageIntegrityError):
        store.ingest(io.BytesIO(b"data"), max_bytes=100)


def test_storage_root_that_is_a_file_is_unavailable(tmp_path, session_factory):
    root = tmp_path / "not-a-folder"
    root.write_text("oops")
    with pytest.raises(StorageUnavailableError) as caught:
        FileStore(root, session_factory).ingest(io.BytesIO(b"data"), max_bytes=100)
    assert str(tmp_path) not in caught.value.message


# --------------------------------------------------------- references and deletion


def test_shared_content_survives_until_the_last_reference_is_removed(
    store, storage_root, session_factory
):
    data = b"used by two owners"
    file_id = referenced(store, session_factory, data, OWNER_A, original_filename="a.pdf")
    assert referenced(store, session_factory, data, OWNER_B, original_filename="b.pdf") == file_id

    with session_factory() as session:
        assert store.remove_reference(session, file_id, OWNER_A) is False
        session.commit()
    assert blob_path(storage_root, data).exists()
    assert store.verify(file_id) is VerifyStatus.OK

    with session_factory() as session:
        assert store.remove_reference(session, file_id, OWNER_B) is True
        assert blob_path(storage_root, data).exists()  # not before the commit
        session.commit()
    assert not blob_path(storage_root, data).exists()
    assert count(session_factory, StoredFile) == 0
    assert count(session_factory, FileReference) == 0


def test_rolled_back_removal_keeps_everything(store, storage_root, session_factory):
    data = b"keep me"
    file_id = referenced(store, session_factory, data)
    with session_factory() as session:
        assert store.remove_reference(session, file_id, OWNER_A) is True
        session.rollback()
        session.commit()  # a later commit must not unlink the blob either

    assert blob_path(storage_root, data).exists()
    assert store.verify(file_id) is VerifyStatus.OK
    assert count(session_factory, FileReference) == 1


def test_removing_an_unknown_reference_is_a_no_op(store, session_factory):
    file_id = referenced(store, session_factory, b"data")
    with session_factory() as session:
        assert store.remove_reference(session, file_id, OWNER_B) is False
        assert store.remove_reference(session, "missing", OWNER_A) is False


def test_add_reference_is_idempotent(store, session_factory):
    file_id = referenced(store, session_factory, b"data", original_filename="first.pdf")
    with session_factory() as session:
        store.add_reference(session, file_id, OWNER_A, original_filename="second.pdf")
        session.commit()
    with session_factory() as session:
        reference = session.scalars(select(FileReference)).one()
        assert reference.original_filename == "first.pdf"


def test_add_reference_does_not_commit(store, session_factory):
    file_id = store.ingest(io.BytesIO(b"data"), max_bytes=100).file.id
    with session_factory() as session:
        store.add_reference(session, file_id, OWNER_A)
        session.rollback()
    assert count(session_factory, FileReference) == 0


def test_referenced_row_cannot_be_deleted_directly(store, session_factory):
    file_id = referenced(store, session_factory, b"protected")
    with session_factory() as session:
        with pytest.raises(IntegrityError):
            session.execute(delete(StoredFile).where(StoredFile.id == file_id))
            session.flush()
        session.rollback()
    assert store.get(file_id).id == file_id


def test_reingest_after_scheduled_unlink_keeps_the_blob(
    store, storage_root, session_factory, monkeypatch
):
    """Removing the last reference while the same bytes are re-ingested is safe."""
    data = b"racy content"
    file_id = referenced(store, session_factory, data)

    with session_factory() as session:
        store.remove_reference(session, file_id, OWNER_A)
        # Simulate another caller ingesting the same bytes between the row deletion
        # and the post-commit unlink: delay the unlink until after a re-ingest.
        original = store._unlink_if_unreferenced
        reingested = {}

        def unlink_after_reingest(digest):
            reingested["result"] = store.ingest(io.BytesIO(data), max_bytes=100)
            return original(digest)

        monkeypatch.setattr(store, "_unlink_if_unreferenced", unlink_after_reingest)
        session.commit()

    new_id = reingested["result"].file.id
    assert new_id != file_id
    assert blob_path(storage_root, data).exists()
    assert store.verify(new_id) is VerifyStatus.OK


# ------------------------------------------------------------- garbage collection


def test_gc_removes_stale_temp_files_unreferenced_rows_and_orphans(
    store, storage_root, session_factory
):
    kept = referenced(store, session_factory, b"kept")
    unreferenced = store.ingest(io.BytesIO(b"nobody uses me"), max_bytes=100).file
    (storage_root / "tmp" / "abc.part").write_bytes(b"interrupted")
    orphan = blob_path(storage_root, b"orphan bytes")
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_bytes(b"orphan bytes")
    stray = storage_root / "blobs" / "README.txt"
    stray.write_text("not ours")

    report = store.collect_garbage(min_age=ZERO)

    assert report.temp_files_removed == 1
    assert report.unreferenced_files_removed == 1
    assert report.orphan_blobs_removed == 1
    assert report.missing_blobs == []
    assert report.unexpected_entries == ["blobs/README.txt"]
    assert stray.exists()  # reported, never deleted
    assert not orphan.exists()
    assert not blob_path(storage_root, b"nobody uses me").exists()
    with pytest.raises(StoredFileNotFoundError):
        store.get(unreferenced.id)
    assert store.verify(kept) is VerifyStatus.OK


def test_gc_grace_period_keeps_recent_items(store, storage_root, session_factory):
    store.ingest(io.BytesIO(b"just ingested"), max_bytes=100)
    (storage_root / "tmp" / "new.part").write_bytes(b"in progress")

    report = store.collect_garbage(min_age=timedelta(hours=1))

    assert report.temp_files_removed == 0
    assert report.unreferenced_files_removed == 0
    assert count(session_factory, StoredFile) == 1
    assert (storage_root / "tmp" / "new.part").exists()


def test_gc_on_empty_storage(store):
    report = store.collect_garbage(min_age=ZERO)
    assert report.temp_files_removed == report.orphan_blobs_removed == 0


# ---------------------------------------------------------------- test isolation


def test_tests_do_not_use_the_real_storage_folder(store, storage_root):
    store.ingest(io.BytesIO(b"isolated"), max_bytes=100)
    assert storage_root.is_relative_to(storage_root.parent)
    assert not storage_root.is_relative_to(REPO_ROOT / "data")


# ------------------------------------------------------- review regressions (PR #33)


def _open_fd_count() -> int:
    fd_dir = Path("/proc/self/fd")
    if not fd_dir.is_dir():  # pragma: no cover - non-Linux
        pytest.skip("cannot count open file descriptors on this platform")
    return len(list(fd_dir.iterdir()))


def test_verify_reads_through_a_managed_descriptor_and_releases_it(store, storage_root):
    file_id = store.ingest(io.BytesIO(b"verify me" * 1000), max_bytes=100_000).file.id
    before = _open_fd_count()
    for _ in range(50):
        assert store.verify(file_id) is VerifyStatus.OK
    blob_path(storage_root, b"verify me" * 1000).write_bytes(b"X" * 9000)
    for _ in range(50):
        assert store.verify(file_id) is VerifyStatus.HASH_MISMATCH
    assert _open_fd_count() == before


def test_open_and_ingest_release_descriptors(store):
    def cycle() -> None:
        file_id = store.ingest(io.BytesIO(b"same"), max_bytes=10).file.id
        with store.open(file_id) as handle:
            handle.read()
        with pytest.raises(FileTooLargeError):
            store.ingest(io.BytesIO(b"too large"), max_bytes=3)

    cycle()  # warm up: the SQLite connection pool opens its connection once
    before = _open_fd_count()
    for _ in range(30):
        cycle()
    assert _open_fd_count() == before


def test_reingest_repairs_same_size_corruption_of_a_known_blob(store, storage_root):
    data = b"the original lecture notes"
    file_id = store.ingest(io.BytesIO(data), max_bytes=100).file.id
    path = blob_path(storage_root, data)
    path.write_bytes(b"X" * len(data))  # corrupted, size unchanged, row still present
    assert store.verify(file_id) is VerifyStatus.HASH_MISMATCH

    result = store.ingest(io.BytesIO(data), max_bytes=100)

    assert result.deduplicated is True
    assert result.file.id == file_id
    assert path.read_bytes() == data
    assert store.verify(file_id) is VerifyStatus.OK
    assert tmp_files(storage_root) == []
