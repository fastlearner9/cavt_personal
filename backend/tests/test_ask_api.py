from collections.abc import Iterator
from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.answer import AnswerClaim, AnswerEvidence, AnswerGenerationResult
from app.ai.answer_fallback import FallbackAnswerGenerationAdapter
from app.api.dependencies import (
    get_answer_generation_adapter,
    get_document_search_service_factory,
)
from app.api.routes.ask import router as ask_router
from app.auth import create_access_token
from app.config import settings
from app.database import get_db
from app.models import (
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    Role,
    User,
    user_roles,
)
from app.schemas import AskRequest
from app.services.document_search import DocumentSearchResult
from app.services.answer_orchestration import AnswerOrchestrationService
from app.services.answer_orchestration import FOLLOW_UP_PATTERN
from app.services.answer_context import clear_all_answer_contexts
from app.services.ask_rate_limit import ask_rate_limiter


class StubDocumentSearchService:
    def __init__(self) -> None:
        self.results: list[DocumentSearchResult] = []
        self.calls: list[dict[str, Any]] = []

    def search(
        self,
        query: str,
        *,
        user_id: int,
        limit: int,
        offset: int,
    ) -> list[DocumentSearchResult]:
        self.calls.append(
            {
                "query": query,
                "user_id": user_id,
                "limit": limit,
                "offset": offset,
            }
        )
        return self.results


class RecordingAnswerAdapter:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.result: Any = None
        self.mutate_metadata = False
        self.scripted_results: list[AnswerGenerationResult] = []

    def compose(
        self,
        task: str,
        question: str,
        locale: str,
        evidence: list[AnswerEvidence],
    ) -> Any:
        self.calls.append(
            {
                "task": task,
                "question": question,
                "locale": locale,
                "evidence": evidence,
            }
        )
        if self.mutate_metadata and evidence[0].metadata is not None:
            evidence[0].metadata.title = "AI-supplied title"
            evidence[0].metadata.reference = "AI-SUPPLIED"
        if self.scripted_results:
            return self.scripted_results.pop(0)
        if self.result is not None:
            return self.result
        return AnswerGenerationResult(
            answer=evidence[0].quote,
            state="answered",
            claims=[
                {
                    "text": evidence[0].quote,
                    "chunk_ids": [evidence[0].chunk_id],
                }
            ],
            warnings=[],
        )


@pytest.fixture
def ask_api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[
    tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ]
]:
    clear_all_answer_contexts()
    ask_rate_limiter.clear()
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-ask-api-test-signing-key"),
    )
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Role.__table__.create(engine)
    User.__table__.create(engine)
    user_roles.create(engine)
    Document.__table__.create(engine)
    DocumentACL.__table__.create(engine)
    DocumentRoleACL.__table__.create(engine)
    DocumentPage.__table__.create(engine)
    Chunk.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    search_service = StubDocumentSearchService()
    answer_adapter = RecordingAnswerAdapter()

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(ask_router, prefix="/api")
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_document_search_service_factory] = (
        lambda: lambda: search_service
    )
    app.dependency_overrides[get_answer_generation_adapter] = (
        lambda: answer_adapter
    )
    try:
        with TestClient(app) as client:
            yield client, factory, search_service, answer_adapter
    finally:
        engine.dispose()


