"""Value types returned by the FileStore. None of them contain absolute paths."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal, get_args

# Who may hold a reference to a stored file. Validated in Python (not a database
# CHECK) so a new owner type does not need a migration. Owner tables arrive with
# their features (#31 importer, #8 submissions); the FileStore never reads them.
OwnerType = Literal["resource", "submission_file", "user_upload"]
OWNER_TYPES: frozenset[str] = frozenset(get_args(OwnerType))

# Spec defaults (docs/specs/file-ingestion.md section 5). Callers pass the one that
# applies as ``max_bytes``; the FileStore has no implicit limit of its own.
UPLOAD_MAX_BYTES = 50 * 1024 * 1024
COURSE_RESOURCE_MAX_BYTES = 200 * 1024 * 1024

MAX_ORIGINAL_FILENAME_LENGTH = 1024


@dataclass(frozen=True)
class FileOwnerRef:
    """Identifies one owner of a reference, e.g. ``FileOwnerRef("resource", resource_id)``."""

    owner_type: OwnerType
    owner_id: str


@dataclass(frozen=True)
class StoredFileInfo:
    """Metadata about stored bytes. ``storage_relpath`` is relative to the storage root."""

    id: str
    sha256: str
    size_bytes: int
    detected_mime: str | None
    detected_kind: str
    storage_relpath: str
    created_at: datetime


@dataclass(frozen=True)
class IngestResult:
    file: StoredFileInfo
    deduplicated: bool  # True when identical bytes were already stored


class VerifyStatus(StrEnum):
    OK = "ok"
    MISSING = "missing"
    NOT_REGULAR_FILE = "not_regular_file"
    SIZE_MISMATCH = "size_mismatch"
    HASH_MISMATCH = "hash_mismatch"


@dataclass
class GcReport:
    temp_files_removed: int = 0
    unreferenced_files_removed: int = 0
    orphan_blobs_removed: int = 0
    # File ids whose blob is missing or damaged. Reported only, never auto-deleted.
    missing_blobs: list[str] = field(default_factory=list)
    # Relative paths under the storage root that the store did not create. Reported only.
    unexpected_entries: list[str] = field(default_factory=list)
