from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth import document_access_condition
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    Role,
    User,
    user_roles,
)
from app.schemas import (
    DocumentChunkIngestion,
    DocumentIngestionRequest,
    DocumentPageIngestion,
    IngestionResult,
)
from app.services.ingestion_persistence import (
    DocumentIngestionPersistenceError,
    DocumentIngestionPersistenceService,
    FailedIngestionResultError,
    PartialIngestionConflictError,
)
from app.postgres_seed import _inherit_version_acls_when_undeclared


@pytest.fixture
def ingestion_session_factory(
    tmp_path: Path,
) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(f"sqlite:///{tmp_path / 'ingestion-test.sqlite'}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    for table in (
        User.__table__,
        Role.__table__,
        user_roles,
        Document.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
        DocumentPage.__table__,
        Chunk.__table__,
        AuditEvent.__table__,
    ):
        table.create(engine)

    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


def create_owner(session_factory: sessionmaker[Session]) -> int:
    with session_factory.begin() as session:
        owner = User(username="ingestion-owner", password_hash="test-hash")
        session.add(owner)
        session.flush()
        return owner.id


def make_request(
    *,
    record_id: str = "P1",
    version: str = "1",
    supersedes: str | None = None,
) -> DocumentIngestionRequest:
    return DocumentIngestionRequest(
        id=record_id,
        version=version,
        source="shared",
        title=f"Record {record_id}",
        document_type="letter",
        reference=f"REF-{record_id}",
        department="records",
        status="approved",
        closed_by="C1",
        file_ref=f"file-{record_id}",
        supersedes=supersedes,
    )


def make_result(
    *,
    status: str = "success",
    text: str = "Original content.",
    page_number: int = 1,
    locator: str | None = None,
) -> IngestionResult:
    return IngestionResult(
        status=status,
        pages=[
            DocumentPageIngestion(
                page_number=page_number,
                original_text=text,
                weak_ocr=False,
            )
        ],
        chunks=[
            DocumentChunkIngestion(
                chunk_id=f"chunk-{page_number}",
                page_number=page_number,
                locator=locator,
                original_text=text,
                normalized_text=text.lower(),
                embedding=[0.25] * 384,
                embedding_model="intfloat/multilingual-e5-small",
                weak_ocr=False,
            )
        ],
        warnings=[],
    )


def make_persistence_service(
    session_factory: sessionmaker[Session],
) -> DocumentIngestionPersistenceService:
    return DocumentIngestionPersistenceService(session_factory)


def get_document_content(
    session_factory: sessionmaker[Session],
    document_id: int,
) -> tuple[Document | None, list[DocumentPage], list[Chunk]]:
    with session_factory() as session:
        document = session.get(Document, document_id)
        pages = list(
            session.scalars(
                select(DocumentPage)
                .where(DocumentPage.document_id == document_id)
                .order_by(DocumentPage.page_number)
            )
        )
        chunks = list(
            session.scalars(
                select(Chunk)
                .where(Chunk.document_id == document_id)
                .order_by(Chunk.page_number, Chunk.chunk_index)
            )
        )
    return document, pages, chunks


def test_persists_document_pages_chunks_and_audit_atomically(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)

    document_id = service.persist(
        make_request(),
        make_result(locator="1.1"),
        owner_id=owner_id,
    )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert document is not None
    assert document.id == document_id
    assert document.source == "shared"
    assert document.source_record_id == "P1"
    assert document.version == "1"
    assert document.owner_id == owner_id
    assert document.title == "Record P1"
    assert document.document_type == "letter"
    assert document.kind == "letter"
    assert document.closed_by == "C1"
    assert document.status == "approved"
    assert document.ingestion_status == "success"
    assert document.ingestion_warnings == []
    assert document.file_path is None
    assert [(page.page_number, page.original_text, page.weak_ocr) for page in pages] == [
        (1, "Original content.", False)
    ]
    assert len(chunks) == 1
    assert chunks[0].page_number == 1
    assert chunks[0].chunk_index == 0
    assert chunks[0].locator == "1.1"
    assert chunks[0].original_text == "Original content."
    assert chunks[0].normalized_text == "original content."
    assert chunks[0].embedding is None
    assert chunks[0].embedding_384 == [0.25] * 384
    assert chunks[0].embedding_model == "intfloat/multilingual-e5-small"
    assert chunks[0].weak_ocr is False
    with ingestion_session_factory() as session:
        audit = session.scalar(select(AuditEvent))
    assert audit is not None
    assert audit.action == "document-ingestion-created"
    assert audit.resource_id == document_id