def test_ask_rate_limit_is_per_authenticated_user(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.api.routes.ask as ask_route
    from app.services.ask_rate_limit import UserRateLimiter

    client, factory, _search_service, _answer_adapter = ask_api
    monkeypatch.setattr(ask_route, "ask_rate_limiter", UserRateLimiter(limit=2))
    first_user_id = _create_user(factory, "ask-rate-limit-first")
    second_user_id = _create_user(factory, "ask-rate-limit-second")

    for _ in range(2):
        response = client.post(
            "/api/ask",
            headers=_headers(first_user_id),
            json=_payload(question="No matching synthetic record?"),
        )
        assert response.status_code == 200

    limited = client.post(
        "/api/ask",
        headers=_headers(first_user_id),
        json=_payload(question="No matching synthetic record?"),
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0

    other_user = client.post(
        "/api/ask",
        headers=_headers(second_user_id),
        json=_payload(question="No matching synthetic record?"),
    )
    assert other_user.status_code == 200


def _create_user(factory: sessionmaker[Session], username: str) -> int:
    with factory.begin() as session:
        user = User(username=username, password_hash="unused-test-hash")
        session.add(user)
        session.flush()
        return user.id


def _create_document(
    factory: sessionmaker[Session],
    *,
    owner_id: int,
    source_record_id: str,
    title: str,
    quote: str,
    grant_user_id: int | None,
    kind: str = "procedure",
) -> DocumentSearchResult:
    with factory.begin() as session:
        document = Document(
            source="shared",
            source_record_id=source_record_id,
            reference=f"REF-{source_record_id}",
            family="procurement",
            language="en",
            status="approved",
            date=date(2026, 6, 12),
            kind=kind,
            title=title,
            document_type=kind,
            owner_id=owner_id,
            version="1",
            ingestion_status="success",
        )
        session.add(document)
        session.flush()
        chunk = Chunk(
            document_id=document.id,
            page_number=2,
            chunk_index=0,
            original_text=quote,
            normalized_text=quote.casefold(),
            embedding_384=[1.0] + [0.0] * 383,
            weak_ocr=False,
        )
        session.add(chunk)
        session.add(
            DocumentPage(
                document_id=document.id,
                page_number=2,
                original_text=quote,
                weak_ocr=False,
            )
        )
        if grant_user_id is not None:
            session.add(
                DocumentACL(
                    user_id=grant_user_id,
                    document_id=document.id,
                    permission="read",
                )
            )
        session.flush()
        return DocumentSearchResult(
            chunk_id=chunk.id,
            document_id=document.id,
            page_number=chunk.page_number,
            text=quote,
            relevance_score=1 / 61,
        )


def _headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "task": "search",
        "question": "Which procedure is approved?",
        "locale": "en",
    }
    payload.update(overrides)
    return payload


def test_ask_returns_answer_with_backend_verified_citations(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-reader")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P2",
        title="Backend verified title",
        quote="Version 2 is approved.",
        grant_user_id=user_id,
    )
    search_service.results = [result]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "state": "answered",
        "answer": "Version 2 is approved.",
        "elapsed_ms": body["elapsed_ms"],
        "citations": [
            {
                "id": "c1",
                "document_id": "P2",
                "reference": "REF-P2",
                "page": 2,
                "title": "Backend verified title",
                "source": "shared",
                "status": "approved",
                "date": "2026-06-12",
                "language": "en",
                "version": "1",
                "quote": "Version 2 is approved.",
                "previous_versions": [],
            }
        ],
        "warnings": [],
        "items": [
            {
                "date": None,
                "status": None,
                "text": "Version 2 is approved.",
                "citation_ids": ["c1"],
                    "record_id": None,
                    "due_date": None,
                    "followup_state": None,
                    "uncertain": False,
            }
        ],
        "preview": None,
        "answer_adapter": None,
        "answer_model": None,
        "fallback_reason": None,
        "clarification_options": [],
    }
    assert body["elapsed_ms"] >= 0
    adapter_evidence = answer_adapter.calls[0]["evidence"][0]
    assert adapter_evidence.chunk_id == result.chunk_id
    assert adapter_evidence.document_id == "P2"
    assert adapter_evidence.page == 2
    assert adapter_evidence.quote == "Version 2 is approved."
    assert adapter_evidence.weak_ocr is False
    assert adapter_evidence.date == date(2026, 6, 12)
    assert adapter_evidence.status == "approved"
    assert adapter_evidence.metadata.title == "Backend verified title"


