"""FileStore errors.

They subclass ``AppError`` so future routes return the standard JSON error shape.
Messages never contain absolute filesystem paths.
"""

from app.core.errors import AppError

_INTEGRITY_MESSAGE = "Local file storage is in an unsafe or inconsistent state."


class FileStoreError(AppError):
    """Base class for all FileStore errors."""


class FileTooLargeError(FileStoreError):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(
            f"The file is larger than the limit of {max_bytes} bytes.",
            code="file_too_large",
            status_code=413,
            details={"max_bytes": max_bytes},
        )


class InvalidFileMetadataError(FileStoreError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="invalid_file_metadata", status_code=400)


class StoredFileNotFoundError(FileStoreError):
    def __init__(self, file_id: str) -> None:
        super().__init__(
            "Stored file not found.",
            code="stored_file_not_found",
            status_code=404,
            details={"file_id": file_id},
        )


class BlobMissingError(FileStoreError):
    """The database knows the file but its bytes are gone from storage."""

    def __init__(self, file_id: str) -> None:
        super().__init__(
            "The stored file's content is missing from local storage.",
            code="stored_file_missing",
            status_code=500,
            details={"file_id": file_id},
        )


class StorageIntegrityError(FileStoreError):
    """Unsafe or inconsistent storage state: symlinks, paths outside the root, bad hashes."""

    def __init__(self, message: str = _INTEGRITY_MESSAGE) -> None:
        super().__init__(message, code="storage_integrity_error", status_code=500)


class StorageFullError(FileStoreError):
    def __init__(self) -> None:
        super().__init__(
            "There is not enough disk space to store the file.",
            code="storage_full",
            status_code=507,
        )


class StorageUnavailableError(FileStoreError):
    def __init__(self) -> None:
        super().__init__(
            "Local file storage is not accessible.",
            code="storage_unavailable",
            status_code=503,
        )