def test_explicit_empty_acl_leaves_document_unreadable(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    document_id = make_persistence_service(ingestion_session_factory).persist(
        make_request(),
        make_result(),
        owner_id=owner_id,
        allowed_user_ids=(),
        allowed_role_ids=(),
    )

    with ingestion_session_factory() as session:
        assert session.scalars(
            select(DocumentACL).where(DocumentACL.document_id == document_id)
        ).all() == []
        assert session.scalars(
            select(DocumentRoleACL).where(
                DocumentRoleACL.document_id == document_id
            )
        ).all() == []
        assert session.scalar(
            select(Document.id).where(
                Document.id == document_id,
                document_access_condition(owner_id, "read"),
            )
        ) is None


def test_persists_reply_reference_by_source_record_id(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    reply_document_id = service.persist(
        make_request(record_id="reply-record"),
        make_result(),
        owner_id=owner_id,
    )
    source_request = make_request(record_id="source-record").model_copy(
        update={"reply_id": "reply-record"}
    )

    source_document_id = service.persist(
        source_request,
        make_result(),
        owner_id=owner_id,
    )

    with ingestion_session_factory() as session:
        source_document = session.get(Document, source_document_id)
    assert source_document is not None
    assert source_document.replied_by_id == reply_document_id


def test_successful_reingestion_replaces_content_without_duplicate_document(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    request = make_request()
    document_id = service.persist(request, make_result(), owner_id=owner_id)

    updated_id = service.persist(
        request,
        make_result(text="Replacement content.", page_number=2),
        owner_id=owner_id,
    )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert updated_id == document_id
    assert document is not None
    assert [(page.page_number, page.original_text) for page in pages] == [
        (2, "Replacement content.")
    ]
    assert [(chunk.page_number, chunk.chunk_index) for chunk in chunks] == [(2, 0)]
    with ingestion_session_factory() as session:
        document_count = session.scalar(
            select(func.count()).select_from(Document)
        )
        audit_count = session.scalar(
            select(func.count()).select_from(AuditEvent)
        )
    assert document_count == 1
    assert audit_count == 2


@pytest.mark.parametrize("existing_status", [None, "success"])
def test_partial_result_does_not_replace_existing_valid_content(
    ingestion_session_factory: sessionmaker[Session],
    existing_status: str | None,
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    request = make_request()
    document_id = service.persist(request, make_result(), owner_id=owner_id)
    if existing_status is None:
        with ingestion_session_factory.begin() as session:
            document = session.get(Document, document_id)
            assert document is not None
            document.ingestion_status = None

    with pytest.raises(PartialIngestionConflictError):
        service.persist(
            request,
            make_result(status="partial", text="Partial replacement."),
            owner_id=owner_id,
        )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert document is not None
    assert document.ingestion_status == existing_status
    assert [page.original_text for page in pages] == ["Original content."]
    assert [chunk.original_text for chunk in chunks] == ["Original content."]
    with ingestion_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1


def test_partial_result_can_create_a_document_with_explicit_partial_status(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)

    document_id = make_persistence_service(ingestion_session_factory).persist(
        make_request(),
        make_result(status="partial"),
        owner_id=owner_id,
    )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert document is not None
    assert document.ingestion_status == "partial"
    assert len(pages) == len(chunks) == 1


def test_failed_result_never_persists_or_replaces_existing_content(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    request = make_request()
    document_id = service.persist(request, make_result(), owner_id=owner_id)

    with pytest.raises(FailedIngestionResultError):
        service.persist(
            request,
            make_result(status="failed", text="Failed replacement."),
            owner_id=owner_id,
        )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert document is not None
    assert document.ingestion_status == "success"
    assert [page.original_text for page in pages] == ["Original content."]
    assert [chunk.original_text for chunk in chunks] == ["Original content."]


def test_chunks_must_reference_returned_pages(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    result = make_result(page_number=2)
    result.pages = [
        DocumentPageIngestion(
            page_number=1,
            original_text="Page one.",
            weak_ocr=False,
        )
    ]

    with pytest.raises(
        DocumentIngestionPersistenceError,
        match="Every chunk must reference a page",
    ):
        make_persistence_service(ingestion_session_factory).persist(
            make_request(),
            result,
            owner_id=owner_id,
        )

    with ingestion_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0


def test_invalid_embeddings_are_rejected_before_persistence(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    valid_result = make_result()
    invalid_chunk = DocumentChunkIngestion.model_construct(
        chunk_id="invalid",
        page_number=1,
        original_text="Invalid embedding.",
        normalized_text="invalid embedding.",
        embedding=[float("nan")] * 384,
        embedding_model="test",
        weak_ocr=False,
    )
    invalid_result = IngestionResult.model_construct(
        status="success",
        pages=valid_result.pages,
        chunks=[invalid_chunk],
        warnings=[],
    )

    with pytest.raises(
        DocumentIngestionPersistenceError,
        match="Invalid ingestion request or result",
    ):
        make_persistence_service(ingestion_session_factory).persist(
            make_request(),
            invalid_result,
            owner_id=owner_id,
        )

    with ingestion_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0


def test_new_version_inherits_logical_id_and_records_supersedes(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    original_id = service.persist(
        make_request(record_id="P1"),
        make_result(),
        owner_id=owner_id,
    )
    original, _, _ = get_document_content(
        ingestion_session_factory,
        original_id,
    )
    assert original is not None

    reply_id = service.persist(
        make_request(record_id="P2", version="2", supersedes="P1"),
        make_result(text="New version."),
        owner_id=owner_id,
    )

    reply, _, _ = get_document_content(ingestion_session_factory, reply_id)
    assert reply is not None
    assert reply.logical_document_id == original.logical_document_id
    assert reply.supersedes_document_id == original_id


def test_new_version_inherits_explicit_user_and_role_permissions(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    with ingestion_session_factory.begin() as session:
        reviewer = User(username="inherited-reviewer", password_hash="test-hash")
        role = Role(name="inherited-review-role")
        session.add_all([reviewer, role])
        session.flush()
        reviewer_id = reviewer.id
        role_id = role.id

    service = make_persistence_service(ingestion_session_factory)
    original_id = service.persist(
        make_request(record_id="PARENT"),
        make_result(),
        owner_id=owner_id,
    )
    with ingestion_session_factory.begin() as session:
        session.add(
            DocumentACL(
                document_id=original_id,
                user_id=reviewer_id,
                permission="write",
            )
        )
        session.add(
            DocumentRoleACL(
                document_id=original_id,
                role_id=role_id,
                permission="read",
            )
        )

    child_id = service.persist(
        make_request(record_id="CHILD", version="2", supersedes="PARENT"),
        make_result(text="Second version."),
        owner_id=owner_id,
    )

    with ingestion_session_factory() as session:
        inherited_user = session.scalar(
            select(DocumentACL).where(
                DocumentACL.document_id == child_id,
                DocumentACL.user_id == reviewer_id,
            )
        )
        inherited_role = session.scalar(
            select(DocumentRoleACL).where(
                DocumentRoleACL.document_id == child_id,
                DocumentRoleACL.role_id == role_id,
            )
        )
        child_users = set(
            session.scalars(
                select(DocumentACL.user_id).where(
                    DocumentACL.document_id == child_id
                )
            )
        )

    assert inherited_user is not None
    assert inherited_user.permission == "write"
    assert inherited_role is not None
    assert inherited_role.permission == "read"
    assert owner_id in child_users
    assert reviewer_id in child_users
    assert len(child_users) == 2


def test_seeded_version_with_declared_acl_hides_title_from_old_reader(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    with ingestion_session_factory.begin() as session:
        old_reader = User(username="old-version-reader", password_hash="test-hash")
        new_reader = User(username="new-version-reader", password_hash="test-hash")
        session.add_all([old_reader, new_reader])
        session.flush()
        old_reader_id = old_reader.id
        new_reader_id = new_reader.id

    parent_id = make_persistence_service(ingestion_session_factory).persist(
        make_request(record_id="ACL-PARENT"),
        make_result(),
        owner_id=owner_id,
    )
    with ingestion_session_factory.begin() as session:
        session.add(
            DocumentACL(
                document_id=parent_id,
                user_id=old_reader_id,
                permission="read",
            )
        )
        parent = session.get(Document, parent_id)
        assert parent is not None
        child = Document(
            source="shared",
            source_record_id="ACL-CHILD",
            title="Restricted current version title",
            document_type="procedure",
            owner_id=owner_id,
            version="2",
            logical_document_id=parent.logical_document_id,
            supersedes_document_id=parent_id,
        )
        session.add(child)
        session.flush()
        child_id = child.id
        session.add(
            DocumentACL(
                document_id=child_id,
                user_id=new_reader_id,
                permission="read",
            )
        )
        _inherit_version_acls_when_undeclared(
            session,
            child,
            parent,
            has_declared_acls=True,
        )

    with ingestion_session_factory() as session:
        visible_titles = list(
            session.scalars(
                select(Document.title).where(
                    Document.id == child_id,
                    document_access_condition(old_reader_id, "read"),
                )
            )
        )
        new_reader_titles = list(
            session.scalars(
                select(Document.title).where(
                    Document.id == child_id,
                    document_access_condition(new_reader_id, "read"),
                )
            )
        )

    assert visible_titles == []
    assert new_reader_titles == ["Restricted current version title"]


def test_seeded_version_without_declared_acl_inherits_parent_permissions(
    ingestion_session_factory: sessionmaker[Session],
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    with ingestion_session_factory.begin() as session:
        reader = User(username="inherited-seed-reader", password_hash="test-hash")
        role = Role(name="inherited-seed-role")
        session.add_all([reader, role])
        session.flush()
        reader_id = reader.id
        role_id = role.id

    parent_id = make_persistence_service(ingestion_session_factory).persist(
        make_request(record_id="INHERIT-PARENT"),
        make_result(),
        owner_id=owner_id,
    )
    with ingestion_session_factory.begin() as session:
        session.add_all(
            [
                DocumentACL(
                    document_id=parent_id,
                    user_id=reader_id,
                    permission="read",
                ),
                DocumentRoleACL(
                    document_id=parent_id,
                    role_id=role_id,
                    permission="read",
                ),
            ]
        )
        parent = session.get(Document, parent_id)
        assert parent is not None
        child = Document(
            source="shared",
            source_record_id="INHERIT-CHILD",
            title="Inherited current version title",
            document_type="procedure",
            owner_id=owner_id,
            version="2",
            logical_document_id=parent.logical_document_id,
            supersedes_document_id=parent_id,
        )
        session.add(child)
        session.flush()
        child_id = child.id
        _inherit_version_acls_when_undeclared(
            session,
            child,
            parent,
            has_declared_acls=False,
        )

    with ingestion_session_factory() as session:
        inherited_user_title = session.scalar(
            select(Document.title).where(
                Document.id == child_id,
                document_access_condition(reader_id, "read"),
            )
        )
        inherited_role_acl = session.scalar(
            select(DocumentRoleACL).where(
                DocumentRoleACL.document_id == child_id,
                DocumentRoleACL.role_id == role_id,
            )
        )

    assert inherited_user_title == "Inherited current version title"
    assert inherited_role_acl is not None


def test_audit_failure_rolls_back_replacement(
    ingestion_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_id = create_owner(ingestion_session_factory)
    service = make_persistence_service(ingestion_session_factory)
    request = make_request()
    document_id = service.persist(request, make_result(), owner_id=owner_id)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit failure")

    monkeypatch.setattr(
        "app.services.ingestion_persistence.record_audit_event",
        fail_audit,
    )
    with pytest.raises(RuntimeError, match="audit failure"):
        service.persist(
            request,
            make_result(text="Replacement content.", page_number=2),
            owner_id=owner_id,
        )

    document, pages, chunks = get_document_content(
        ingestion_session_factory,
        document_id,
    )
    assert document is not None
    assert [page.original_text for page in pages] == ["Original content."]
    assert [chunk.original_text for chunk in chunks] == ["Original content."]