def test_ask_citation_lists_only_readable_superseded_versions(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, _ = ask_api
    reader_id = _create_user(factory, "version-reader")
    other_owner_id = _create_user(factory, "version-other-owner")
    current = _create_document(
        factory,
        owner_id=reader_id,
        source_record_id="SYN-001",
        title="Latest procurement procedure",
        quote="Supplier checks and records-office filing are required.",
        grant_user_id=reader_id,
    )
    readable_previous = _create_document(
        factory,
        owner_id=other_owner_id,
        source_record_id="SYN-125",
        title="Previous procurement procedure",
        quote="Previous synthetic procedure.",
        grant_user_id=reader_id,
    )
    restricted_previous = _create_document(
        factory,
        owner_id=other_owner_id,
        source_record_id="SYN-099",
        title="Restricted older procedure",
        quote="Restricted synthetic procedure.",
        grant_user_id=other_owner_id,
    )
    with factory.begin() as session:
        current_document = session.get(Document, current.document_id)
        readable_document = session.get(Document, readable_previous.document_id)
        restricted_document = session.get(Document, restricted_previous.document_id)
        assert current_document is not None
        assert readable_document is not None
        assert restricted_document is not None
        current_document.version = "3"
        readable_document.version = "2"
        readable_document.status = "superseded"
        restricted_document.version = "1"
        restricted_document.status = "superseded"
        readable_document.logical_document_id = current_document.logical_document_id
        restricted_document.logical_document_id = current_document.logical_document_id
        readable_document.supersedes_document_id = restricted_document.id
        current_document.supersedes_document_id = readable_document.id

    search_service.results = [current]
    response = client.post(
        "/api/ask",
        headers=_headers(reader_id),
        json=_payload(),
    )

    assert response.status_code == 200
    citation = response.json()["citations"][0]
    assert citation["document_id"] == "SYN-001"
    assert citation["previous_versions"] == [
        {
            "document_id": readable_previous.document_id,
            "source_record_id": "SYN-125",
            "version": "2",
            "title": "Previous procurement procedure",
            "status": "superseded",
            "date": "2026-06-12",
        }
    ]
    assert len(response.json()["citations"]) == 1
    previous_record_ids = {
        version["source_record_id"]
        for version in citation["previous_versions"]
    }
    assert all(
        item["record_id"] not in previous_record_ids
        for item in response.json()["items"]
    )


@pytest.mark.parametrize(
    ("question", "locale"),
    [
        ("Which version is current?", "en"),
        ("ما الإصدار الحالي؟", "ar"),
    ],
)
def test_current_version_answer_is_anchored_when_model_cites_only_history(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    question: str,
    locale: str,
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "current-version-reader")
    identity = uuid4().hex
    current_id = f"REC-{identity}-CURRENT"
    previous_id = f"REC-{identity}-PREVIOUS"
    current_title = f"Current synthetic record {identity}"
    previous_quote = f"Prior release {identity} listed an older requirement."
    current_quote = f"Current release {identity} records an approved requirement."
    current_result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id=current_id,
        title=current_title,
        quote=current_quote,
        grant_user_id=user_id,
    )
    previous_result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id=previous_id,
        title=f"Previous synthetic record {identity}",
        quote=previous_quote,
        grant_user_id=user_id,
    )
    current_date = date.today()
    with factory.begin() as session:
        current = session.get(Document, current_result.document_id)
        previous = session.get(Document, previous_result.document_id)
        assert current is not None
        assert previous is not None
        previous.logical_document_id = current.logical_document_id
        previous.version = "3"
        previous.status = "superseded"
        current.version = "4"
        current.status = "approved"
        current.date = current_date
        current.supersedes_document_id = previous.id

    search_service.results = [previous_result, current_result]
    answer_adapter.scripted_results = [
        AnswerGenerationResult(
            answer=previous_quote,
            state="answered",
            claims=[
                AnswerClaim(
                    text=previous_quote,
                    chunk_ids=[previous_result.chunk_id],
                )
            ],
            warnings=[],
            answer_adapter="gemini",
        )
    ]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(question=question, locale=locale),
    )

    assert response.status_code == 200
    body = response.json()
    if locale == "ar":
        arabic_digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
        expected_prefix = (
            f"الإصدار الحالي: {current_title}؛ رقم الإصدار ٤؛ "
            f"الحالة معتمد؛ التاريخ "
            f"{current_date.isoformat().translate(arabic_digits)}."
        )
    else:
        expected_prefix = (
            f"Current version: {current_title}; version 4; "
            f"status approved; date {current_date.isoformat()}."
        )
    assert body["state"] == "answered"
    assert body["answer"].startswith(expected_prefix)
    assert previous_quote not in body["answer"]
    assert [citation["document_id"] for citation in body["citations"]] == [
        current_id
    ]
    assert body["citations"][0]["title"] == current_title
    assert body["citations"][0]["version"] == "4"
    assert body["citations"][0]["status"] == "approved"
    assert body["citations"][0]["date"] == current_date.isoformat()
    assert body["items"][0]["citation_ids"] == ["c1"]


def test_ask_requires_authentication(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, _, _, _ = ask_api

    response = client.post("/api/ask", json=_payload())

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("locale", ["ar", "en"])
@pytest.mark.parametrize("task", ["search", "agreements"])
def test_ask_passes_arabic_and_english_locales_to_adapter(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    locale: str,
    task: str,
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, f"locale-{locale}")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id=f"P-{locale}",
        title="Procedure",
        quote="Quote",
        grant_user_id=user_id,
    )
    search_service.results = [result]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(locale=locale, task=task),
    )

    assert response.status_code == 200
    assert answer_adapter.calls[0]["locale"] == locale
    assert answer_adapter.calls[0]["task"] == task


@pytest.mark.parametrize(
    ("question", "locale"),
    [
        ("أين يجب حفظ تقرير التدريب؟", "ar"),
        ("ما الإدارة والمالك المذكوران لتقارير التدريب؟", "ar"),
    ],
)
def test_filing_question_supplements_and_prioritizes_authorized_guide(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    question: str,
    locale: str,
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "filing-guide-reader")
    report = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="REPORT-1",
        title="Synthetic training report",
        quote="Synthetic training completion report.",
        grant_user_id=user_id,
        kind="training_report",
    )
    guide = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="GUIDE-1",
        title="Synthetic classification guide",
        quote="Training reports belong in /Demo/Training/Reports.",
        grant_user_id=user_id,
        kind="guide",
    )
    search_service.results = [report, guide]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(
            question=question,
            locale=locale,
        ),
    )

    assert response.status_code == 200
    assert len(search_service.calls) == 2
    assert search_service.calls[1]["query"] == "filing classification guide"
    assert answer_adapter.calls[0]["evidence"][0].metadata.kind == "guide"


@pytest.mark.parametrize(
    ("task", "expected_count"),
    [("search", 5), ("agreements", 6)],
)
def test_generation_context_limits_only_non_summary_evidence(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    task: str,
    expected_count: int,
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, f"context-size-{task}")
    search_service.results = [
        _create_document(
            factory,
            owner_id=user_id,
            source_record_id=f"CTX-{index}",
            title=f"Synthetic record {index}",
            quote=f"Synthetic context passage {index}.",
            grant_user_id=user_id,
        )
        for index in range(6)
    ]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(
            task=task,
            question="What was agreed?" if task == "agreements" else "Which procedure is approved?",
        ),
    )

    assert response.status_code == 200
    assert len(answer_adapter.calls[0]["evidence"]) == expected_count


