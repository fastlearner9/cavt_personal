import json
import re
from collections.abc import Iterator, Sequence
from math import sqrt
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from sqlalchemy import create_engine, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import BinaryExpression

from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentRoleACL,
    DocumentPage,
    Role,
    User,
    user_roles,
)
from app.schemas import DocumentIngestionRequest
from app.services.ingestion import DocumentIngestionService
from app.services.ingestion_persistence import DocumentIngestionPersistenceService
from app.services.document_search import (
    DocumentSearchService,
    InvalidQueryEmbeddingError,
)


@compiles(BinaryExpression, "sqlite")
def compile_vector_cosine_for_sqlite(element, compiler, **kwargs):
    opstring = getattr(element.operator, "opstring", None)
    if opstring == "<=>":
        left = compiler.process(element.left, **kwargs)
        right = compiler.process(element.right, **kwargs)
        return f"cosine_distance({left}, {right})"
    if opstring == "@@":
        left = compiler.process(element.left, **kwargs)
        right = compiler.process(element.right, **kwargs)
        return f"simple_match({left}, {right})"
    return compiler.visit_binary(element, **kwargs)


def _decode_vector(value: str | bytes) -> list[float]:
    if isinstance(value, bytes):
        value = value.decode()
    return [float(component) for component in json.loads(value)]


def _sqlite_cosine_distance(left: str | bytes, right: str | bytes) -> float:
    left_vector = _decode_vector(left)
    right_vector = _decode_vector(right)
    dot_product = sum(a * b for a, b in zip(left_vector, right_vector, strict=True))
    left_norm = sqrt(sum(value * value for value in left_vector))
    right_norm = sqrt(sum(value * value for value in right_vector))
    return 1 - dot_product / (left_norm * right_norm)


def _tokens(text: str | None) -> list[str]:
    return re.findall(r"\w+", (text or "").casefold(), flags=re.UNICODE)


def _sqlite_to_tsvector(_config: str, text: str | None) -> str:
    return " ".join(_tokens(text))


def _sqlite_plainto_tsquery(_config: str, query: str) -> str:
    return " ".join(_tokens(query))


def _sqlite_simple_match(document_tokens: str, query_tokens: str) -> int:
    document_words = document_tokens.split()
    terms = query_tokens.split()
    return int(bool(terms) and all(term in document_words for term in terms))


def _sqlite_ts_rank_cd(document_tokens: str, query_tokens: str) -> float:
    document_words = document_tokens.split()
    terms = query_tokens.split()
    if not terms or not all(term in document_words for term in terms):
        return 0.0
    return float(sum(document_words.count(term) for term in terms))


@pytest.fixture
def search_session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def register_sqlite_cosine_distance(connection, _record) -> None:
        connection.create_function(
            "cosine_distance",
            2,
            _sqlite_cosine_distance,
        )
        connection.create_function("to_tsvector", 2, _sqlite_to_tsvector)
        connection.create_function("plainto_tsquery", 2, _sqlite_plainto_tsquery)
        connection.create_function("simple_match", 2, _sqlite_simple_match)
        connection.create_function("ts_rank_cd", 2, _sqlite_ts_rank_cd)

    for table in (
        Role.__table__,
        User.__table__,
        user_roles,
        Document.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
        Chunk.__table__,
        DocumentPage.__table__,
        AuditEvent.__table__,
    ):
        table.create(engine)

    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


class FixedQueryEmbeddingAdapter:
    def __init__(self, embedding: Sequence[float]) -> None:
        self.embedding = embedding
        self.queries: list[str] = []

    def embed_query(self, query: str) -> Sequence[float]:
        self.queries.append(query)
        return self.embedding


def _vector(first: float, second: float = 0.0) -> list[float]:
    return [first, second] + [0.0] * 382


def _create_user(
    session_factory: sessionmaker[Session],
    username: str,
    *,
    role_name: str | None = None,
) -> tuple[int, int | None]:
    with session_factory.begin() as session:
        user = User(username=username, password_hash="unused-test-hash")
        role = None
        if role_name is not None:
            role = Role(name=role_name)
            user.roles.append(role)
        session.add(user)
        session.flush()
        return user.id, role.id if role is not None else None


def _create_document(
    session_factory: sessionmaker[Session],
    *,
    owner_id: int,
    record_id: str,
    status: str | None = "success",
) -> int:
    with session_factory.begin() as session:
        document = Document(
            title=f"Restricted title for {record_id}",
            document_type="test",
            owner_id=owner_id,
            version="1",
            source="shared" if status is not None else None,
            source_record_id=record_id if status is not None else None,
            ingestion_status=status,
        )
        session.add(document)
        session.flush()
        return document.id


