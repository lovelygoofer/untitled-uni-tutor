"""SQLAlchemy models.

Import every model module here so ``Base.metadata`` knows about all tables
(Alembic relies on this when generating migrations).
"""

from app.models.ai_operation import AIOperation
from app.models.audit_event import AuditEvent
from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem
from app.models.evaluation import Evaluation, EvaluationItem, EvaluationReview
from app.models.extraction import Extraction, ExtractionBlock
from app.models.stored_file import FileReference, StoredFile
from app.models.submission import Submission, SubmissionFile
from app.models.summary import ResourceSummary

__all__ = [
    "AIOperation",
    "Assignment",
    "AuditEvent",
    "Course",
    "Evaluation",
    "EvaluationItem",
    "EvaluationReview",
    "Extraction",
    "ExtractionBlock",
    "FileReference",
    "ImportRun",
    "Resource",
    "ResourceSummary",
    "StoredFile",
    "Submission",
    "SubmissionFile",
    "SyllabusItem",
]