def test_partner_summary_expands_to_authorized_dated_records(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "partner-summary-reader")
    agreement = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="SYN-121",
        title="Partner Delta agreement",
        quote="Agreement dated 2026-04-04: Partner Delta agreed to quarterly summaries.",
        grant_user_id=user_id,
        kind="agreement",
    )
    minutes = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="SYN-122",
        title="Partner Delta minutes",
        quote="Minutes dated 2026-04-18: both parties confirmed the review window.",
        grant_user_id=user_id,
        kind="meeting_minutes",
    )
    correspondence = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="SYN-123",
        title="Partner Delta correspondence",
        quote="Correspondence dated 2026-04-22: Partner Delta confirmed the calendar.",
        grant_user_id=user_id,
        kind="correspondence",
    )
    unrelated = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="SYN-040",
        title="Partner Sigma correspondence",
        quote="Correspondence dated 2027-05-15 assigned the Operations team.",
        grant_user_id=user_id,
        kind="correspondence",
    )
    with factory.begin() as session:
        for result in (agreement, minutes, correspondence):
            document = session.get(Document, result.document_id)
            assert document is not None
            document.partner = "Partner Delta"
        for result, record_date in (
            (agreement, date(2026, 4, 4)),
            (minutes, date(2026, 4, 18)),
            (correspondence, date(2026, 4, 22)),
        ):
            document = session.get(Document, result.document_id)
            assert document is not None
            document.date = record_date
        unrelated_document = session.get(Document, unrelated.document_id)
        assert unrelated_document is not None
        unrelated_document.partner = "Partner Sigma"
    search_service.results = [agreement, unrelated]
    answer_adapter.scripted_results = [
        AnswerGenerationResult(
            answer="The agreement was signed on 2026-04-04. The minutes confirmed the review window on 2026-04-18.",
            state="answered",
            claims=[
                {"text": "The agreement was signed on 2026-04-04.", "chunk_ids": [agreement.chunk_id]},
                {"text": "The minutes confirmed the review window on 2026-04-18.", "chunk_ids": [minutes.chunk_id]},
                {"text": "Correspondence dated 2027-05-15 assigned Operations.", "chunk_ids": [correspondence.chunk_id]},
            ],
            warnings=[],
            answer_adapter="gemini",
            answer_model="gemini-test",
        ),
    ]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(
            task="agreements",
            question="What was agreed with Partner Delta?",
        ),
    )

    assert response.status_code == 200
    assert {item.document_id for item in answer_adapter.calls[0]["evidence"]} == {
        "SYN-121", "SYN-122", "SYN-123"
    }
    assert {item["document_id"] for item in response.json()["citations"]} == {
        "SYN-121", "SYN-122", "SYN-123"
    }
    assert len(answer_adapter.calls) == 1
    assert "Correspondence dated 2026-04-22: Partner Delta confirmed the calendar." in response.json()["answer"]
    assert "2027-05-15" not in response.json()["answer"]


def test_agreement_summary_dates_use_one_iso_style_in_arabic() -> None:
    result = AnswerGenerationResult(
        answer="في 18 أبريل 2026، أكد الطرفان ذلك لعام 2026. وفي ٢٠٢٦-٠٤-٠٤ بدأ الاتفاق.",
        state="answered",
        claims=[AnswerClaim(text="في 18 أبريل 2026، أكد الطرفان ذلك لعام 2026.", chunk_ids=[18]),
                AnswerClaim(text="وفي ٢٠٢٦-٠٤-٠٤ بدأ الاتفاق.", chunk_ids=[19])],
        warnings=[],
        answer_adapter="gemini",
    )

    normalized = AnswerOrchestrationService._normalize_agreement_claim_dates(
        result, "ar"
    )

    assert normalized.claims[0].text == "في ٢٠٢٦-٠٤-١٨، أكد الطرفان ذلك لعام ٢٠٢٦."
    assert normalized.claims[1].text == "وفي ٢٠٢٦-٠٤-٠٤ بدأ الاتفاق."


