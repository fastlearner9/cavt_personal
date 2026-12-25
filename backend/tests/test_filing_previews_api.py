from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.answer import (
    AnswerEvidence,
    AnswerGenerationResult,
    FilingReport,
    FilingSuggestion,
)
from app.api.dependencies import get_answer_generation_adapter
from app.api.routes.ask import router as ask_router
from app.api.routes.audit import router as audit_router
from app.api.routes.previews import router as previews_router
from app.auth import create_access_token
from app.config import settings
from app.database import get_db
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    FilingPreview,
    Role,
    User,
    user_roles,
)
from app.schemas import FilingPreviewResponse


class StubSuggestionAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[FilingReport, list[AnswerEvidence]]] = []
        self.result: Any = "default"

    def compose(
        self,
        task: str,
        question: str,
        locale: str,
        evidence: list[AnswerEvidence],
    ) -> AnswerGenerationResult:
        raise AssertionError("Filing tests should not call compose.")

    def suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        self.calls.append((report, guide_rules))
        if self.result is None:
            return None
        if self.result != "default":
            return self.result
        return FilingSuggestion(
            category="Training",
            department="Programs",
            owner="Training lead",
            folder="/Programs/Training",
            tags=["report"],
            guide_evidence_id=guide_rules[0].chunk_id,
        )


@pytest.fixture
def filing_api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[
    tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter]
]:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-filing-api-test-signing-key"),
    )
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        Role.__table__,
        User.__table__,
        user_roles,
        Document.__table__,
        DocumentPage.__table__,
        Chunk.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
        FilingPreview.__table__,
        AuditEvent.__table__,
    ):
        table.create(engine)
    factory = sessionmaker(bind=engine)
    adapter = StubSuggestionAdapter()

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(ask_router, prefix="/api")
    app.include_router(audit_router, prefix="/api")
    app.include_router(previews_router, prefix="/api")
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_answer_generation_adapter] = lambda: adapter
    try:
        with TestClient(app) as client:
            yield client, factory, adapter
    finally:
        engine.dispose()


def _create_user(
    factory: sessionmaker[Session],
    username: str,
    role_name: str | None = None,
) -> int:
    with factory.begin() as session:
        user = User(username=username, password_hash="unused-test-hash")
        if role_name is not None:
            role = session.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name)
            user.roles.append(role)
        session.add(user)
        session.flush()
        return user.id


