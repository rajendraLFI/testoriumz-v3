"""The document tables' definitions (Task 3a.2; decision 0016, P3). No database needed;
the live migration test checks that Postgres enforces the same rules."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Table, UniqueConstraint

from testoriumz.db.all_models import Base

TABLES = {
    "documents": {
        "id",
        "tenant_id",
        "project_id",
        "title",
        "title_stem",
        "created_by",
        "created_at",
    },
    "document_versions": {
        "id",
        "tenant_id",
        "project_id",
        "document_id",
        "number",
        "sha256",
        "file_key",
        "file_name",
        "media_type",
        "size",
        "pages",
        "parse_status",
        "review_status",
        "quarantine_reasons",
        "parser",
        "job_id",
        "uploaded_by",
        "created_at",
        "deleted_at",
    },
    "blocks": {
        "id",
        "tenant_id",
        "project_id",
        "document_version_id",
        "position",
        "kind",
        "text",
        "page",
        "path",
        "level",
        "start",
        "end",
        "flags",
        "created_at",
    },
}


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def test_columns() -> None:
    for name, columns in TABLES.items():
        assert {c.name for c in _table(name).columns} == columns, name


def test_uniques_checks_and_foreign_keys() -> None:
    def uniques(table: Table) -> set[tuple[str, ...]]:
        return {
            tuple(c.name for c in con.columns)
            for con in table.constraints
            if isinstance(con, UniqueConstraint)
        }

    def checks(table: Table) -> set[str]:
        return {str(c.name) for c in table.constraints if isinstance(c, CheckConstraint)}

    def restricts(table: Table) -> dict[str, str | None]:
        return {
            con.column_keys[0]: con.ondelete
            for con in table.constraints
            if isinstance(con, ForeignKeyConstraint)
        }

    versions, blocks = _table("document_versions"), _table("blocks")
    assert ("document_id", "number") in uniques(versions)
    assert ("document_version_id", "position") in uniques(blocks)
    assert checks(versions) == {
        "ck_document_versions_parse_status_allowed",
        "ck_document_versions_review_status_allowed",
    }
    assert checks(blocks) == {"ck_blocks_kind_allowed"}
    assert restricts(versions) == {"document_id": "RESTRICT"}
    assert restricts(blocks) == {"document_version_id": "RESTRICT"}
