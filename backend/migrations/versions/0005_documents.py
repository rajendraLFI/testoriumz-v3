"""Documents, versions and blocks (Task 3a.2; decision 0016, P3).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())


def _tenant_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
    ]


def _restrict(column: str, target: str, name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [target], name=op.f(name), ondelete="RESTRICT")


def upgrade() -> None:
    op.create_table(
        "documents",
        *_tenant_columns(),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("title_stem", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
    )
    op.create_index("ix_documents_scope", "documents", ["tenant_id", "project_id", "created_at"])

    op.create_table(
        "document_versions",
        *_tenant_columns(),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("file_key", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("pages", sa.Integer(), nullable=True),
        sa.Column("parse_status", sa.Text(), nullable=False),
        sa.Column("review_status", sa.Text(), nullable=False),
        sa.Column("quarantine_reasons", JSONB, nullable=False),
        sa.Column("parser", JSONB, nullable=False),
        sa.Column("job_id", sa.Text(), nullable=True),
        sa.Column("uploaded_by", sa.Text(), nullable=False),
        sa.Column("deleted_at", TZ, nullable=True),
        sa.CheckConstraint(
            "parse_status IN ('queued', 'parsing', 'parsed', 'requires_review', 'failed')",
            name=op.f("ck_document_versions_parse_status_allowed"),
        ),
        sa.CheckConstraint(
            "review_status IN ('clear', 'quarantined', 'released', 'rejected')",
            name=op.f("ck_document_versions_review_status_allowed"),
        ),
        _restrict("document_id", "documents.id", "fk_document_versions_document_id_documents"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_versions")),
        sa.UniqueConstraint(
            "document_id", "number", name=op.f("uq_document_versions_document_id_number")
        ),
    )
    op.create_index(
        "ix_document_versions_scope",
        "document_versions",
        ["tenant_id", "project_id", "created_at"],
    )
    op.create_index(
        "ix_document_versions_sha256", "document_versions", ["tenant_id", "project_id", "sha256"]
    )

    op.create_table(
        "blocks",
        *_tenant_columns(),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("path", JSONB, nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("flags", JSONB, nullable=False),
        sa.CheckConstraint(
            "kind IN ('heading', 'paragraph', 'list_item', 'table', 'cell', 'image')",
            name=op.f("ck_blocks_kind_allowed"),
        ),
        _restrict(
            "document_version_id",
            "document_versions.id",
            "fk_blocks_document_version_id_document_versions",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_blocks")),
        sa.UniqueConstraint(
            "document_version_id", "position", name=op.f("uq_blocks_document_version_id_position")
        ),
    )


def downgrade() -> None:
    op.drop_table("blocks")
    op.drop_index("ix_document_versions_sha256", table_name="document_versions")
    op.drop_index("ix_document_versions_scope", table_name="document_versions")
    op.drop_table("document_versions")
    op.drop_index("ix_documents_scope", table_name="documents")
    op.drop_table("documents")
