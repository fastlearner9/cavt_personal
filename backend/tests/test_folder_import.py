import csv
import json
from pathlib import Path
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont, features
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.engine import make_url
from pydantic import SecretStr

from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.ai.answer_mock import MockAnswerGenerationAdapter
from app import folder_import
from app.auth import document_access_condition
from app.config import Settings, settings
from app.database import get_engine
from app.folder_import import (
    MANIFEST_FIELDS,
    FolderImportProcessor,
    _delete_imported_documents,
    _handle_missing_manifest,
    load_manifest,
)
from app.api.dependencies import get_answer_generation_adapter
from app.api.routes import documents as documents_route
from app import bootstrap
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    FilingPreview,
    RecordLink,
    Role,
    User,
    user_roles,
)
from app.services.ingestion import DocumentIngestionService
from app.services.ingestion_persistence import (
    DocumentIngestionPersistenceService,
)


class FixedPassageEmbedder:
    model_name = "synthetic-test-embedder"

    def embed_passages(self, passages: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _passage in passages]


@pytest.fixture
def import_session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(f"sqlite:///{tmp_path / 'folder-import.sqlite'}")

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
        RecordLink.__table__,
        FilingPreview.__table__,
        DocumentACL.__table__,
        DocumentRoleACL.__table__,
        DocumentPage.__table__,
        Chunk.__table__,
        AuditEvent.__table__,
    ):
        table.create(engine)
    return sessionmaker(bind=engine)


