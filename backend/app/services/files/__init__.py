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
from app.services.files.store import FileStore, blob_relpath, get_file_store
from app.services.files.types import (
    COURSE_RESOURCE_MAX_BYTES,
    UPLOAD_MAX_BYTES,
    FileOwnerRef,
    GcReport,
    IngestResult,
    StoredFileInfo,
    VerifyStatus,
)

__all__ = [
    "COURSE_RESOURCE_MAX_BYTES",
    "UPLOAD_MAX_BYTES",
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
    "get_file_store",
]