def test_agreement_summary_dates_use_iso_style_in_english() -> None:
    result = AnswerGenerationResult(
        answer="The minutes dated 18 April 2026 confirmed the schedule.",
        state="answered",
        claims=[
            AnswerClaim(
                text="The minutes dated 18 April 2026 confirmed the schedule.",
                chunk_ids=[20],
            )
        ],
        warnings=[],
        answer_adapter="gemini",
    )

    normalized = AnswerOrchestrationService._normalize_agreement_claim_dates(
        result, "en"
    )

    assert normalized.claims[0].text == (
        "The minutes dated 2026-04-18 confirmed the schedule."
    )


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("en", "Dated 2026-04-22, Partner Delta confirmed the calendar."),
        ("ar", "بتاريخ 2026-04-22، Partner Delta confirmed the calendar."),
    ],
)
def test_agreement_claim_gets_only_a_quote_supported_record_date(
    locale: str,
    expected: str,
) -> None:
    evidence = AnswerEvidence(
        chunk_id=21,
        document_id="SYN-123",
        page=1,
        quote="Correspondence dated 2026-04-22: Partner Delta confirmed the calendar.",
        weak_ocr=False,
        date=date(2026, 4, 22),
    )
    result = AnswerGenerationResult(
        answer="Partner Delta confirmed the calendar.",
        state="answered",
        claims=[
            AnswerClaim(
                text="Partner Delta confirmed the calendar.", chunk_ids=[21]
            )
        ],
        warnings=[],
        answer_adapter="gemini",
    )

    dated = AnswerOrchestrationService._prefix_supported_record_dates(
        result, {21: evidence}, locale
    )

    assert dated.claims[0].text == expected
    assert AnswerOrchestrationService._claim_supported(
        dated.claims[0].text, evidence.quote
    )


def test_agreement_claim_uses_server_date_when_quote_omits_it() -> None:
    evidence = AnswerEvidence(
        chunk_id=22,
        document_id="SYN-124",
        page=1,
        quote="Partner Delta confirmed the calendar.",
        weak_ocr=False,
        date=date(2026, 4, 22),
    )
    result = AnswerGenerationResult(
        answer=evidence.quote,
        state="answered",
        claims=[AnswerClaim(text=evidence.quote, chunk_ids=[22])],
        warnings=[],
        answer_adapter="gemini",
    )

    dated = AnswerOrchestrationService._prefix_supported_record_dates(
        result, {22: evidence}, "en"
    )

    assert dated.claims[0].text == (
        "Dated 2026-04-22, Partner Delta confirmed the calendar."
    )
    assert AnswerOrchestrationService._claim_supported(
        dated.claims[0].text,
        evidence.quote,
        metadata_date=evidence.date,
    )
    assert not AnswerOrchestrationService._claim_supported(
        "Dated 2026-04-22, record number 99 confirmed the calendar.",
        evidence.quote,
        metadata_date=evidence.date,
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [("task", "unsupported"), ("locale", "fr")],
)
def test_ask_rejects_unsupported_task_and_locale(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
    field: str,
    value: str,
) -> None:
    client, factory, _, _ = ask_api
    user_id = _create_user(factory, f"invalid-{field}")

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(**{field: value}),
    )

    assert response.status_code == 422


def test_ask_returns_insufficient_without_calling_adapter_for_empty_search(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "empty-ask")

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["answer"] == (
        "No verified answer found in your documents."
    )
    assert response.json()["citations"] == []
    assert response.json()["items"] == []
    assert response.json()["preview"] is None
    assert search_service.calls[0]["user_id"] == user_id
    assert answer_adapter.calls == []


def test_ask_abstains_when_requested_record_number_is_not_in_authorized_evidence(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "record-number-reader")
    search_service.results = [
        _create_document(
            factory,
            owner_id=user_id,
            source_record_id="SYN-003",
            title="Synthetic training completion report",
            quote="Synthetic training completion report.",
            grant_user_id=user_id,
        )
    ]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(
            question="Show me Synthetic training report record 107.",
        ),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["answer"] == (
        "No verified answer found in your documents."
    )
    assert response.json()["citations"] == []
    assert answer_adapter.calls == []


def test_unauthorized_search_results_never_reach_answer_adapter(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-unauthorized-reader")
    owner_id = _create_user(factory, "ask-document-owner")
    restricted = _create_document(
        factory,
        owner_id=owner_id,
        source_record_id="SECRET",
        title="Restricted title",
        quote="Restricted secret text.",
        grant_user_id=owner_id,
    )
    search_service.results = [restricted]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["citations"] == []
    assert answer_adapter.calls == []
    assert "Restricted secret text" not in response.text
    assert search_service.calls[0]["user_id"] == user_id


def test_reranker_receives_only_hydrated_authorized_top_ten(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    _, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "reranker-reader")
    owner_id = _create_user(factory, "reranker-owner")
    authorized = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="RERANK-ALLOWED",
        title="Allowed synthetic procedure",
        quote="The authorized procedure is approved.",
        grant_user_id=user_id,
    )
    unauthorized = _create_document(
        factory,
        owner_id=owner_id,
        source_record_id="RERANK-RESTRICTED",
        title="Restricted synthetic procedure",
        quote="Restricted content must not reach the reranker.",
        grant_user_id=owner_id,
    )
    search_service.results = [unauthorized, authorized]

    class RecordingReranker:
        seen: list[AnswerEvidence] = []

        def rerank(self, question, evidence):
            self.seen = list(evidence)
            ranked = [
                item.model_copy(update={"reranker_score": 0.8})
                for item in evidence
            ]
            return ranked, 0.8

    reranker = RecordingReranker()
    with factory() as session:
        service = AnswerOrchestrationService(
            session,
            lambda: search_service,
            answer_adapter,
            answer_reranker=reranker,
        )
        response = service.ask(
            AskRequest(
                task="search",
                question="Which procedure is approved?",
                locale="en",
            ),
            user_id=user_id,
        )

    assert search_service.calls[-1]["limit"] == 10
    assert len(reranker.seen) == 1
    assert reranker.seen[0].document_id == "RERANK-ALLOWED"
    assert "Restricted content" not in reranker.seen[0].quote
    assert len(answer_adapter.calls[-1]["evidence"]) == 1
    assert response.state == "answered"
    assert [citation.document_id for citation in response.citations] == [
        "RERANK-ALLOWED"
    ]


