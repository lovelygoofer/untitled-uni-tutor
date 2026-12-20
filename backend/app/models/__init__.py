"""SQLAlchemy models.

Import every model module here so ``Base.metadata`` knows about all tables
(Alembic relies on this when generating migrations).
"""

from app.models.audit_event import AuditEvent
from app.models.extraction import Extraction, ExtractionBlock
from app.models.stored_file import FileReference, StoredFile

__all__ = ["AuditEvent", "Extraction", "ExtractionBlock", "FileReference", "StoredFile"]