def _create_document(
    factory: sessionmaker[Session],
    *,
    owner_id: int,
    record_id: str,
    title: str,
    kind: str,
    status: str | None,
    family: str | None = "training",
    readers: tuple[int, ...] = (),
    quote: str | None = None,
) -> tuple[int, int]:
    with factory.begin() as session:
        document = Document(
            source="shared",
            source_record_id=record_id,
            reference=f"REF-{record_id}",
            family=family,
            language="en",
            status=status,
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
        text = quote or f"Approved filing rule for {record_id}."
        chunk = Chunk(
            document_id=document.id,
            page_number=2,
            chunk_index=0,
            original_text=text,
            normalized_text=text.casefold(),
            embedding_384=[1.0] + [0.0] * 383,
            weak_ocr=False,
        )
        session.add(chunk)
        session.add(
            DocumentPage(
                document_id=document.id,
                page_number=2,
                original_text=text,
                weak_ocr=False,
            )
        )
        session.add_all(
            DocumentACL(
                user_id=reader_id,
                document_id=document.id,
                permission="read",
            )
            for reader_id in readers
        )
        session.flush()
        return document.id, chunk.id


def _auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _create_valid_filing_context(
    factory: sessionmaker[Session],
    *,
    suffix: str = "one",
    include_uneligible_reviewer: bool = False,
) -> dict[str, Any]:
    staff_id = _create_user(factory, f"filing-staff-{suffix}", "staff")
    uneligible_id: int | None = None
    if include_uneligible_reviewer:
        uneligible_id = _create_user(
            factory,
            f"filing-uneligible-reviewer-{suffix}",
            "reviewer",
        )
    reviewer_id = _create_user(
        factory,
        f"filing-reviewer-{suffix}",
        "reviewer",
    )
    readers = (staff_id, reviewer_id)
    report_id, _report_chunk_id = _create_document(
        factory,
        owner_id=staff_id,
        record_id=f"R-{suffix}",
        title=f"Training report {suffix}",
        kind="report",
        status="draft",
        readers=readers,
        quote=f"Report contents {suffix}.",
    )
    guide_id, guide_chunk_id = _create_document(
        factory,
        owner_id=staff_id,
        record_id=f"G-{suffix}",
        title=f"Approved guide {suffix}",
        kind="guide",
        status="approved",
        readers=readers,
        quote=f"Approved guide rule {suffix}.",
    )
    context = {
        "staff_id": staff_id,
        "reviewer_id": reviewer_id,
        "report_id": report_id,
        "guide_id": guide_id,
        "guide_chunk_id": guide_chunk_id,
        "report_record_id": f"R-{suffix}",
        "guide_record_id": f"G-{suffix}",
    }
    if uneligible_id is not None:
        context["uneligible_id"] = uneligible_id
    return context


def _create_preview_directly(
    factory: sessionmaker[Session],
    context: dict[str, Any],
    *,
    status: str = "pending",
    revision: int = 1,
    expires_at: datetime | None = None,
) -> int:
    with factory.begin() as session:
        preview = FilingPreview(
            document_id=context["report_id"],
            proposer_id=context["staff_id"],
            reviewer_id=context["reviewer_id"],
            revision=revision,
            status=status,
            expires_at=expires_at
            or datetime.now(timezone.utc) + timedelta(hours=24),
            category="Training",
            department="Programs",
            owner="Training lead",
            folder="/Programs/Training",
            tags=["report"],
            guide_citation=str(context["guide_chunk_id"]),
        )
        session.add(preview)
        session.flush()
        return preview.id


def _start_filing(
    client: TestClient,
    context: dict[str, Any],
) -> dict[str, Any]:
    response = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_filing_ask_creates_pending_preview_and_assigns_first_eligible_reviewer(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, adapter = filing_api
    context = _create_valid_filing_context(
        factory,
        include_uneligible_reviewer=True,
    )

    response = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )

    assert response.status_code == 200
    body = response.json()
    preview = body["preview"]
    assert body["state"] == "review"
    assert preview["state"] == "pending"
    assert preview["revision"] == 1
    assert preview["reviewer_id"] == context["reviewer_id"]
    assert preview["category"] == "Training"
    assert preview["guide_citation_id"] == "c1"
    assert body["citations"][0]["quote"] == (
        f"Approved guide rule "
        f"{context['report_record_id'].removeprefix('R-')}."
    )
    assert len(adapter.calls) == 1
    report, guide_rules = adapter.calls[0]
    assert report.document_id == context["report_record_id"]
    assert guide_rules[0].chunk_id == context["guide_chunk_id"]
    with factory() as session:
        stored = session.get(FilingPreview, preview["id"])
        original_report = session.get(Document, context["report_id"])
        audit_actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_id == preview["id"],
                    AuditEvent.resource_type == "filing-preview",
                )
            )
        )
    assert stored is not None
    assert stored.status == "pending"
    assert stored.revision == 1
    assert stored.expires_at > datetime.now(timezone.utc).replace(tzinfo=None)
    assert stored.guide_citation == str(context["guide_chunk_id"])
    assert original_report is not None
    assert original_report.title == (
        f"Training report {context['report_record_id'].removeprefix('R-')}"
    )
    assert audit_actions == ["filing-preview-created"]


@pytest.mark.parametrize("report_access", ["missing", "unauthorized"])
def test_filing_ask_hides_missing_and_unauthorized_reports(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
    report_access: str,
) -> None:
    client, factory, adapter = filing_api
    context = _create_valid_filing_context(factory, suffix=f"report-{report_access}")
    report_identifier = context["report_record_id"]
    if report_access == "unauthorized":
        with factory.begin() as session:
            session.query(DocumentACL).filter_by(
                document_id=context["report_id"],
                user_id=context["staff_id"],
            ).delete()
    else:
        report_identifier = "absent-report"

    response = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": report_identifier,
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
    assert adapter.calls == []


@pytest.mark.parametrize("guide_access", ["missing", "unauthorized"])
def test_filing_ask_hides_missing_and_unauthorized_guides(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
    guide_access: str,
) -> None:
    client, factory, adapter = filing_api
    context = _create_valid_filing_context(factory, suffix=f"guide-{guide_access}")
    if guide_access == "missing":
        with factory.begin() as session:
            session.query(Document).filter_by(id=context["guide_id"]).update(
                {"status": "draft"}
            )
    else:
        with factory.begin() as session:
            session.query(DocumentACL).filter_by(
                document_id=context["guide_id"],
                user_id=context["staff_id"],
            ).delete()

    response = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
    assert adapter.calls == []