def test_reranker_threshold_returns_insufficient_without_answer_generation(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    _, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "reranker-low-score")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="RERANK-LOW",
        title="Synthetic procedure",
        quote="A potentially relevant synthetic passage.",
        grant_user_id=user_id,
    )
    search_service.results = [result]

    class LowScoreReranker:
        def rerank(self, _question, evidence):
            return [
                item.model_copy(update={"reranker_score": 0.004})
                for item in evidence
            ], 0.004

    with factory() as session:
        service = AnswerOrchestrationService(
            session,
            lambda: search_service,
            answer_adapter,
            answer_reranker=LowScoreReranker(),
        )
        response = service.ask(
            AskRequest(
                task="search",
                question="Unanswerable synthetic question.",
                locale="en",
            ),
            user_id=user_id,
        )

    assert response.state == "insufficient"
    assert response.citations == []
    assert answer_adapter.calls == []


def test_ask_maps_multiple_chunk_ids_to_response_local_citations(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-multiple-citations")
    first = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P1",
        title="First",
        quote="First quote.",
        grant_user_id=user_id,
    )
    second = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P2",
        title="Second",
        quote="Second quote.",
        grant_user_id=user_id,
    )
    search_service.results = [first, second]
    answer_adapter.result = {
        "answer": "Second quote. First quote.",
        "state": "answered",
        "claims": [
            {
                "text": "Second quote.",
                "chunk_ids": [second.chunk_id],
            },
            {
                "text": "First quote.",
                "chunk_ids": [first.chunk_id],
            },
        ],
        "warnings": [
            {
                "code": "conflict",
                "chunk_ids": [second.chunk_id],
                "message": "Review both passages.",
            }
        ],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    body = response.json()
    assert [citation["id"] for citation in body["citations"]] == ["c1", "c2"]
    assert body["items"][0]["citation_ids"] == ["c2"]
    assert body["items"][1]["citation_ids"] == ["c1"]
    assert body["warnings"][0]["citation_ids"] == ["c2"]
    assert body["citations"][0]["version"] == "1"


def test_ambiguous_answer_offers_authorized_records_and_selection_is_rechecked(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-clarification-options")
    first = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="CLARIFY-1",
        title="First authorized record",
        quote="First authorized record is about training.",
        grant_user_id=user_id,
    )
    second = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="CLARIFY-2",
        title="Second authorized record",
        quote="Second authorized record is about training.",
        grant_user_id=user_id,
    )
    search_service.results = [first, second]
    answer_adapter.result = {
        "answer": "Which training record do you mean?",
        "state": "needs_clarification",
        "claims": [],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )
    assert response.status_code == 200
    options = response.json()["clarification_options"]
    assert [option["record_id"] for option in options] == ["CLARIFY-1", "CLARIFY-2"]

    first_quote = "First authorized record is about training."
    answer_adapter.result = {
        "answer": first_quote,
        "state": "answered",
        "claims": [{"text": first_quote, "chunk_ids": [first.chunk_id]}],
        "warnings": [],
    }
    selected = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json={**_payload(), "document_id": first.document_id},
    )
    assert selected.status_code == 200
    assert [item["document_id"] for item in selected.json()["citations"]] == ["CLARIFY-1"]
    assert len(answer_adapter.calls[-1]["evidence"]) == 1