def _create_chunk(
    session_factory: sessionmaker[Session],
    document_id: int,
    *,
    text: str,
    embedding: list[float] | None = None,
    legacy_embedding: list[float] | None = None,
    page_number: int = 1,
) -> int:
    with session_factory.begin() as session:
        chunk = Chunk(
            document_id=document_id,
            page_number=page_number,
            chunk_index=0,
            original_text=text,
            normalized_text=text.casefold(),
            embedding_384=embedding,
            embedding=legacy_embedding,
        )
        session.add(chunk)
        session.flush()
        return chunk.id


def _grant_direct_read(
    session_factory: sessionmaker[Session],
    user_id: int,
    document_id: int,
) -> None:
    with session_factory.begin() as session:
        session.add(
            DocumentACL(
                user_id=user_id,
                document_id=document_id,
                permission="read",
            )
        )


def _grant_role_read(
    session_factory: sessionmaker[Session],
    role_id: int,
    document_id: int,
) -> None:
    with session_factory.begin() as session:
        session.add(
            DocumentRoleACL(
                role_id=role_id,
                document_id=document_id,
                permission="read",
            )
        )


def _service(
    session_factory: sessionmaker[Session],
    embedding: Sequence[float] | None = None,
) -> tuple[Session, DocumentSearchService]:
    adapter = FixedQueryEmbeddingAdapter(
        _vector(1.0) if embedding is None else embedding
    )
    session = session_factory()
    return session, DocumentSearchService(session, adapter)


def test_search_uses_direct_and_role_read_acls_before_ranking(
    search_session_factory: sessionmaker[Session],
) -> None:
    user_id, role_id = _create_user(
        search_session_factory,
        "search-reader",
        role_name="reviewer",
    )
    direct_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="direct",
    )
    role_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="role",
    )
    inaccessible_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="inaccessible",
    )
    direct_chunk = _create_chunk(
        search_session_factory,
        direct_document,
        text="Directly granted text",
        embedding=_vector(0.8, 0.6),
    )
    role_chunk = _create_chunk(
        search_session_factory,
        role_document,
        text="Role granted text",
        embedding=_vector(0.0, 1.0),
    )
    _create_chunk(
        search_session_factory,
        inaccessible_document,
        text="Must not be returned query text",
        embedding=_vector(1.0),
    )
    _grant_direct_read(search_session_factory, user_id, direct_document)
    assert role_id is not None
    _grant_role_read(search_session_factory, role_id, role_document)

    session, service = _service(search_session_factory)
    try:
        results = service.search("  query text  ", user_id=user_id)
    finally:
        session.close()

    assert [(result.chunk_id, result.document_id) for result in results] == [
        (direct_chunk, direct_document),
        (role_chunk, role_document),
    ]
    assert results[0].text == "Directly granted text"
    assert "Restricted title" not in repr(results)
    assert all(not hasattr(result, "title") for result in results)


def test_search_includes_safe_legacy_status_and_excludes_failed_partial_and_1024_only(
    search_session_factory: sessionmaker[Session],
) -> None:
    user_id, _ = _create_user(search_session_factory, "legacy-reader")
    success_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="success",
    )
    legacy_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="legacy",
        status=None,
    )
    failed_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="failed",
        status="failed",
    )
    partial_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="partial",
        status="partial",
    )
    legacy_1024_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="legacy-1024",
        status=None,
    )
    success_chunk = _create_chunk(
        search_session_factory,
        success_document,
        text="Successful ingestion",
        embedding=_vector(1.0),
    )
    legacy_chunk = _create_chunk(
        search_session_factory,
        legacy_document,
        text="Legacy status with canonical vector",
        embedding=_vector(0.8, 0.6),
    )
    for document_id, text in (
        (failed_document, "Failed content"),
        (partial_document, "Partial content"),
    ):
        _create_chunk(
            search_session_factory,
            document_id,
            text=f"{text} indexedneedle",
            embedding=_vector(1.0),
        )
    _create_chunk(
        search_session_factory,
        legacy_1024_document,
        text="Legacy 1024-only content",
        legacy_embedding=[1.0] * 1024,
    )
    for document_id in (
        success_document,
        legacy_document,
        failed_document,
        partial_document,
        legacy_1024_document,
    ):
        _grant_direct_read(search_session_factory, user_id, document_id)

    session, service = _service(search_session_factory)
    try:
        results = service.search("indexedneedle", user_id=user_id)
    finally:
        session.close()

    assert [result.chunk_id for result in results] == [success_chunk, legacy_chunk]
    assert {result.text for result in results} == {
        "Successful ingestion",
        "Legacy status with canonical vector",
    }


