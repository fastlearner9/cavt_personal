import re

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import configure_mappers

from app.models import (
    Base,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    FilingPreview,
)


def test_all_schema_tables_are_mapped() -> None:
    configure_mappers()

    assert set(Base.metadata.tables) == {
        "users",
        "roles",
        "user_roles",
        "documents",
        "document_pages",
        "document_acl",
        "document_role_acl",
        "chunks",
        "record_links",
        "filing_previews",
        "audit_events",
    }


def test_document_version_is_unique_within_logical_document() -> None:
    constraints = Document.__table__.constraints

    assert any(
        isinstance(constraint, UniqueConstraint)
        and {column.name for column in constraint.columns}
        == {"logical_document_id", "version"}
        for constraint in constraints
    )


def test_source_record_and_version_are_unique() -> None:
    constraints = Document.__table__.constraints

    assert any(
        isinstance(constraint, UniqueConstraint)
        and {column.name for column in constraint.columns}
        == {"source", "source_record_id", "version"}
        for constraint in constraints
    )


def test_document_metadata_columns_have_expected_types_and_nullability() -> None:
    columns = Document.__table__.c
    expected_types = {
        "source": (String, 100),
        "source_record_id": (String, 255),
        "reference": (String, 255),
        "family": (String, 255),
        "language": (String, 35),
        "status": (String, 50),
        "date": (Date, None),
        "kind": (String, 100),
        "supersedes_document_id": (Integer, None),
        "closed_by": (String, 255),
        "due_date": (Date, None),
        "partner": (String, 150),
        "file_path": (Text, None),
        "content_hash": (String, 128),
        "ingestion_status": (String, 20),
    }

    for name, (type_, length) in expected_types.items():
        column = columns[name]
        assert isinstance(column.type, type_)
        assert column.nullable
        assert column.default is None
        assert column.server_default is None
        if length is not None:
            assert column.type.length == length


def test_document_supersedes_is_a_restricted_self_reference() -> None:
    supersedes = Document.__table__.c.supersedes_document_id
    foreign_key = next(iter(supersedes.foreign_keys))
    check_constraint = next(
        constraint
        for constraint in Document.__table__.constraints
        if constraint.name == "ck_documents_supersedes_not_self"
    )

    assert foreign_key.target_fullname == "documents.id"
    assert foreign_key.ondelete == "RESTRICT"
    assert str(check_constraint.sqltext) == (
        "supersedes_document_id IS NULL OR supersedes_document_id <> id"
    )


def test_existing_document_fields_and_direct_acl_schema_are_preserved() -> None:
    document_columns = Document.__table__.c
    acl_columns = DocumentACL.__table__.c

    assert {
        "id",
        "logical_document_id",
        "title",
        "document_type",
        "owner_id",
        "department",
        "version",
        "original_filename",
        "created_at",
        "updated_at",
    }.issubset(document_columns.keys())
    assert set(acl_columns.keys()) == {
        "id",
        "document_id",
        "user_id",
        "permission",
    }
    assert any(
        isinstance(constraint, UniqueConstraint)
        and {column.name for column in constraint.columns}
        == {"document_id", "user_id"}
        for constraint in DocumentACL.__table__.constraints
    )


def test_document_role_acl_has_expected_constraints_and_foreign_keys() -> None:
    table = DocumentRoleACL.__table__
    foreign_keys = {
        foreign_key.parent.name: foreign_key for foreign_key in table.foreign_keys
    }
    unique_constraint = next(
        constraint
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    )
    permission_constraint = next(
        constraint
        for constraint in table.constraints
        if constraint.name == "ck_document_role_acl_permission"
    )

    assert table.c.id.primary_key
    assert not table.c.document_id.nullable
    assert not table.c.role_id.nullable
    assert not table.c.permission.nullable
    assert isinstance(table.c.permission.type, String)
    assert table.c.permission.type.length == 10
    assert foreign_keys["document_id"].target_fullname == "documents.id"
    assert foreign_keys["role_id"].target_fullname == "roles.id"
    assert foreign_keys["document_id"].ondelete == "RESTRICT"
    assert foreign_keys["role_id"].ondelete == "RESTRICT"
    assert {column.name for column in unique_constraint.columns} == {
        "document_id",
        "role_id",
    }
    assert str(permission_constraint.sqltext) == "permission IN ('read', 'write')"
    assert "ix_document_role_acl_role_id" in {
        index.name for index in table.indexes
    }


def test_document_role_acl_does_not_change_direct_acl_grant_model() -> None:
    assert "user_id" in DocumentACL.__table__.c
    assert "role_id" not in DocumentACL.__table__.c
    assert "user_id" not in DocumentRoleACL.__table__.c