def test_follow_up_reuses_only_user_record_context_and_rechecks_acl(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-follow-up-reader")
    first = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="FOLLOW-1",
        title="Procurement procedure",
        quote=(
            "The procurement process requires budget approval. "
            "The records officer handles procurement correspondence."
        ),
        grant_user_id=user_id,
    )
    second = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="FOLLOW-2",
        title="Procurement correspondence",
        quote="The records officer handles procurement correspondence.",
        grant_user_id=user_id,
    )
    search_service.results = [first, second]
    first_question = "What does the procurement process require?"
    first_quote = (
        "The procurement process requires budget approval. "
        "The records officer handles procurement correspondence."
    )
    answer_adapter.result = {
        "answer": first_quote,
        "state": "answered",
        "claims": [{"text": first_quote, "chunk_ids": [first.chunk_id]}],
        "warnings": [],
    }
    initial = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(question=first_question),
    )
    assert initial.status_code == 200

    second_quote = "The records officer handles procurement correspondence."
    answer_adapter.result = {
        "answer": second_quote,
        "state": "answered",
        "claims": [{"text": second_quote, "chunk_ids": [first.chunk_id]}],
        "warnings": [],
    }
    follow_up = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(question="And who handles it?"),
    )
    assert follow_up.status_code == 200
    assert search_service.calls[-1]["query"] == (
        f"{first_question} And who handles it?"
    )
    assert [item["document_id"] for item in follow_up.json()["citations"]] == ["FOLLOW-1"]
    assert [item.chunk_id for item in answer_adapter.calls[-1]["evidence"]] == [first.chunk_id]

    other_user_id = _create_user(factory, "ask-follow-up-other-user")
    other = _create_document(
        factory,
        owner_id=other_user_id,
        source_record_id="FOLLOW-3",
        title="Other user's record",
        quote="The other user's record is separately accessible.",
        grant_user_id=other_user_id,
    )
    search_service.results = [other]
    answer_adapter.result = {
        "answer": other.text,
        "state": "answered",
        "claims": [{"text": other.text, "chunk_ids": [other.chunk_id]}],
        "warnings": [],
    }
    other_response = client.post(
        "/api/ask",
        headers=_headers(other_user_id),
        json=_payload(question="And who handles it?"),
    )
    assert other_response.status_code == 200
    assert [item["document_id"] for item in other_response.json()["citations"]] == ["FOLLOW-3"]


@pytest.mark.parametrize(
    ("question", "is_follow_up"),
    [
        ("How many approvals are needed?", False),
        ("من الموظف الذي اتخذ القرار؟", False),
        ("Who handles it?", True),
        ("And where is it filed?", True),
        ("ومن يتولى ذلك؟", True),
    ],
)
def test_follow_up_detection_requires_contextual_reference(
    question: str,
    is_follow_up: bool,
) -> None:
    assert bool(FOLLOW_UP_PATTERN.search(question.strip())) is is_follow_up