def test_search_ranks_by_cosine_distance_and_applies_pagination(
    search_session_factory: sessionmaker[Session],
) -> None:
    user_id, _ = _create_user(search_session_factory, "ranking-reader")
    first_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="nearest",
    )
    second_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="middle",
    )
    third_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="furthest",
    )
    nearest = _create_chunk(
        search_session_factory,
        first_document,
        text="Nearest",
        embedding=_vector(1.0),
        page_number=2,
    )
    middle = _create_chunk(
        search_session_factory,
        second_document,
        text="Middle",
        embedding=_vector(0.8, 0.6),
    )
    furthest = _create_chunk(
        search_session_factory,
        third_document,
        text="Furthest",
        embedding=_vector(0.0, 1.0),
    )
    for document_id in (first_document, second_document, third_document):
        _grant_direct_read(search_session_factory, user_id, document_id)

    session, service = _service(search_session_factory)
    try:
        first_page = service.search("query", user_id=user_id, limit=2, offset=0)
        second_page = service.search("query", user_id=user_id, limit=2, offset=2)
    finally:
        session.close()

    assert [result.chunk_id for result in first_page] == [nearest, middle]
    assert [result.chunk_id for result in second_page] == [furthest]
    assert first_page[0].page_number == 2


def test_hybrid_search_fuses_vector_and_arabic_english_keyword_matches(
    search_session_factory: sessionmaker[Session],
) -> None:
    user_id, _ = _create_user(search_session_factory, "hybrid-reader")
    vector_only_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="vector-only",
    )
    both_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="both",
    )
    keyword_only_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="keyword-only",
    )
    vector_only_chunk = _create_chunk(
        search_session_factory,
        vector_only_document,
        text="Semantic match without the phrase",
        embedding=_vector(1.0),
    )
    both_chunk = _create_chunk(
        search_session_factory,
        both_document,
        text="إدارة files إدارة",
        embedding=_vector(0.8, 0.6),
    )
    keyword_only_chunk = _create_chunk(
        search_session_factory,
        keyword_only_document,
        text="إدارة files",
        legacy_embedding=[0.5] * 1024,
    )
    for document_id in (
        vector_only_document,
        both_document,
        keyword_only_document,
    ):
        _grant_direct_read(search_session_factory, user_id, document_id)

    session, service = _service(search_session_factory)
    try:
        results = service.search("إدارة files", user_id=user_id)
        limited_results = service.search(
            "إدارة files",
            user_id=user_id,
            vector_retrieval_limit=1,
            keyword_retrieval_limit=1,
        )
    finally:
        session.close()

    assert [result.chunk_id for result in results] == [
        both_chunk,
        keyword_only_chunk,
        vector_only_chunk,
    ]
    assert [result.chunk_id for result in results].count(both_chunk) == 1
    assert {result.chunk_id for result in limited_results} == {
        vector_only_chunk,
        both_chunk,
    }


def test_rrf_ties_are_broken_by_chunk_id(
    monkeypatch,
    search_session_factory: sessionmaker[Session],
) -> None:
    monkeypatch.setattr(
        "app.services.document_search.KEYWORD_RRF_WEIGHT",
        1.25,
    )
    user_id, _ = _create_user(search_session_factory, "tie-reader")
    vector_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="tie-vector",
    )
    keyword_document = _create_document(
        search_session_factory,
        owner_id=user_id,
        record_id="tie-keyword",
    )
    vector_chunk = _create_chunk(
        search_session_factory,
        vector_document,
        text="Vector-only result",
        embedding=_vector(1.0),
    )
    keyword_chunk = _create_chunk(
        search_session_factory,
        keyword_document,
        text="tiephrase keyword-only result",
        legacy_embedding=[0.5] * 1024,
    )
    _grant_direct_read(search_session_factory, user_id, vector_document)
    _grant_direct_read(search_session_factory, user_id, keyword_document)

    session, service = _service(search_session_factory)
    try:
        results = service.search("tiephrase", user_id=user_id)
    finally:
        session.close()

    assert vector_chunk < keyword_chunk
    assert [result.chunk_id for result in results] == [vector_chunk, keyword_chunk]