def _write_scan(path: Path) -> None:
    assert features.check("raqm")
    image = Image.new("RGB", (1800, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        52,
        layout_engine=ImageFont.Layout.RAQM,
    )
    draw.text(
        (100, 100),
        "Synthetic vehicle maintenance record.",
        font=font,
        fill="black",
    )
    draw.text(
        (1650, 250),
        "سجل اصطناعي لصيانة المركبات.",
        font=font,
        fill="black",
        direction="rtl",
        language="ar",
    )
    image.save(path, "PDF", resolution=300)


def _manifest_row(
    *,
    record_id: str,
    source: str,
    path: str,
    title: str,
    kind: str = "",
    version: str = "1",
    supersedes: str = "",
    reply_id: str = "",
    reply_required: bool = False,
    due_date: str = "",
    allowed_users: str = "",
    allowed_roles: str = "",
    family: str = "",
    language: str = "",
) -> dict[str, str]:
    return {
        "id": record_id,
        "source": source,
        "path": path,
        "title": title,
        "kind": kind,
        "department": "records",
        "status": "approved",
        "version": version,
        "supersedes": supersedes,
        "date": "2026-06-12",
        "due_date": due_date,
        "reply_id": reply_id,
        "reply_required": "true" if reply_required else "",
        "allowed_users": allowed_users,
        "allowed_roles": allowed_roles,
        "family": family,
        "language": language,
    }


def _write_manifest(root: Path, rows: list[dict[str, str]]) -> None:
    with (root / "manifest.csv").open(
        "w",
        newline="",
        encoding="utf-8",
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def _processor(
    factory: sessionmaker[Session],
    owner_id: int,
) -> FolderImportProcessor:
    adapter = LocalFixtureIngestionAdapter(FixedPassageEmbedder())
    service = DocumentIngestionService(
        adapter=adapter,
        persistence_service=DocumentIngestionPersistenceService(factory),
    )
    return FolderImportProcessor(adapter, service, factory, owner_id)


def _can_read(
    factory: sessionmaker[Session],
    user_id: int,
    document_id: int,
) -> bool:
    with factory() as session:
        return (
            session.scalar(
                select(Document.id).where(
                    Document.id == document_id,
                    document_access_condition(user_id, "read"),
                )
            )
            is not None
        )


def test_imports_six_local_files_with_acl_versions_reply_and_hash_idempotence(
    tmp_path: Path,
    import_session_factory: sessionmaker[Session],
) -> None:
    diwan = tmp_path / "diwan"
    shared = tmp_path / "shared"
    diwan.mkdir()
    shared.mkdir()
    (diwan / "arabic.txt").write_text(
        "نص عربي اصطناعي عن السجلات.",
        encoding="utf-8",
    )
    (diwan / "english.txt").write_text(
        "Synthetic English correspondence text.",
        encoding="utf-8",
    )
    _write_scan(diwan / "scan.pdf")
    from docx import Document as DocxDocument

    docx = DocxDocument()
    docx.add_paragraph("Synthetic restricted reviewer-only text.")
    docx.save(diwan / "restricted.docx")
    (shared / "version-one.txt").write_text(
        "Synthetic first version of a shared procedure.",
        encoding="utf-8",
    )
    (shared / "version-two.txt").write_text(
        "Synthetic second version of a shared procedure.",
        encoding="utf-8",
    )

    with import_session_factory.begin() as session:
        owner = User(username="import-owner", password_hash="unused")
        reader = User(username="import-reader", password_hash="unused")
        staff = User(username="import-staff", password_hash="unused")
        reviewer = User(username="import-reviewer", password_hash="unused")
        staff_role = Role(name="staff")
        reviewer_role = Role(name="reviewer")
        staff.roles.append(staff_role)
        reviewer.roles.append(reviewer_role)
        session.add_all([owner, reader, staff, reviewer])
        session.flush()
        owner_id = owner.id
        reader_id = reader.id
        staff_id = staff.id
        reviewer_id = reviewer.id

    rows = [
        _manifest_row(
            record_id="ROW-EN",
            source="diwan",
            path="diwan/english.txt",
            title="Synthetic English correspondence",
            kind="correspondence",
            reply_id="ROW-AR",
            allowed_roles="staff",
        ),
        _manifest_row(
            record_id="ROW-AR",
            source="diwan",
            path="diwan/arabic.txt",
            title="Synthetic Arabic correspondence",
            allowed_users="import-reader",
        ),
        _manifest_row(
            record_id="ROW-SCAN",
            source="diwan",
            path="diwan/scan.pdf",
            title="Synthetic scanned bilingual record",
            allowed_users="import-reader",
        ),
        _manifest_row(
            record_id="ROW-RESTRICTED",
            source="diwan",
            path="diwan/restricted.docx",
            title="Synthetic restricted record",
            kind="correspondence",
            due_date="2027-01-31",
            reply_required=True,
            allowed_roles="reviewer",
        ),
        _manifest_row(
            record_id="ROW-V2",
            source="shared",
            path="shared/version-two.txt",
            title="Synthetic procedure version two",
            version="2",
            supersedes="ROW-V1",
        ),
        _manifest_row(
            record_id="ROW-V1",
            source="shared",
            path="shared/version-one.txt",
            title="Synthetic procedure version one",
            allowed_users="import-reader",
        ),
    ]
    _write_manifest(tmp_path, rows)
    ordered_rows, errors, unlisted = load_manifest(tmp_path)
    assert errors == []
    assert unlisted == 0
    assert [row.record_id for row in ordered_rows].index("ROW-AR") < [
        row.record_id for row in ordered_rows
    ].index("ROW-EN")
    assert [row.record_id for row in ordered_rows].index("ROW-V1") < [
        row.record_id for row in ordered_rows
    ].index("ROW-V2")

    processor = _processor(import_session_factory, owner_id)
    first = processor.process(ordered_rows, dry_run=False)
    assert first.imported == 6
    assert first.skipped == 0
    assert first.failed == 0
    assert first.rows_without_permissions == 1
    assert first.low_ocr_confidence_pages >= 1

    with import_session_factory() as session:
        documents = {
            document.source_record_id: document
            for document in session.scalars(select(Document))
        }
        assert len(documents) == 6
        assert documents["ROW-V2"].supersedes_document_id == documents["ROW-V1"].id
        assert documents["ROW-EN"].replied_by_id == documents["ROW-AR"].id
        assert documents["ROW-EN"].kind == "correspondence"
        assert documents["ROW-RESTRICTED"].reply_required is True
        assert str(documents["ROW-RESTRICTED"].due_date) == "2027-01-31"
        assert session.scalars(
            select(DocumentACL).where(
                DocumentACL.document_id == documents["ROW-V2"].id
            )
        ).all() == []
        assert session.scalars(
            select(DocumentRoleACL).where(
                DocumentRoleACL.document_id == documents["ROW-V2"].id
            )
        ).all() == []
        scan_page = session.scalar(
            select(DocumentPage).where(
                DocumentPage.document_id == documents["ROW-SCAN"].id
            )
        )
        assert scan_page is not None
        assert scan_page.original_text
        assert scan_page.weak_ocr is True
        assert scan_page.ocr_provider == "tesseract"
        assert scan_page.ocr_confidence is not None
        assert scan_page.ocr_confidence < 0.8

    assert _can_read(
        import_session_factory,
        reader_id,
        documents["ROW-AR"].id,
    )
    assert _can_read(
        import_session_factory,
        staff_id,
        documents["ROW-EN"].id,
    )
    assert _can_read(
        import_session_factory,
        reviewer_id,
        documents["ROW-RESTRICTED"].id,
    )
    assert _can_read(
        import_session_factory,
        reader_id,
        documents["ROW-V1"].id,
    )
    assert not _can_read(
        import_session_factory,
        reader_id,
        documents["ROW-V2"].id,
    )
    assert not _can_read(
        import_session_factory,
        owner_id,
        documents["ROW-V2"].id,
    )

    second = processor.process(ordered_rows, dry_run=False)
    assert second.imported == 0
    assert second.skipped == 6
    assert second.failed == 0
    with import_session_factory() as session:
        assert len(list(session.scalars(select(Document)))) == 6

    (shared / "version-three.txt").write_text(
        "Synthetic third version of a shared procedure.",
        encoding="utf-8",
    )
    updated_rows = [dict(row) for row in rows]
    for row in updated_rows:
        if row["id"] == "ROW-V2":
            row["allowed_roles"] = "staff"
    updated_rows.append(
        _manifest_row(
            record_id="ROW-V3",
            source="shared",
            path="shared/version-three.txt",
            title="Synthetic procedure version three",
            version="3",
            supersedes="ROW-V2",
            allowed_users="import-reader",
        )
    )
    _write_manifest(tmp_path, updated_rows)
    changed_rows, errors, _unlisted = load_manifest(tmp_path)
    assert errors == []
    changed = processor.process(changed_rows, dry_run=False)
    assert changed.imported == 2
    assert changed.skipped == 5
    assert changed.failed == 0

    with import_session_factory() as session:
        updated_documents = {
            document.source_record_id: document
            for document in session.scalars(select(Document))
        }
        assert len(updated_documents) == 7
        assert (
            updated_documents["ROW-V3"].supersedes_document_id
            == updated_documents["ROW-V2"].id
        )
    assert _can_read(
        import_session_factory,
        staff_id,
        updated_documents["ROW-V2"].id,
    )
    assert not _can_read(
        import_session_factory,
        reader_id,
        updated_documents["ROW-V2"].id,
    )

    third = processor.process(changed_rows, dry_run=False)
    assert third.imported == 0
    assert third.skipped == 7
    assert third.failed == 0

    with import_session_factory.begin() as session:
        assert _delete_imported_documents(session) == 7
    with import_session_factory() as session:
        assert session.scalar(select(Document.id)) is None
        assert session.scalar(select(User.id)) is not None


def test_import_reapplies_changed_family_language_metadata_for_same_file(
    tmp_path: Path,
    import_session_factory: sessionmaker[Session],
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "local.txt").write_text(
        "Synthetic metadata update example.",
        encoding="utf-8",
    )
    with import_session_factory.begin() as session:
        owner = User(username="metadata-owner", password_hash="unused")
        session.add(owner)
        session.flush()
        owner_id = owner.id

    row = _manifest_row(
        record_id="META-1",
        source="shared",
        path="shared/local.txt",
        title="Synthetic metadata update",
        family="family-one",
        language="en",
    )
    _write_manifest(tmp_path, [row])
    processor = _processor(import_session_factory, owner_id)
    first_rows, errors, _unlisted = load_manifest(tmp_path)
    assert errors == []
    assert processor.process(first_rows, dry_run=False).imported == 1

    row["family"] = "family-two"
    row["language"] = "ar"
    _write_manifest(tmp_path, [row])
    changed_rows, errors, _unlisted = load_manifest(tmp_path)
    assert errors == []
    changed = processor.process(changed_rows, dry_run=False)
    assert changed.imported == 1
    assert changed.skipped == 0
    assert changed.failed == 0
    with import_session_factory() as session:
        document = session.scalar(select(Document))
        assert document is not None
        assert document.family == "family-two"
        assert document.language == "ar"


def test_dry_run_extracts_without_persisting(
    tmp_path: Path,
    import_session_factory: sessionmaker[Session],
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    path = shared / "local.txt"
    path.write_text("Synthetic dry-run document.", encoding="utf-8")
    _write_manifest(
        tmp_path,
        [
            _manifest_row(
                record_id="DRY-1",
                source="shared",
                path="shared/local.txt",
                title="Synthetic dry-run record",
            )
        ],
    )
    rows, errors, _unlisted = load_manifest(tmp_path)
    assert errors == []

    processor = FolderImportProcessor(
        LocalFixtureIngestionAdapter(FixedPassageEmbedder()),
        ingestion_service=None,
        session_factory=None,
        owner_id=None,
    )
    report = processor.process(rows, dry_run=True)

    assert report.imported == 0
    assert report.would_import == 1
    assert report.failed == 0
    with import_session_factory() as session:
        assert session.scalar(select(Document.id)) is None


def test_import_cli_dry_run_reports_without_database_access(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "local.txt").write_text(
        "Synthetic command-line dry-run.",
        encoding="utf-8",
    )
    _write_manifest(
        tmp_path,
        [
            _manifest_row(
                record_id="CLI-DRY-1",
                source="shared",
                path="shared/local.txt",
                title="Synthetic CLI dry-run",
            )
        ],
    )
    monkeypatch.setattr(settings, "cavt_dataset", "imported")
    monkeypatch.setattr(
        folder_import,
        "MultilingualE5QueryEmbeddingAdapter",
        FixedPassageEmbedder,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["folder-import", str(tmp_path), "--dry-run"],
    )

    assert folder_import.main() == 0

    report = json.loads(capsys.readouterr().out)
    assert report["would_import"] == 1
    assert report["imported"] == 0
    assert report["failed"] == 0


def test_manifest_path_escape_is_rejected(
    tmp_path: Path,
) -> None:
    root = tmp_path / "incoming"
    shared = root / "shared"
    shared.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("Synthetic external-path sentinel.", encoding="utf-8")
    (shared / "escape.txt").symlink_to(outside)
    _write_manifest(
        root,
        [
            _manifest_row(
                record_id="PATH-1",
                source="shared",
                path="shared/escape.txt",
                title="Synthetic path test",
            )
        ],
    )

    rows, errors, _unlisted = load_manifest(root.resolve())
    assert rows == []
    assert len(errors) == 1
    assert "outside the input folder" in errors[0]


def test_missing_manifest_dry_run_writes_nothing_and_normal_run_makes_draft(
    tmp_path: Path,
) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "item.txt").write_text(
        "Synthetic draft fixture.",
        encoding="utf-8",
    )

    dry_report = _handle_missing_manifest(tmp_path, dry_run=True)
    assert dry_report.skipped == 1
    assert not (tmp_path / "manifest.draft.csv").exists()

    report = _handle_missing_manifest(tmp_path, dry_run=False)
    assert report.imported == 0
    assert report.skipped == 1
    assert report.failed == 0
    with (tmp_path / "manifest.draft.csv").open(
        newline="",
        encoding="utf-8",
    ) as stream:
        draft = next(csv.DictReader(stream))
    assert draft["path"] == "shared/item.txt"
    assert draft["allowed_users"] == ""
    assert draft["allowed_roles"] == ""


def test_import_dataset_uses_a_separate_database_url() -> None:
    configured = Settings(
        _env_file=None,
        cavt_dataset="imported",
        database_url=SecretStr(
            "postgresql://local:unused@127.0.0.1:5433/cavt_test"
        ),
        imported_database_url=SecretStr(""),
    )

    active_url = configured.active_database_url

    assert active_url is not None
    assert make_url(active_url.get_secret_value()).database == "cavt_test_imported"


def test_import_dataset_rejects_remote_database_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "cavt_dataset", "imported")
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr("postgresql://local:unused@database.example/cavt_test"),
    )
    monkeypatch.setattr(settings, "imported_database_url", None)
    get_engine.cache_clear()
    try:
        with pytest.raises(ValueError, match="local PostgreSQL"):
            get_engine()
    finally:
        get_engine.cache_clear()


def test_imported_dataset_forces_local_answers_and_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "cavt_dataset", "imported")
    monkeypatch.setattr(
        settings,
        "imported_data_external_processing_approved",
        False,
    )
    monkeypatch.setattr(settings, "gemini_enabled", True)
    monkeypatch.setattr(settings, "answer_mode", "gemini")
    assert isinstance(
        get_answer_generation_adapter(),
        MockAnswerGenerationAdapter,
    )

    monkeypatch.setattr(settings, "ocr_provider", "azure")
    monkeypatch.setattr(
        documents_route,
        "get_session_factory",
        lambda: None,
    )
    ingestion_service = documents_route.get_local_upload_ingestion_service()
    assert ingestion_service._adapter._ocr_provider == "tesseract"

    monkeypatch.setenv("BOOTSTRAP_SYNTHETIC_DATA", "true")
    assert bootstrap.run() == {
        "synthetic_seeded": False,
        "reason": "imported dataset is active",
    }
