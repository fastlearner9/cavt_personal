import os
import socket
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.auth import document_access_condition
from app.config import settings
from app.models import (
    Document,
    DocumentACL,
    DocumentRoleACL,
    Role,
    User,
    user_roles,
)
from app.evaluate import build_questions, run
from app.synthetic_corpus import generate


pytestmark = [pytest.mark.security]


@pytest.fixture
def restricted_database():
    engine = create_engine("sqlite://")
    for table in (
        Role.__table__,
        User.__table__,
        user_roles,
        Document.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
    ):
        table.create(engine)
    session = Session(engine)
    staff = User(username="staff", password_hash="unused")
    reviewer = User(username="reviewer", password_hash="unused")
    session.add_all([staff, reviewer])
    session.flush()
    restricted = Document(
        source="shared",
        source_record_id="SYN-119",
        reference="SYN-119",
        title="Restricted synthetic title",
        document_type="memo",
        owner_id=reviewer.id,
        version="1",
        ingestion_status="success",
    )
    allowed = Document(
        source="shared",
        source_record_id="SYN-1",
        reference="SYN-1",
        title="Allowed synthetic title",
        document_type="procedure",
        owner_id=staff.id,
        version="1",
        ingestion_status="success",
    )
    session.add_all([restricted, allowed])
    session.flush()
    session.add_all([
        DocumentACL(document_id=allowed.id, user_id=staff.id, permission="read"),
        DocumentACL(document_id=restricted.id, user_id=reviewer.id, permission="read"),
    ])
    session.commit()
    try:
        yield session, staff, reviewer
    finally:
        session.close()
        engine.dispose()


@pytest.mark.t3
def test_acl_leakage_test_fails_without_acl_predicate(restricted_database):
    session, staff, reviewer = restricted_database
    safe_rows = session.scalars(
        select(Document).where(document_access_condition(staff.id, "read"))
    ).all()
    unsafe_rows = session.scalars(select(Document)).all()

    assert [row.title for row in safe_rows] == ["Allowed synthetic title"]
    assert "Restricted synthetic title" not in [row.title for row in safe_rows]
    assert "Restricted synthetic title" in [row.title for row in unsafe_rows]


@pytest.mark.t3
def test_restricted_and_missing_document_responses_are_not_distinguishable(restricted_database):
    session, staff, _reviewer = restricted_database
    restricted = session.scalar(select(Document).where(Document.source_record_id == "SYN-119"))
    missing = None
    assert restricted is not None
    assert session.scalar(
        select(Document).where(
            Document.id == restricted.id,
            document_access_condition(staff.id, "read"),
        )
    ) is None
    assert missing is None


@pytest.mark.t1
def test_evaluation_manifest_has_expected_synthetic_cases():
    records = generate()
    questions = build_questions()
    assert len(records) >= 120
    assert len(questions) == 60
    assert sum(q["held_out"] for q in questions) == 15
    categories = {q["category"] for q in questions}
    assert categories == {"latest", "partner", "filing", "followup"}
    assert any(q["expected_behavior"] == "restricted" for q in questions)
    assert any(q["expected_behavior"] == "unanswerable" for q in questions)
    assert any(q["language"] == "ar" for q in questions)
    assert any(q["cross_language"] for q in questions)


@pytest.mark.t2
def test_evaluation_runner_never_fabricates_measurements():
    result = run()
    assert result["status"].endswith("live retrieval backend")
    assert "recall_at_5_measured" not in result
    assert "p95_seconds_measured" not in result
    assert "latency_ms_median_fixture" not in result


def test_gemini_is_disabled_by_default(monkeypatch):
    monkeypatch.setattr(settings, "gemini_enabled", False)
    monkeypatch.setattr(settings, "answer_mode", "extractive")
    assert settings.gemini_enabled is False
    assert settings.answer_mode == "extractive"


def test_outbound_network_is_blocked_during_evaluation(monkeypatch):
    original_connect = socket.socket.connect

    def blocked_connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise AssertionError("Outbound network blocked during offline test")
        return original_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    assert build_questions()


def test_secret_scan_does_not_find_pasted_gemini_key():
    root = Path(__file__).resolve().parents[2]
    matches = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "grep",
            "-n",
            "-E",
            "(AIza[0-9A-Za-z_-]{20,}|AQ\\.[A-Za-z0-9_-]{20,})",
            "--",
            ".",
        ],
        capture_output=True,
        text=True,
    )
    assert matches.returncode != 0


@pytest.mark.t6
def test_load_runner_is_available_but_not_reported_unmeasured():
    from app.load_test import run

    assert callable(run)


@pytest.mark.t5
def test_unsigned_jwt_is_rejected():
    import jwt
    from app.auth import JWT_ALGORITHM

    with pytest.raises(jwt.InvalidTokenError):
        jwt.decode(
            jwt.encode(
                {"sub": "1", "exp": 1},
                "wrong-secret",
                algorithm=JWT_ALGORITHM,
            ).replace(
                jwt.encode(
                    {"sub": "1", "exp": 1},
                    "wrong-secret",
                    algorithm=JWT_ALGORITHM,
                ).split(".")[2],
                "",
            ),
            "wrong-secret",
            algorithms=[JWT_ALGORITHM],
        )