def test_no_matching_guide_rule_returns_insufficient_without_preview(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, adapter = filing_api
    context = _create_valid_filing_context(factory, suffix="no-rule")
    with factory.begin() as session:
        session.query(Document).filter_by(id=context["guide_id"]).update(
            {"family": "unrelated"}
        )

    response = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )

    assert response.status_code == 200
    assert response.json()["state"] == "insufficient"
    assert response.json()["preview"] is None
    assert adapter.calls == []


def test_adapter_no_match_and_untrusted_guide_id_create_no_preview(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, adapter = filing_api
    context = _create_valid_filing_context(factory, suffix="suggestion")
    adapter.result = None

    no_match = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )
    assert no_match.status_code == 200
    assert no_match.json()["state"] == "insufficient"
    assert no_match.json()["preview"] is None

    adapter.result = {
        "category": "Training",
        "department": "Programs",
        "owner": "Training lead",
        "folder": "/Programs/Training",
        "tags": ["report"],
        "guide_evidence_id": 999999,
    }
    invalid_guide_id = client.post(
        "/api/ask",
        headers=_auth_headers(context["staff_id"]),
        json={
            "task": "filing",
            "document_id": context["report_record_id"],
            "question": "Where should I file this report?",
            "locale": "en",
        },
    )
    assert invalid_guide_id.status_code == 502
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(FilingPreview)) == 0


def test_no_eligible_reviewer_creates_no_preview(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    staff_id = _create_user(factory, "no-reviewer-staff", "staff")
    report_id, _ = _create_document(
        factory,
        owner_id=staff_id,
        record_id="R-NO-REVIEWER",
        title="Report",
        kind="report",
        status="draft",
        readers=(staff_id,),
    )
    guide_id, _guide_chunk = _create_document(
        factory,
        owner_id=staff_id,
        record_id="G-NO-REVIEWER",
        title="Guide",
        kind="guide",
        status="approved",
        readers=(staff_id,),
    )
    response = client.post(
        "/api/ask",
        headers=_auth_headers(staff_id),
        json={
            "task": "filing",
            "document_id": "R-NO-REVIEWER",
            "question": "File this report.",
            "locale": "en",
        },
    )
    assert report_id > 0
    assert guide_id > 0
    assert response.status_code == 200
    assert response.json()["state"] == "review"
    assert response.json()["preview"] is None
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(FilingPreview)) == 0


def test_preview_reads_allow_only_proposer_or_assigned_reviewer_and_recheck_access(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="read")
    body = _start_filing(client, context)
    preview_id = body["preview"]["id"]

    proposer_response = client.get(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["staff_id"]),
    )
    reviewer_response = client.get(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
    )
    other_reviewer = _create_user(factory, "unassigned-reader", "reviewer")
    denied_response = client.get(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(other_reviewer),
    )

    assert proposer_response.status_code == reviewer_response.status_code == 200
    assert proposer_response.json()["citations"][0]["id"] == "c1"
    assert denied_response.status_code == 404
    assert denied_response.json() == {"detail": "Not Found"}

    with factory.begin() as session:
        session.query(DocumentACL).filter_by(
            document_id=context["guide_id"],
            user_id=context["reviewer_id"],
        ).delete()
    revoked = client.get(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
    )
    absent = client.get(
        "/api/previews/999999",
        headers=_auth_headers(context["reviewer_id"]),
    )
    assert revoked.status_code == absent.status_code == 404
    assert revoked.json() == absent.json() == {"detail": "Not Found"}


def test_reviewer_inbox_contains_only_assigned_pending_previews(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    first = _create_valid_filing_context(factory, suffix="inbox-first")
    second = _create_valid_filing_context(factory, suffix="inbox-second")
    first_preview = _create_preview_directly(factory, first)
    _create_preview_directly(factory, second)

    response = client.get(
        "/api/previews?state=pending",
        headers=_auth_headers(first["reviewer_id"]),
    )

    assert response.status_code == 200
    assert [preview["id"] for preview in response.json()] == [first_preview]
    assert response.json()[0]["guide_citation_id"] is None
    assert client.get(
        "/api/previews?state=approved",
        headers=_auth_headers(first["reviewer_id"]),
    ).status_code == 422


def test_reviewer_can_edit_allowed_fields_and_revision_increments(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="edit")
    body = _start_filing(client, context)
    preview_id = body["preview"]["id"]

    response = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "folder": "/Programs/Training/Final", "tags": [" final "]},
    )

    assert response.status_code == 200
    assert response.json()["preview"]["revision"] == 2
    assert response.json()["preview"]["folder"] == "/Programs/Training/Final"
    assert response.json()["preview"]["tags"] == ["final"]
    with factory() as session:
        actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type == "filing-preview",
                    AuditEvent.resource_id == preview_id,
                )
            )
        )
    assert actions == ["filing-preview-created", "filing-preview-edited"]