def test_local_upload_is_retrievable_by_paraphrase(
    search_session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    user_id, _ = _create_user(search_session_factory, "upload-reader")
    documents = {
        "distractor.docx": (
            "The hospitality office submits monthly cafeteria menus to the "
            "service planning unit before the first business day."
        ),
        "inspection.docx": (
            "After each annual safety inspection, the facilities team stores "
            "building audit findings in the compliance records archive at "
            "/Facilities/Compliance/Inspections."
        ),
    }
    for filename, text in documents.items():
        path = tmp_path / filename
        document = DocxDocument()
        document.add_paragraph(text)
        document.save(path)

    ingestion_service = DocumentIngestionService(
        adapter=LocalFixtureIngestionAdapter(),
        persistence_service=DocumentIngestionPersistenceService(
            search_session_factory
        ),
        fixture_resolver=lambda _source, file_ref: tmp_path / f"{file_ref}.docx",
    )
    saved_documents = {}
    for document_id, filename, title in (
        ("UPLOAD-DISTRACTOR", "distractor.docx", "Synthetic hospitality memo"),
        ("UPLOAD-INSPECTION", "inspection.docx", "Synthetic inspection report"),
    ):
        response = ingestion_service.ingest(
            DocumentIngestionRequest(
                id=document_id,
                version="1",
                title=title,
                document_type="report",
                source="shared",
                file_ref=Path(filename).stem,
                language="en",
                status="approved",
            ),
            owner_id=user_id,
            actor_id=user_id,
        )
        assert response.status == "success"
        assert response.chunk_count == 1
        saved_documents[document_id] = response.document_id

    session = search_session_factory()
    try:
        results = DocumentSearchService(
            session,
            MultilingualE5QueryEmbeddingAdapter(),
        ).search(
            "Which folder receives the results of the yearly building condition review?",
            user_id=user_id,
            limit=2,
        )
    finally:
        session.close()

    assert results[0].document_id == saved_documents["UPLOAD-INSPECTION"]
    assert results[0].text.startswith("After each annual safety inspection")


def test_search_rejects_empty_queries_before_embedding(
    search_session_factory: sessionmaker[Session],
) -> None:
    session, service = _service(search_session_factory)
    try:
        with pytest.raises(ValueError, match="must not be empty"):
            service.search("   ", user_id=1)
    finally:
        session.close()


@pytest.mark.parametrize(
    "embedding",
    [
        [1.0] * 383,
        [float("nan")] + [0.0] * 383,
        [float("inf")] + [0.0] * 383,
        [0.0] * 384,
        [True] + [0.0] * 383,
    ],
)
def test_search_rejects_invalid_query_embeddings(
    search_session_factory: sessionmaker[Session],
    embedding: Sequence[float],
) -> None:
    session, service = _service(search_session_factory, embedding)
    try:
        with pytest.raises(InvalidQueryEmbeddingError):
            service.search("query", user_id=1)
    finally:
        session.close()


def test_cross_language_search_fuses_rankings_without_crossing_acl(
    search_session_factory: sessionmaker[Session],
) -> None:
    user_id, _ = _create_user(search_session_factory, "translation-search-user")
    other_user_id, _ = _create_user(
        search_session_factory,
        "translation-search-other",
    )
    original_document_id = _create_document(
        search_session_factory,
        owner_id=other_user_id,
        record_id="ORIGINAL-QUERY",
    )
    translated_document_id = _create_document(
        search_session_factory,
        owner_id=other_user_id,
        record_id="TRANSLATED-QUERY",
    )
    hidden_document_id = _create_document(
        search_session_factory,
        owner_id=other_user_id,
        record_id="HIDDEN-QUERY",
    )
    _create_chunk(
        search_session_factory,
        original_document_id,
        text="original question evidence",
        embedding=_vector(1),
    )
    _create_chunk(
        search_session_factory,
        translated_document_id,
        text="translated question evidence",
        embedding=_vector(1),
    )
    _create_chunk(
        search_session_factory,
        hidden_document_id,
        text="translated question restricted evidence",
        embedding=_vector(1),
    )
    _grant_direct_read(search_session_factory, user_id, original_document_id)
    _grant_direct_read(search_session_factory, user_id, translated_document_id)

    class FixedTranslator:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str, str]] = []

        def translate(
            self,
            query: str,
            *,
            source_language: str,
            target_language: str,
        ) -> str:
            self.calls.append((query, source_language, target_language))
            return "translated question"

    translator = FixedTranslator()
    embedding_adapter = FixedQueryEmbeddingAdapter(_vector(1))
    session = search_session_factory()
    try:
        results = DocumentSearchService(
            session,
            embedding_adapter,
            query_translator=translator,
        ).search(
            "original question",
            user_id=user_id,
            limit=5,
        )
    finally:
        session.close()

    assert {result.document_id for result in results} == {
        original_document_id,
        translated_document_id,
    }
    assert translator.calls == [("original question", "en", "ar")]
    assert embedding_adapter.queries == [
        "original question",
        "translated question",
    ]
