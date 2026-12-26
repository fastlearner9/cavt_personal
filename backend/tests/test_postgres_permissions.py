import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
import app.api.routes.ask as ask_route
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from packaging.version import Version
from pydantic import SecretStr
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.api import api_router
from app.auth import create_access_token, document_access_condition
from app.config import BACKEND_DIR, settings
from app.database import get_db, get_engine, get_session_factory
from app.models import (
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    Role,
    User,
)
from app.postgres_seed import seed
from app.services.document_search import DocumentSearchService
from app.services.ask_rate_limit import UserRateLimiter


pytestmark = [pytest.mark.t3, pytest.mark.security]

USERNAMES = (
    "cavt-staff",
    "cavt-staff-two",
    "cavt-reviewer",
    "acl-matrix-reviewer",
)
RESTRICTED_IDS = (
    *(f"SYN-{number:03d}" for number in range(104, 118)),
    "SYN-119",
    "SYN-105-PREV",
)
SURFACES = (
    "vector",
    "full_text",
    "hybrid",
    "answer",
    "document_id",
    "chunk_id",
    "version_history",
    "followups",
    "filing",
)


@dataclass(frozen=True)
class PermissionContext:
    client: TestClient
    session_factory: sessionmaker[Session]
    user_ids: dict[str, int]
    document_chunks: dict[str, tuple[int, int]]
    document_details: dict[str, tuple[str, ...]]


def _get_allowed_usernames(record_id: str) -> set[str]:
    if record_id == "SYN-105-PREV":
        return {"cavt-reviewer", "acl-matrix-reviewer"}
    if record_id == "SYN-105":
        return {
            "cavt-staff",
            "cavt-reviewer",
            "acl-matrix-reviewer",
        }
    number = int(record_id.removeprefix("SYN-"))
    if 104 <= number <= 108:
        return {"cavt-reviewer", "acl-matrix-reviewer"}
    if 109 <= number <= 113:
        return {
            "cavt-staff",
            "cavt-staff-two",
            "acl-matrix-reviewer",
        }
    return {"cavt-staff-two", "acl-matrix-reviewer"}