def test_chunk_embedding_has_expected_dimension() -> None:
    assert Chunk.__table__.c.embedding.type.dim == 1024
    assert Chunk.__table__.c.embedding.nullable is True
    assert Chunk.__table__.c.embedding_384.type.dim == 384


def test_document_ingestion_status_and_warnings_columns() -> None:
    columns = Document.__table__.c
    assert columns.ingestion_status.nullable is True
    assert columns.ingestion_warnings.nullable is True
    constraint = next(
        constraint
        for constraint in Document.__table__.constraints
        if constraint.name == "ck_documents_ingestion_status"
    )
    assert str(constraint.sqltext) == (
        "ingestion_status IS NULL OR ingestion_status IN "
        "('success', 'partial', 'failed')"
    )


def test_ingested_documents_require_source_identity_but_legacy_rows_do_not() -> None:
    constraint = next(
        constraint
        for constraint in Document.__table__.constraints
        if constraint.name == "ck_documents_ingestion_identity"
    )

    assert str(constraint.sqltext) == (
        "ingestion_status IS NULL OR "
        "(source IS NOT NULL AND source_record_id IS NOT NULL)"
    )


def test_document_page_schema_and_document_relationship() -> None:
    table = DocumentPage.__table__
    foreign_key = next(iter(table.c.document_id.foreign_keys))

    assert set(table.c.keys()) == {
        "document_id",
        "page_number",
        "original_text",
        "weak_ocr",
        "ocr_confidence",
        "ocr_provider",
    }
    assert {column.name for column in table.primary_key.columns} == {
        "document_id",
        "page_number",
    }
    assert foreign_key.target_fullname == "documents.id"
    assert foreign_key.ondelete == "RESTRICT"
    assert table.c.document_id.nullable is False
    assert table.c.page_number.nullable is False
    assert isinstance(table.c.original_text.type, Text)
    assert table.c.original_text.nullable is False
    assert isinstance(table.c.weak_ocr.type, Boolean)
    assert table.c.weak_ocr.nullable is False
    assert Document.__mapper__.relationships["pages"].mapper.class_ is DocumentPage
    assert DocumentPage.__mapper__.relationships["document"].mapper.class_ is Document


def test_chunk_staging_columns_preserve_existing_embedding_and_keys() -> None:
    table = Chunk.__table__

    assert table.c.id.primary_key
    assert table.c.document_id.nullable is False
    assert table.c.page_number.nullable is False
    assert table.c.chunk_index.nullable is False
    assert table.c.original_text.nullable is False
    assert table.c.normalized_text.nullable is False
    assert table.c.created_at.nullable is False
    assert table.c.embedding.type.dim == 1024
    assert table.c.embedding.nullable is True
    assert isinstance(table.c.embedding_model.type, String)
    assert table.c.embedding_model.nullable is True
    assert table.c.embedding_model.default is None
    assert isinstance(table.c.weak_ocr.type, Boolean)
    assert table.c.weak_ocr.nullable is True
    assert table.c.weak_ocr.default is None
    assert table.c.embedding_384.type.dim == 384
    assert table.c.embedding_384.nullable is True
    assert table.c.embedding_384.default is None
    assert any(
        constraint.name == "ck_chunks_has_embedding"
        for constraint in table.constraints
    )
    assert not any(
        foreign_key.target_fullname.startswith("document_pages.")
        for foreign_key in table.foreign_keys
    )
    assert any(
        isinstance(constraint, UniqueConstraint)
        and {column.name for column in constraint.columns}
        == {"document_id", "page_number", "chunk_index"}
        for constraint in table.constraints
    )


def test_updated_at_is_marked_as_database_generated() -> None:
    assert Document.__table__.c.updated_at.server_onupdate is not None
    assert FilingPreview.__table__.c.updated_at.server_onupdate is not None


def test_filing_preview_expiry_and_rejection_columns() -> None:
    expires_at = FilingPreview.__table__.c.expires_at
    rejection_reason = FilingPreview.__table__.c.rejection_reason

    assert isinstance(expires_at.type, DateTime)
    assert expires_at.type.timezone
    assert not expires_at.nullable
    assert isinstance(rejection_reason.type, Text)
    assert rejection_reason.nullable


def test_filing_preview_status_constraint_includes_expired_not_confirmed() -> None:
    status_constraint = next(
        constraint
        for constraint in FilingPreview.__table__.constraints
        if constraint.name == "ck_filing_previews_status"
    )
    allowed_statuses = re.findall(r"'([^']+)'", str(status_constraint.sqltext))

    assert allowed_statuses == [
        "pending",
        "approved",
        "rejected",
        "withdrawn",
        "expired",
    ]


def test_filing_preview_guide_citation_remains_textual() -> None:
    guide_citation = FilingPreview.__table__.c.guide_citation

    assert isinstance(guide_citation.type, String)
    assert guide_citation.type.length == 255
    assert not guide_citation.foreign_keys
