"""Shared local file storage. See ``store.py`` and ``docs/STORAGE.md``."""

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
from app.services.files.store import (
    DEFAULT_GC_MIN_AGE,
    FileStore,
    blob_relpath,
    build_file_store,
    get_file_store,
)
from app.services.files.types import (
    FileOwnerRef,
    GcReport,
    IngestResult,
    StoredFileInfo,
    VerifyStatus,
)

__all__ = [
    "DEFAULT_GC_MIN_AGE",
    "BlobMissingError",
    "FileOwnerRef",
    "FileStore",
    "FileStoreError",
    "FileTooLargeError",
    "GcReport",
    "IngestResult",
    "InvalidFileMetadataError",
    "StorageFullError",
    "StorageIntegrityError",
    "StorageUnavailableError",
    "StoredFileInfo",
    "StoredFileNotFoundError",
    "VerifyStatus",
    "blob_relpath",
    "build_file_store",
    "get_file_store",
]
