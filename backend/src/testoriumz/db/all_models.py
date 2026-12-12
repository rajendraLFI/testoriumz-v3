"""Imports every model, so `Base.metadata` is complete for Alembic and tests."""

from testoriumz.audit import AuditLog
from testoriumz.db.base import Base
from testoriumz.jobs.models import JobRun
from testoriumz.modules.documents.models import Document, DocumentBlock, DocumentVersion
from testoriumz.platform.models import (
    IdempotencyKey,
    Project,
    ProjectEnvironment,
    ProjectMember,
    User,
    UserSession,
)

__all__ = [
    "AuditLog",
    "Base",
    "Document",
    "DocumentBlock",
    "DocumentVersion",
    "IdempotencyKey",
    "JobRun",
    "Project",
    "ProjectEnvironment",
    "ProjectMember",
    "User",
    "UserSession",
]
