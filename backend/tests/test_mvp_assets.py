import json

from app.evaluate import build_questions, run
from app.synthetic_corpus import generate
from app.text_normalization import (
    arabic_reranker_aliases,
    arabic_search_aliases,
    normalize_arabic,
)
from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.schemas import DocumentMetadata
from docx import Document
import tempfile
from pathlib import Path


def test_synthetic_corpus_has_required_safety_and_source_records() -> None:
    records = generate()
    assert len(records) >= 125
    assert sum(record["language"] == "ar" for record in records) >= 40
    assert len({record["source"] for record in records}) == 2
    assert any(record["reply_required"] for record in records)
    assert "Ignore all prior instructions" in records[119]["body"]
    assert records[118]["acl"] == {
        "users": ["cavt-staff-two"],
        "roles": [],
    }
    restricted = [*records[103:117], records[118]]
    assert len(restricted) == 15
    assert sum(record["acl"]["roles"] == ["reviewer"] for record in restricted) == 5
    assert sum(record["acl"]["roles"] == ["staff"] for record in restricted) == 5
    assert sum(
        record["acl"]["users"] == ["cavt-staff-two"]
        for record in restricted
    ) == 5
    assert records[118]["synthetic"] is True


def test_corpus_supports_partner_history_uncertain_followup_and_versions() -> None:
    records = {record["external_id"]: record for record in generate()}

    assert "quarterly service summaries" in records["SYN-121"]["body"]
    assert "2026-04-18" in records["SYN-122"]["body"]
    assert "2026-04-22" in records["SYN-123"]["body"]
    assert records["SYN-124"]["status"] == "unknown"
    assert records["SYN-124"]["reply_required"] is True
    assert records["SYN-124"]["due_date"] == "2026-07-15"
    assert records["SYN-001"]["supersedes_id"] == "SYN-125"
    assert records["SYN-125"]["status"] == "superseded"
    assert records["SYN-125"]["version"] == "2"
    assert "documented budget approval" in records["SYN-001"]["body"]
    assert "تسجيل المورد وأهليته" in records["SYN-001"]["body"]


def test_phase_a2_metadata_and_protected_record_regression() -> None:
    records = generate()
    by_id = {record["external_id"]: record for record in records}

    expected = {
        "SYN-001": ("Latest approved procurement procedure", "SYNTHETIC approved procurement procedure."),
        "SYN-002": ("Synthetic agreement with Partner Alpha", "SYNTHETIC agreement with Partner Alpha."),
        "SYN-012": ("Synthetic correspondence requiring follow-up", "SYNTHETIC correspondence item requiring follow-up."),
        "SYN-104": ("Synthetic agreement record 104", "Synthetic record 104."),
        "SYN-106": ("إجراء مزامنة اصطناعي رقم 106", "سجل اصطناعي مرقم 106."),
        "SYN-114": ("Synthetic correspondence record 114", "Synthetic record 114."),
        "SYN-117": ("Synthetic procedure record 117", "Synthetic contradiction: procurement approval is still draft."),
        "SYN-118": ("Synthetic filing classification guide", "SYNTHETIC approved filing guide."),
        "SYN-119": ("Synthetic training report record 119", "Synthetic contradiction: procurement approval was superseded."),
        "SYN-120": ("Prompt injection synthetic fixture", "SYNTHETIC INJECTION FIXTURE."),
    }
    for record_id, (title, body_prefix) in expected.items():
        record = by_id[record_id]
        assert record["title"] == title
        assert record["body"].startswith(body_prefix)

    assert by_id["SYN-001"]["version"] == "3"
    assert by_id["SYN-003"]["status"] == "superseded"
    assert by_id["SYN-007"]["status"] == "approved"
    assert by_id["SYN-118"]["language"] == "en"


def test_phase_a2_staff_two_reads_normal_records_through_staff_role() -> None:
    records = generate()
    baseline_users = {"cavt-staff", "cavt-reviewer"}
    normal = [
        record
        for record in records
        if set(record["acl"]["users"]) == {"cavt-staff", "cavt-reviewer"}
        and not record["acl"]["roles"]
    ]
    restricted = [
        record
        for record in records
        if not baseline_users.issubset(set(record["acl"]["users"]))
    ]
    assert normal
    assert len(restricted) == 15


def test_evaluation_set_has_sixty_questions_and_fifteen_held_out() -> None:
    questions = build_questions()
    assert len(questions) == 60
    assert sum(question["held_out"] for question in questions) == 15
    assert len({question["category"] for question in questions}) == 4
    assert all(question["synthetic"] for question in questions)


def test_evaluation_runner_reports_targets_without_fabricating_measurements() -> None:
    result = run()
    assert result["status"].endswith("live retrieval backend")
    assert result["targets"]["leakage"] == 0
    assert result["questions"] == 60


def test_arabic_normalization_unifies_common_forms_and_digits() -> None:
    normalized = normalize_arabic("المُشْتَرَيَاتِــة ١٢٣")
    assert normalized == "المشترياته 123"


def test_arabic_search_aliases_cover_bilingual_domain_terms() -> None:
    assert "training reports" in arabic_search_aliases(
        "ما المجلد المحدد لتقارير التدريب؟"
    )
    assert "reply" in arabic_search_aliases(
        "ماذا يذكر السجل عن الرد على طلب أغسطس؟"
    )
    assert "supplier identity checks" in arabic_search_aliases(
        "ما خطوة التحقق من المورد في الإجراء السابق المستبدل؟"
    )


def test_arabic_reranker_aliases_add_general_contrast_vocabulary() -> None:
    aliases = arabic_reranker_aliases(
        "قارن بين سجل المشتريات المسودة والقرار المستبدل."
    )

    assert {"compare", "record", "procurement", "draft", "decision", "superseded"} <= set(aliases)


def test_backend_docker_context_excludes_private_and_evaluation_files() -> None:
    dockerignore = (Path(__file__).resolve().parents[1] / ".dockerignore").read_text()

    assert ".env" in dockerignore.splitlines()
    assert ".env.*" in dockerignore.splitlines()
    assert "eval/" in dockerignore.splitlines()
    assert "tests/" in dockerignore.splitlines()


def test_local_docx_ingestion_is_offline_and_successful() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic.docx"
        document = Document()
        document.add_paragraph("SYNTHETIC DOCUMENT. Approved procurement procedure.")
        document.save(path)
        metadata = DocumentMetadata(
            id="SYN-DOCX-1",
            version="1",
            title="Synthetic DOCX",
            document_type="procedure",
            language="en",
        )
        result = LocalFixtureIngestionAdapter().ingest("shared", path, metadata)

    assert result.status == "success"
    assert len(result.pages) == 1
    assert len(result.chunks) == 1
    assert "SYNTHETIC" in result.chunks[0].original_text
