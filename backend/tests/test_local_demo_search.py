from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentACL, DocumentRoleACL, Role, User, user_roles
from app.services.local_demo_search import LocalDemoSearchService


def _database() -> tuple[Session, int, int]:
    engine = create_engine("sqlite://")
    for table in (
        Role.__table__,
        User.__table__,
        user_roles,
        Document.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
        Chunk.__table__,
    ):
        table.create(engine)
    session = Session(engine)
    staff = User(username="demo-staff", password_hash="unused")
    reviewer = User(username="demo-reviewer", password_hash="unused")
    session.add_all((staff, reviewer))
    session.flush()
    return session, staff.id, reviewer.id


def _add_document(
    session: Session,
    *,
    owner_id: int,
    reader_id: int,
    record_id: str,
    title: str,
    text: str,
    status: str = "success",
) -> None:
    document = Document(
        source="shared",
        source_record_id=record_id,
        family="synthetic-demo",
        status="approved",
        date=date(2026, 1, 1),
        kind="procedure",
        title=title,
        document_type="procedure",
        owner_id=owner_id,
        version="1",
        ingestion_status=status,
    )
    session.add(document)
    session.flush()
    session.add(
        Chunk(
            document_id=document.id,
            page_number=1,
            chunk_index=0,
            original_text=text,
            normalized_text=text.casefold(),
            embedding_384=[1.0] + [0.0] * 383,
            weak_ocr=False,
        )
    )
    session.add(
        DocumentACL(
            document_id=document.id,
            user_id=reader_id,
            permission="read",
        )
    )


def test_local_demo_search_is_acl_scoped_and_excludes_partial_documents() -> None:
    session, staff_id, reviewer_id = _database()
    try:
        _add_document(
            session,
            owner_id=staff_id,
            reader_id=staff_id,
            record_id="allowed",
            title="Approved access procedure",
            text="The approved procedure verifies access before retrieval.",
        )
        _add_document(
            session,
            owner_id=reviewer_id,
            reader_id=reviewer_id,
            record_id="restricted",
            title="Restricted access procedure",
            text="RESTRICTED-DEMO-CANARY secret access procedure.",
        )
        _add_document(
            session,
            owner_id=staff_id,
            reader_id=staff_id,
            record_id="partial",
            title="Partial procedure",
            text="A partial ingestion should not be authoritative.",
            status="partial",
        )
        session.commit()

        results = LocalDemoSearchService(session).search(
            "access procedure",
            user_id=staff_id,
        )
        canary_results = LocalDemoSearchService(session).search(
            "RESTRICTED-DEMO-CANARY",
            user_id=staff_id,
        )

        assert len(results) == 1
        assert results[0].text == "The approved procedure verifies access before retrieval."
        assert canary_results == []
        assert "RESTRICTED-DEMO-CANARY" not in results[0].text
    finally:
        session.close()


def test_local_demo_search_matches_arabic_text() -> None:
    session, staff_id, _reviewer_id = _database()
    try:
        _add_document(
            session,
            owner_id=staff_id,
            reader_id=staff_id,
            record_id="arabic",
            title="إجراء الوصول للسجلات",
            text="يجب التحقق من صلاحية الوصول قبل البحث في السجلات.",
        )
        session.commit()

        results = LocalDemoSearchService(session).search(
            "صلاحية الوصول السجلات",
            user_id=staff_id,
        )

        assert len(results) == 1
        assert "صلاحية الوصول" in results[0].text
    finally:
        session.close()