def test_ask_abstains_when_claim_contains_unsupported_facts(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-unsupported-claim")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="GROUNDING-001",
        title="Grounding evidence",
        quote="The authorized procedure is approved.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "The procedure is approved for every department.",
        "state": "answered",
        "claims": [
            {
                "text": "The procedure is approved for every department.",
                "chunk_ids": [result.chunk_id],
            }
        ],
        "warnings": [],
        "answer_adapter": "gemini",
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["citations"] == []
    assert response.json()["answer"] == (
        "No verified answer found in your documents."
    )


def test_ask_keeps_only_claims_with_supported_numbers_dates_and_statuses(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-fact-check")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P7",
        title="Synthetic appointment record",
        quote="The invented appointment is on 2026-01-15 and is approved.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "Unchecked extra prose. The appointment is on 2026-01-16 and approved.",
        "state": "answered",
        "claims": [
            {
                "text": "The appointment is on 2026-01-16 and approved.",
                "chunk_ids": [result.chunk_id],
            }
        ],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["citations"] == []


def test_ask_builds_displayed_answer_only_from_supported_claims(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-claims-only")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P9",
        title="Synthetic record",
        quote="The fictional office is Cedar.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "Unchecked extra prose. The fictional office is Cedar.",
        "state": "answered",
        "claims": [
            {
                "text": "The fictional office is Cedar.",
                "chunk_ids": [result.chunk_id],
            }
        ],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "The fictional office is Cedar."


def test_ask_rejects_wrong_record_id_in_generated_claim(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-wrong-generated-id")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P10",
        title="Synthetic record",
        quote="Record SYN-005 is approved.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "Record SYN-006 is approved.",
        "state": "answered",
        "claims": [
            {
                "text": "Record SYN-006 is approved.",
                "chunk_ids": [result.chunk_id],
            }
        ],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["citations"] == []


@pytest.mark.parametrize(
    ("question", "quote", "expected"),
    [
        (
            "What vehicle registration number appears in the letter?",
            "A vehicle access permit was requested before 2026-07-15.",
            False,
        ),
        (
            "What is the exact financial amount?",
            "Budget approval must be documented before purchase.",
            False,
        ),
        (
            "What confidential classification is assigned?",
            "The filing category is Training.",
            False,
        ),
        (
            "ما الحد المالي الدقيق؟",
            "يجب توثيق اعتماد الميزانية قبل الشراء.",
            False,
        ),
        (
            "ما تصنيف السرية المعين لتقرير التدريب؟",
            "Use category Training and department Programs.",
            False,
        ),
        (
            "What is the vehicle registration number?",
            "The vehicle registration number is AB-417.",
            True,
        ),
    ],
)
def test_ask_abstains_when_requested_fact_type_is_absent(
    question: str,
    quote: str,
    expected: bool,
) -> None:
    assert AnswerOrchestrationService._requested_fact_is_present(
        question,
        [quote],
    ) is expected


def test_ask_accepts_arabic_digits_and_status_synonyms_when_supported(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-arabic-facts")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P8",
        title="موعد اصطناعي",
        quote="موعد المراجعة 2026-٠١-١٥ والحالة معتمد.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "موعد المراجعة ٢٠٢٦/٠١/١٥ والحالة معتمدة.",
        "state": "answered",
        "claims": [
            {
                "text": "موعد المراجعة ٢٠٢٦/٠١/١٥ والحالة معتمدة.",
                "chunk_ids": [result.chunk_id],
            }
        ],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(locale="ar"),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "answered"
    assert response.json()["answer"] == "موعد المراجعة ٢٠٢٦-٠١-١٥ والحالة معتمدة."


def test_arabic_extractive_fallback_labels_english_quote_as_source_text(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-arabic-fallback")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P-AR-FALLBACK",
        title="Synthetic English record",
        quote="The approved procedure requires budget approval by 2026-07-15.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    source_quote = "The approved procedure requires budget approval by 2026-07-15."
    answer_adapter.result = {
        "answer": source_quote,
        "state": "answered",
        "claims": [{"text": source_quote, "chunk_ids": [result.chunk_id]}],
        "warnings": [],
        "answer_adapter": "extractive",
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(locale="ar"),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["answer"].startswith("تعذّرت الإجابة بالعربية؛ مقتطف المصدر: ")
    assert body["answer_adapter"] == "extractive"
    assert body["citations"][0]["quote"] == source_quote


def test_rejected_gemini_output_falls_back_to_extractive_answer(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-rejected-gemini-fallback")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P-GEMINI-REJECTED",
        title="Synthetic procedure",
        quote="The synthetic procedure is approved after the committee signs.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "",
        "state": "insufficient",
        "claims": [{"text": "This must be rejected.", "chunk_ids": [result.chunk_id]}],
        "warnings": [],
        "answer_adapter": "gemini",
        "answer_model": "gemini-test",
    }
    client.app.dependency_overrides[get_answer_generation_adapter] = lambda: (
        FallbackAnswerGenerationAdapter(answer_adapter)
    )

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(question="When is the synthetic procedure approved?"),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["state"] == "answered"
    assert body["answer_adapter"] == "extractive"
    assert "validation" in body["fallback_reason"].casefold()
    assert body["citations"][0]["document_id"] == "P-GEMINI-REJECTED"


def test_claim_check_accepts_arabic_claim_over_english_evidence() -> None:
    assert AnswerOrchestrationService._claim_supported(
        "تم اعتماد الإجراء SYN-008 بتاريخ ٢٠٢٦-٠٧-١٥.",
        "SYN-008 procedure approved on 2026-07-15.",
    )
    assert not AnswerOrchestrationService._claim_supported(
        "تم اعتماد الإجراء SYN-008 بتاريخ ٢٠٢٦-٠٧-١٦.",
        "SYN-008 procedure approved on 2026-07-15.",
    )
    assert not AnswerOrchestrationService._claim_supported(
        "الإجراء SYN-008 مسودة بتاريخ ٢٠٢٦-٠٧-١٥.",
        "SYN-008 procedure approved on 2026-07-15.",
    )


def test_ai_supplied_metadata_cannot_override_backend_citations(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-metadata")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P3",
        title="Database title",
        quote="Verified quotation.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.mutate_metadata = True

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 200
    citation = response.json()["citations"][0]
    assert citation["title"] == "Database title"
    assert citation["reference"] == "REF-P3"
    assert citation["quote"] == "Verified quotation."


def test_ask_rejects_ai_references_outside_retrieved_evidence(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-bad-citation")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P4",
        title="Procedure",
        quote="Allowed quote.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "Unsupported claim.",
        "state": "answered",
        "claims": [{"text": "Unsupported claim.", "chunk_ids": [99999]}],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The answer generator returned an invalid result."
    }


def test_record_number_guard_accepts_reference_number_in_authorized_text(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, _answer_adapter = ask_api
    user_id = _create_user(factory, "ask-reference-number")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P6",
        title="Facilities correspondence",
        quote="Reference 135. Owner is the security team.",
        grant_user_id=user_id,
    )
    search_service.results = [result]

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(question="Who owns record number 135?"),
    )

    assert response.status_code == 200
    assert response.json()["state"] == "answered"
    assert response.json()["citations"][0]["document_id"] == "P6"


def test_ask_rejects_malformed_ai_output(
    ask_api: tuple[
        TestClient,
        sessionmaker[Session],
        StubDocumentSearchService,
        RecordingAnswerAdapter,
    ],
) -> None:
    client, factory, search_service, answer_adapter = ask_api
    user_id = _create_user(factory, "ask-malformed-output")
    result = _create_document(
        factory,
        owner_id=user_id,
        source_record_id="P5",
        title="Procedure",
        quote="Allowed quote.",
        grant_user_id=user_id,
    )
    search_service.results = [result]
    answer_adapter.result = {
        "answer": "Unsupported state.",
        "state": "unknown",
        "claims": [],
        "warnings": [],
    }

    response = client.post(
        "/api/ask",
        headers=_headers(user_id),
        json=_payload(),
    )

    assert response.status_code == 502