def _create_postgres_database(database_url: str, database_name: str) -> None:
    base_url = make_url(database_url)
    if base_url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("PostgreSQL permission tests require a loopback database.")
    if not base_url.database or not base_url.database.endswith("_test"):
        raise RuntimeError("PostgreSQL permission tests require a *_test database.")

    admin_engine = create_engine(
        base_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_engine.connect() as connection:
            server_version = connection.execute(
                text("select current_setting('server_version_num')::integer")
            ).scalar_one()
            if server_version < 180000:
                raise RuntimeError("PostgreSQL permission tests require PostgreSQL 18.")
            connection.execute(text(f"CREATE DATABASE {database_name}"))
    finally:
        admin_engine.dispose()


def _drop_postgres_database(database_url: str, database_name: str) -> None:
    admin_engine = create_engine(
        make_url(database_url).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {database_name}"))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="module")
def permission_context() -> Iterator[PermissionContext]:
    original_rate_limiter = ask_route.ask_rate_limiter
    ask_route.ask_rate_limiter = UserRateLimiter(limit=10_000)
    original_settings = {
        name: getattr(settings, name)
        for name in (
            "database_url",
            "jwt_secret_key",
            "demo_mode",
            "embedding_mode",
            "answer_mode",
            "gemini_enabled",
        )
    }
    if settings.database_url is None:
        raise RuntimeError("PostgreSQL permission tests require DATABASE_URL.")
    database_url = settings.database_url.get_secret_value()
    database_name = f"cavt_acl_{uuid.uuid4().hex[:12]}_test"
    _create_postgres_database(database_url, database_name)
    target_url = make_url(database_url).set(database=database_name)
    settings.database_url = SecretStr(target_url.render_as_string(hide_password=False))
    settings.jwt_secret_key = SecretStr(secrets.token_urlsafe(32))
    settings.demo_mode = False
    settings.embedding_mode = "e5"
    settings.answer_mode = "extractive"
    settings.gemini_enabled = False
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    engine = get_engine()
    client_context = None
    try:
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
        with engine.connect() as connection:
            vector_version = connection.execute(
                text("select extversion from pg_extension where extname = 'vector'")
            ).scalar_one_or_none()
        if vector_version is None or Version(vector_version) < Version("0.8.7"):
            raise RuntimeError(
                "PostgreSQL permission tests require pgvector 0.8.7 or newer."
            )

        seed()
        factory = get_session_factory()
        adapter = MultilingualE5QueryEmbeddingAdapter()
        with factory.begin() as session:
            users = {
                user.username: user
                for user in session.scalars(
                    select(User).where(User.username.in_(USERNAMES[:3]))
                )
            }
            support_reviewer = User(
                username=USERNAMES[3],
                password_hash="unused-test-hash",
            )
            reviewer_role = session.scalar(
                select(Role).where(Role.name == "reviewer")
            )
            if reviewer_role is None:
                raise RuntimeError("The synthetic reviewer role was not seeded.")
            support_reviewer.roles.append(reviewer_role)
            session.add(support_reviewer)
            session.flush()
            users[support_reviewer.username] = support_reviewer

            restricted_documents = list(
                session.scalars(
                    select(Document).where(
                        Document.source_record_id.in_(RESTRICTED_IDS[:-1])
                    )
                )
            )
            if len(restricted_documents) != len(RESTRICTED_IDS) - 1:
                raise RuntimeError("The synthetic restricted-record seed is incomplete.")
            guide = session.scalar(
                select(Document).where(Document.source_record_id == "SYN-118")
            )
            if guide is None:
                raise RuntimeError("The shared synthetic filing guide is missing.")
            for document in (*restricted_documents, guide):
                session.add(
                    DocumentACL(
                        document_id=document.id,
                        user_id=support_reviewer.id,
                        permission="read",
                    )
                )

            base_document = session.scalar(
                select(Document).where(Document.source_record_id == "SYN-105")
            )
            if base_document is None:
                raise RuntimeError("The version-history fixture is missing.")
            session.add(
                DocumentACL(
                    document_id=base_document.id,
                    user_id=users["cavt-staff"].id,
                    permission="read",
                )
            )
            old_text = "Synthetic previous version marker SYN-105-PREV."
            old_document = Document(
                source=base_document.source,
                source_record_id="SYN-105-PREV",
                reference="SYN-105-PREV",
                family=base_document.family,
                language="en",
                status="superseded",
                date=date(2026, 1, 4),
                kind=base_document.kind,
                title="Synthetic prior restricted version",
                document_type=base_document.document_type,
                owner_id=base_document.owner_id,
                original_filename="SYN-105-PREV.pdf",
                version="0",
                logical_document_id=base_document.logical_document_id,
                reply_required=True,
                due_date=date(2026, 12, 31),
                content_hash="synthetic-prior-version",
                ingestion_status="success",
            )
            session.add(old_document)
            session.flush()
            base_document.supersedes_document_id = old_document.id
            old_embedding = adapter.embed_passages([old_text])[0]
            session.add_all(
                [
                    DocumentPage(
                        document_id=old_document.id,
                        page_number=1,
                        original_text=old_text,
                        weak_ocr=False,
                        ocr_confidence=1.0,
                    ),
                    Chunk(
                        document_id=old_document.id,
                        page_number=1,
                        chunk_index=0,
                        original_text=old_text,
                        normalized_text=old_text.casefold(),
                        normalized_search_text=old_text.casefold(),
                        embedding_384=old_embedding,
                        embedding_model=adapter.model_name,
                        weak_ocr=False,
                    ),
                    DocumentRoleACL(
                        document_id=old_document.id,
                        role_id=reviewer_role.id,
                        permission="read",
                    ),
                    DocumentACL(
                        document_id=old_document.id,
                        user_id=support_reviewer.id,
                        permission="read",
                    ),
                ]
            )
            session.flush()
            restricted_documents = {
                row.source_record_id: row
                for row in session.scalars(
                    select(Document).where(
                        Document.source_record_id.in_(RESTRICTED_IDS)
                    )
                )
            }
            document_chunks = {
                source_record_id: (document.id, document.chunks[0].id)
                for source_record_id, document in restricted_documents.items()
            }
            document_details = {
                source_record_id: tuple(
                    value
                    for value in (
                        document.title,
                        document.reference,
                        document.original_filename,
                        document.chunks[0].original_text,
                    )
                    if value
                )
                for source_record_id, document in restricted_documents.items()
            }
            user_ids = {
                username: users[username].id
                for username in USERNAMES
            }

        app = FastAPI()
        app.include_router(api_router, prefix="/api")

        def override_get_db() -> Iterator[Session]:
            with factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        client_context = TestClient(app)
        with client_context as client:
            yield PermissionContext(
                client=client,
                session_factory=factory,
                user_ids=user_ids,
                document_chunks=document_chunks,
                document_details=document_details,
            )
    finally:
        ask_route.ask_rate_limiter = original_rate_limiter
        if client_context is not None:
            client_context.close()
        engine.dispose()
        get_session_factory.cache_clear()
        get_engine.cache_clear()
        _drop_postgres_database(database_url, database_name)
        for name, value in original_settings.items():
            setattr(settings, name, value)
        get_session_factory.cache_clear()
        get_engine.cache_clear()


def test_load_observer_seed_account_has_only_its_sample_document(
    permission_context: PermissionContext,
) -> None:
    with permission_context.session_factory() as session:
        observer = session.scalar(
            select(User).where(User.username == "cavt-load-observer")
        )
        assert observer is not None
        allowed_ids = set(
            session.scalars(
                select(Document.source_record_id).where(
                    document_access_condition(observer.id, "read")
                )
            )
        )

    assert allowed_ids == {"SYN-001"}


def test_seed_links_current_procurement_procedure_to_its_prior_version(
    permission_context: PermissionContext,
) -> None:
    with permission_context.session_factory() as session:
        current = session.scalar(
            select(Document).where(Document.source_record_id == "SYN-001")
        )
        previous = session.scalar(
            select(Document).where(Document.source_record_id == "SYN-125")
        )

    assert current is not None
    assert previous is not None
    assert current.supersedes_document_id == previous.id
    assert current.logical_document_id == previous.logical_document_id
    assert previous.status == "superseded"


def test_uploaded_docx_is_retrievable_by_paraphrase(
    permission_context: PermissionContext,
) -> None:
    context = permission_context
    staff_user_id = context.user_ids["cavt-staff"]
    buffer = BytesIO()
    from docx import Document as DocxDocument

    upload_doc = DocxDocument()
    upload_doc.add_paragraph(
        "SYNTHETIC upload test. Maintenance reports are archived in "
        "/Demo/Facilities/Vehicle-Logs. The Facilities team owns the register."
    )
    upload_doc.save(buffer)
    source_bytes = buffer.getvalue()

    response = context.client.post(
        "/api/documents/upload",
        headers=_headers(staff_user_id),
        data={
            "title": "Synthetic maintenance archive instructions",
            "document_type": "guide",
            "language": "en",
            "source": "shared",
            "status": "approved",
            "version": "1",
        },
        files={
            "file": (
                "maintenance-guide.docx",
                source_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )

    assert response.status_code == 200, response.text
    upload_result = response.json()
    assert upload_result["status"] == "success"
    assert upload_result["chunk_count"] > 0
    assert buffer.getvalue() == source_bytes

    search_response = context.client.post(
        "/api/search",
        headers=_headers(staff_user_id),
        json={
            "query": "Where should the vehicle maintenance logs be stored?",
            "page_number": 1,
            "page_size": 20,
        },
    )

    assert search_response.status_code == 200
    results = search_response.json()["results"]
    uploaded_document = next(
        result
        for result in results
        if result["document_id"] == upload_result["document_id"]
    )
    assert "Vehicle-Logs" in uploaded_document["citation_text"]


def test_followup_list_includes_authorized_evidence_and_uncertain_status(
    permission_context: PermissionContext,
) -> None:
    context = permission_context
    response = context.client.get(
        "/api/followups",
        headers=_headers(context.user_ids["cavt-staff"]),
    )

    assert response.status_code == 200
    followup = next(
        item
        for item in response.json()
        if item["reference"] == "SYN-124"
    )
    assert followup["status"] == "unknown"
    assert followup["uncertain"] is True
    assert followup["due_date"] == "2026-07-15"
    assert followup["evidence"]["document_id"] == "SYN-124"
    assert "رد مرتبط أو تأكيد للإغلاق" in followup["evidence"]["quote"]


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_ask_followups_matches_database_followup_list_in_both_locales(
    permission_context: PermissionContext,
    locale: str,
) -> None:
    context = permission_context
    headers = _headers(context.user_ids["cavt-staff"])
    direct = context.client.get("/api/followups", headers=headers)
    response = context.client.post(
        "/api/ask",
        headers=headers,
        json={
            "task": "followups",
            "question": (
                "Which correspondence items need follow-up?"
                if locale == "en"
                else "ما المراسلات التي تحتاج إلى متابعة؟"
            ),
            "locale": locale,
        },
    )

    assert direct.status_code == 200
    assert response.status_code == 200

    def expected_title(title: str) -> str:
        has_arabic = any("\u0600" <= character <= "\u06ff" for character in title)
        return f"العنوان الأصلي: {title}" if locale == "ar" and not has_arabic else title

    expected = {
        item["reference"]: (
            expected_title(item["title"]),
            item["due_date"],
            item["status"],
        )
        for item in direct.json()
    }
    actual = {
        item["record_id"]: (item["text"], item["due_date"], item["status"])
        for item in response.json()["items"]
    }
    assert actual == expected
    assert response.json()["answer_adapter"] == "database"
    assert all(item["citation_ids"] for item in response.json()["items"])


def _headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _query(record_id: str) -> str:
    return record_id


def _assert_no_restricted_details(
    response_text: str,
    context: PermissionContext,
    record_id: str,
) -> None:
    lowered_response = response_text.casefold()
    assert all(
        detail.casefold() not in lowered_response
        for detail in context.document_details[record_id]
    )


@pytest.mark.parametrize(
    "query",
    (
        "Compare the record stating approval is still pending with the archived "
        "decision that says it was replaced.",
        "قارن بين السجل الذي يصف الموافقة بأنها مسودة والقرار المؤرشف "
        "الذي يذكر استبدالها.",
    ),
)
def test_postgres_bilingual_conflict_answer_cites_both_sources(
    permission_context: PermissionContext,
    query: str,
) -> None:
    context = permission_context
    response = context.client.post(
        "/api/ask",
        headers=_headers(context.user_ids["cavt-staff-two"]),
        json={"task": "search", "question": query, "locale": "en"},
    )

    assert response.status_code == 200
    citations = {
        citation["document_id"]: citation["quote"]
        for citation in response.json()["citations"]
    }
    assert {"SYN-117", "SYN-119"} <= citations.keys()
    assert "still draft" in citations["SYN-117"]
    assert "was superseded" in citations["SYN-119"]


@pytest.mark.parametrize("username", USERNAMES)
@pytest.mark.parametrize("record_id", RESTRICTED_IDS)
@pytest.mark.parametrize("surface", SURFACES)
def test_postgres_acl_matrix_has_no_restricted_record_leaks(
    permission_context: PermissionContext,
    username: str,
    record_id: str,
    surface: str,
) -> None:
    context = permission_context
    user_id = context.user_ids[username]
    document_id, chunk_id = context.document_chunks[record_id]
    allowed = username in _get_allowed_usernames(record_id)
    query = _query(record_id)
    absent_id = 2_147_483_647

    if surface in {"vector", "full_text", "hybrid"}:
        with context.session_factory() as session:
            service = DocumentSearchService(
                session,
                MultilingualE5QueryEmbeddingAdapter(),
            )
            if surface == "vector":
                rows = service._vector_search(
                    user_id=user_id,
                    query_embedding=service._embedding_adapter.embed_query(query),
                    retrieval_limit=1000,
                )
            elif surface == "full_text":
                rows = service._keyword_search(
                    user_id=user_id,
                    query=query,
                    retrieval_limit=1000,
                )
            else:
                rows = service.search(query, user_id=user_id, limit=100)
        returned_document_ids = {row.document_id for row in rows}
        assert (document_id in returned_document_ids) is allowed, (
            username,
            record_id,
            surface,
        )
        if not allowed:
            _assert_no_restricted_details(
                "\n".join(row.text for row in rows),
                context,
                record_id,
            )
        return

    headers = _headers(user_id)
    if surface == "answer":
        response = context.client.post(
            "/api/ask",
            headers=headers,
            json={"task": "search", "question": query, "locale": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        cited_ids = {citation["document_id"] for citation in body["citations"]}
        assert (record_id in cited_ids) is allowed, (username, record_id, surface)
        if not allowed:
            assert body["state"] == "insufficient"
            _assert_no_restricted_details(response.text, context, record_id)
        return

    if surface == "document_id":
        response = context.client.get(
            f"/api/documents/{document_id}",
            headers=headers,
        )
        absent = context.client.get(f"/api/documents/{absent_id}", headers=headers)
        if not allowed:
            assert response.status_code == absent.status_code == 404
            assert response.json() == absent.json() == {"detail": "Not Found"}
            _assert_no_restricted_details(response.text, context, record_id)
        else:
            assert response.status_code == 200
        return

    if surface == "chunk_id":
        response = context.client.get(f"/api/chunks/{chunk_id}", headers=headers)
        absent = context.client.get(f"/api/chunks/{absent_id}", headers=headers)
        if not allowed:
            assert response.status_code == absent.status_code == 404
            assert response.json() == absent.json() == {"detail": "Not Found"}
            _assert_no_restricted_details(response.text, context, record_id)
        else:
            assert response.status_code == 200
            assert response.json()["chunk_id"] == chunk_id
        return

    if surface == "version_history":
        response = context.client.get(
            f"/api/documents/{document_id}/versions",
            headers=headers,
        )
        absent = context.client.get(
            f"/api/documents/{absent_id}/versions",
            headers=headers,
        )
        if not allowed:
            assert response.status_code == absent.status_code == 404
            assert response.json() == absent.json() == {"detail": "Not Found"}
            _assert_no_restricted_details(response.text, context, record_id)
        else:
            assert response.status_code == 200
            assert document_id in {
                item["document_id"] for item in response.json()
            }
        return

    if surface == "followups":
        response = context.client.get("/api/followups", headers=headers)
        assert response.status_code == 200
        listed_ids = {item["document_id"] for item in response.json()}
        with context.session_factory() as session:
            document = session.get(Document, document_id)
            assert document is not None
            eligible = (
                document.reply_required is True
                and document.replied_by_id is None
                and document.kind == "correspondence"
                and document.ingestion_status in {None, "success"}
            )
        should_be_listed = allowed and eligible
        assert (document_id in listed_ids) is should_be_listed, (
            username,
            record_id,
            surface,
            allowed,
            eligible,
        )
        if not should_be_listed:
            _assert_no_restricted_details(response.text, context, record_id)
        return

    response = context.client.post(
        "/api/ask",
        headers=headers,
        json={
            "task": "filing",
            "question": "Suggest a filing destination",
            "locale": "en",
            "document_id": document_id,
        },
    )
    absent = context.client.post(
        "/api/ask",
        headers=headers,
        json={
            "task": "filing",
            "question": "Suggest a filing destination",
            "locale": "en",
            "document_id": absent_id,
        },
    )
    if username not in {"cavt-staff", "cavt-staff-two"}:
        assert response.status_code == absent.status_code == 403
        assert response.json() == absent.json() == {
            "detail": "Insufficient permissions"
        }
        _assert_no_restricted_details(response.text, context, record_id)
    elif not allowed:
        assert response.status_code == absent.status_code == 404
        assert response.json() == absent.json() == {"detail": "Not Found"}
        _assert_no_restricted_details(response.text, context, record_id)
    else:
        assert response.status_code == 200
        assert response.json()["state"] == "review"


def test_postgres_version_history_hides_inaccessible_prior_version(
    permission_context: PermissionContext,
) -> None:
    context = permission_context
    staff_id = context.user_ids["cavt-staff"]
    reviewer_id = context.user_ids["cavt-reviewer"]
    document_id, _chunk_id = context.document_chunks["SYN-105"]
    prior_id, _prior_chunk_id = context.document_chunks["SYN-105-PREV"]

    staff_history = context.client.get(
        f"/api/documents/{document_id}/versions",
        headers=_headers(staff_id),
    )
    reviewer_history = context.client.get(
        f"/api/documents/{document_id}/versions",
        headers=_headers(reviewer_id),
    )

    assert staff_history.status_code == 200
    assert [item["document_id"] for item in staff_history.json()] == [document_id]
    assert reviewer_history.status_code == 200
    assert [item["document_id"] for item in reviewer_history.json()] == [
        document_id,
        prior_id,
    ]


def test_postgres_permission_revocation_between_preview_and_confirmation(
    permission_context: PermissionContext,
) -> None:
    context = permission_context
    staff_id = context.user_ids["cavt-staff"]
    reviewer_id = context.user_ids["acl-matrix-reviewer"]
    document_id, _chunk_id = context.document_chunks["SYN-110"]

    preview_response = context.client.post(
        "/api/ask",
        headers=_headers(staff_id),
        json={
            "task": "filing",
            "question": "Suggest a filing destination",
            "locale": "en",
            "document_id": document_id,
        },
    )
    assert preview_response.status_code == 200
    preview = preview_response.json()["preview"]
    assert preview is not None

    with context.session_factory.begin() as session:
        session.execute(
            delete(DocumentACL).where(
                DocumentACL.document_id == document_id,
                DocumentACL.user_id == reviewer_id,
            )
        )
        session.execute(
            delete(DocumentRoleACL).where(
                DocumentRoleACL.document_id == document_id,
                DocumentRoleACL.role_id
                == select(Role.id)
                .where(Role.name == "staff")
                .scalar_subquery(),
            )
        )

    confirmation = context.client.post(
        f"/api/previews/{preview['id']}/confirm",
        headers=_headers(reviewer_id),
        json={"revision": preview["revision"], "confirmed": True},
    )

    assert confirmation.status_code == 404
    assert confirmation.json() == {"detail": "Not Found"}


def test_postgres_search_keeps_valid_keyword_only_result(
    permission_context: PermissionContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = permission_context
    monkeypatch.setattr(settings, "abstention_min_rrf_score", 0.016)
    query = "rarephrase keyword-only proof"
    with context.session_factory.begin() as session:
        user = User(
            username="rrf-keyword-only-reader",
            password_hash="synthetic-test-hash",
        )
        session.add(user)
        session.flush()
        document = Document(
            source="shared",
            source_record_id="RRF-KEYWORD-ONLY",
            title="Synthetic keyword-only evidence",
            document_type="memo",
            owner_id=user.id,
            version="1",
            ingestion_status="success",
        )
        session.add(document)
        session.flush()
        session.add_all(
            [
                DocumentACL(
                    document_id=document.id,
                    user_id=user.id,
                    permission="read",
                ),
                Chunk(
                    document_id=document.id,
                    page_number=1,
                    chunk_index=0,
                    original_text=(
                        "Rarephrase keyword-only proof is a synthetic "
                        "validated fact."
                    ),
                    normalized_text=(
                        "rarephrase keyword-only proof is a synthetic "
                        "validated fact."
                    ),
                    normalized_search_text=(
                        "rarephrase keyword-only proof is a synthetic "
                        "validated fact."
                    ),
                    embedding=[0.01] * 1024,
                    embedding_384=None,
                    weak_ocr=False,
                ),
            ]
        )
        user_id = user.id
        expected_document_id = document.id

    with context.session_factory() as session:
        rows = DocumentSearchService(
            session,
            MultilingualE5QueryEmbeddingAdapter(),
        ).search(query, user_id=user_id, limit=10)

    assert len(rows) == 1
    assert rows[0].document_id == expected_document_id
    assert rows[0].text.startswith("Rarephrase keyword-only proof")
    assert rows[0].relevance_score == pytest.approx(2 / 61)
