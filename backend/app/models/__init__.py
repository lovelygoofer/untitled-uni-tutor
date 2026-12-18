"""SQLAlchemy models.

Import every model module here so ``Base.metadata`` knows about all tables
(Alembic relies on this when generating migrations).
"""

from app.models.audit_event import AuditEvent

__all__ = ["AuditEvent"]