def test_reviewer_cannot_edit_forbidden_fields_or_stale_revision(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="forbidden-edit")
    preview_id = _start_filing(client, context)["preview"]["id"]

    forbidden = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "reviewer_id": context["staff_id"]},
    )
    stale = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 2, "category": "Changed"},
    )
    traversal = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "folder": "/Programs/../secret"},
    )

    assert forbidden.status_code == 422
    assert stale.status_code == 409
    assert traversal.status_code == 422
    with factory() as session:
        preview = session.get(FilingPreview, preview_id)
    assert preview is not None
    assert preview.revision == 1
    assert preview.reviewer_id == context["reviewer_id"]


@pytest.mark.parametrize("payload", [{"revision": 1}, {"revision": 1, "confirmed": False}])
def test_confirmation_requires_explicit_true(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
    payload: dict[str, Any],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(
        factory,
        suffix=f"confirm-{payload['confirmed'] if 'confirmed' in payload else 'missing'}",
    )
    preview_id = _start_filing(client, context)["preview"]["id"]

    response = client.post(
        f"/api/previews/{preview_id}/confirm",
        headers=_auth_headers(context["reviewer_id"]),
        json=payload,
    )

    assert response.status_code == 422
    with factory() as session:
        assert session.get(FilingPreview, preview_id).status == "pending"


def test_confirmation_is_simulated_audited_and_does_not_change_report(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="confirm")
    preview_id = _start_filing(client, context)["preview"]["id"]
    with factory() as session:
        report_before = session.get(Document, context["report_id"])
        original = (report_before.title, report_before.status, report_before.reference)

    response = client.post(
        f"/api/previews/{preview_id}/confirm",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "confirmed": True},
    )
    repeated = client.post(
        f"/api/previews/{preview_id}/confirm",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "confirmed": True},
    )

    assert response.status_code == 200
    assert response.json()["state"] == "confirmed"
    assert response.json()["simulated"] is True
    assert repeated.status_code == 409
    with factory() as session:
        preview = session.get(FilingPreview, preview_id)
        report_after = session.get(Document, context["report_id"])
        actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type == "filing-preview",
                    AuditEvent.resource_id == preview_id,
                )
            )
        )
    assert preview is not None and preview.status == "approved"
    assert report_after is not None
    assert (
        report_after.title,
        report_after.status,
        report_after.reference,
    ) == original
    assert actions == ["filing-preview-created", "filing-preview-confirmed"]


def test_reject_requires_reason_and_retains_terminal_state_and_audit(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="reject")
    preview_id = _start_filing(client, context)["preview"]["id"]
    headers = _auth_headers(context["reviewer_id"])

    missing_reason = client.post(
        f"/api/previews/{preview_id}/reject",
        headers=headers,
        json={"revision": 1},
    )
    empty_reason = client.post(
        f"/api/previews/{preview_id}/reject",
        headers=headers,
        json={"revision": 1, "reason": "   "},
    )
    response = client.post(
        f"/api/previews/{preview_id}/reject",
        headers=headers,
        json={"revision": 1, "reason": "Wrong destination"},
    )

    assert missing_reason.status_code == empty_reason.status_code == 422
    assert response.status_code == 200
    assert response.json()["preview"]["state"] == "rejected"
    assert response.json()["preview"]["rejection_reason"] == "Wrong destination"
    with factory() as session:
        actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type == "filing-preview",
                    AuditEvent.resource_id == preview_id,
                )
            )
        )
    assert actions == ["filing-preview-created", "filing-preview-rejected"]


def test_proposer_withdrawal_requires_if_match_and_retains_audit(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="withdraw")
    preview_id = _start_filing(client, context)["preview"]["id"]
    url = f"/api/previews/{preview_id}"
    headers = _auth_headers(context["staff_id"])

    missing = client.delete(url, headers=headers)
    stale = client.delete(url, headers={**headers, "If-Match": '"2"'})
    response = client.delete(url, headers={**headers, "If-Match": '"1"'})

    assert missing.status_code == 428
    assert stale.status_code == 409
    assert response.status_code == 200
    assert response.json()["preview"]["state"] == "withdrawn"
    with factory() as session:
        preview = session.get(FilingPreview, preview_id)
        actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type == "filing-preview",
                    AuditEvent.resource_id == preview_id,
                )
            )
        )
    assert preview is not None
    assert preview.status == "withdrawn"
    assert actions == ["filing-preview-created", "filing-preview-withdrawn"]


def test_only_assigned_reviewer_can_transition_preview(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="reviewer-denial")
    preview_id = _start_filing(client, context)["preview"]["id"]
    other_reviewer_id = _create_user(factory, "filing-other-reviewer", "reviewer")

    edit = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(other_reviewer_id),
        json={"revision": 1, "folder": "/Other"},
    )
    confirm = client.post(
        f"/api/previews/{preview_id}/confirm",
        headers=_auth_headers(other_reviewer_id),
        json={"revision": 1, "confirmed": True},
    )
    withdraw = client.delete(
        f"/api/previews/{preview_id}",
        headers={**_auth_headers(context["reviewer_id"]), "If-Match": '"1"'},
    )

    assert edit.status_code == confirm.status_code == withdraw.status_code == 404
    assert edit.json() == confirm.json() == withdraw.json() == {"detail": "Not Found"}


def test_expired_preview_transitions_once_and_returns_conflict(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _ = filing_api
    context = _create_valid_filing_context(factory, suffix="expired")
    preview_id = _start_filing(client, context)["preview"]["id"]
    with factory.begin() as session:
        session.query(FilingPreview).filter_by(id=preview_id).update(
            {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}
        )

    response = client.patch(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "folder": "/New"},
    )
    repeated = client.post(
        f"/api/previews/{preview_id}/confirm",
        headers=_auth_headers(context["reviewer_id"]),
        json={"revision": 1, "confirmed": True},
    )
    read = client.get(
        f"/api/previews/{preview_id}",
        headers=_auth_headers(context["staff_id"]),
    )

    assert response.status_code == repeated.status_code == 409
    assert read.status_code == 200
    assert read.json()["preview"]["state"] == "expired"
    with factory() as session:
        preview = session.get(FilingPreview, preview_id)
        actions = list(
            session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.resource_type == "filing-preview",
                    AuditEvent.resource_id == preview_id,
                )
            )
        )
    assert preview is not None and preview.status == "expired"
    assert actions == ["filing-preview-created", "filing-preview-expired"]


def test_proposer_and_reviewer_inbox_require_authentication(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, _, _ = filing_api

    inbox = client.get("/api/previews?state=pending")
    detail = client.get("/api/previews/1")

    assert inbox.status_code == detail.status_code == 401


def test_reviewer_audit_is_acl_scoped_and_details_are_sanitized(
    filing_api: tuple[TestClient, sessionmaker[Session], StubSuggestionAdapter],
) -> None:
    client, factory, _adapter = filing_api
    staff_id = _create_user(factory, "audit-staff", "staff")
    reviewer_id = _create_user(factory, "audit-reviewer", "reviewer")
    visible_document_id, _ = _create_document(
        factory,
        owner_id=staff_id,
        record_id="AUDIT-VISIBLE",
        title="Visible synthetic document",
        kind="guide",
        status="approved",
        readers=(staff_id, reviewer_id),
    )
    hidden_document_id, _ = _create_document(
        factory,
        owner_id=staff_id,
        record_id="AUDIT-PRIVATE",
        title="Private synthetic document",
        kind="guide",
        status="approved",
        readers=(staff_id,),
    )
    with factory.begin() as session:
        session.add_all(
            [
                AuditEvent(
                    actor_id=staff_id,
                    action="document-ingestion-created",
                    resource_type="document",
                    resource_id=visible_document_id,
                    details={
                        "status": "success",
                        "version": "1",
                        "reviewer_id": reviewer_id,
                    },
                ),
                AuditEvent(
                    actor_id=staff_id,
                    action="document-ingestion-created",
                    resource_type="document",
                    resource_id=hidden_document_id,
                    details={"status": "success"},
                ),
            ]
        )

    denied = client.get(
        "/api/audit",
        headers=_auth_headers(staff_id),
    )
    response = client.get(
        "/api/audit",
        headers=_auth_headers(reviewer_id),
    )

    assert denied.status_code == 403
    assert response.status_code == 200
    assert len(response.json()) == 1
    event = response.json()[0]
    assert event["resource_id"] == visible_document_id
    assert event["actor_username"] == "audit-staff"
    assert event["details"] == {"status": "success", "version": "1"}
    assert event["resource_id"] != hidden_document_id
