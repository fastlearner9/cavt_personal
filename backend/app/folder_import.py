import argparse
import csv
import hashlib
import heapq
import json
import os
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path, PurePath

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from pydantic import ValidationError
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.ai.ingestion import AIIngestionError
from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.config import BACKEND_DIR, settings
from app.database import get_engine, get_session_factory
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
)
from app.schemas import DocumentIngestionRequest, DocumentMetadata
from app.services.ingestion import (
    DocumentIngestionService,
    DocumentIngestionServiceError,
)
from app.services.ingestion_persistence import (
    DocumentIngestionPersistenceError,
    DocumentIngestionPersistenceService,
)


MANIFEST_FIELDS = (
    "id",
    "source",
    "path",
    "title",
    "kind",
    "department",
    "status",
    "version",
    "supersedes",
    "date",
    "due_date",
    "reply_id",
    "reply_required",
    "allowed_users",
    "allowed_roles",
    "family",
    "language",
)
SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt"}
MAX_FILE_BYTES = 25 * 1024 * 1024
OCR_CONFIDENCE_THRESHOLD = 0.8


@dataclass(frozen=True)
class ManifestRow:
    line: int
    record_id: str
    source: str
    path: Path
    title: str
    kind: str | None
    department: str | None
    status: str
    version: str
    supersedes: str | None
    date: date | None
    due_date: date | None
    reply_id: str | None
    reply_required: bool
    allowed_users: tuple[str, ...]
    allowed_roles: tuple[str, ...]
    family: str | None
    language: str | None


@dataclass
class ImportReport:
    imported: int = 0
    would_import: int = 0
    skipped: int = 0
    failed: int = 0
    low_ocr_confidence_pages: int = 0
    rows_without_permissions: int = 0
    issues: list[str] = field(default_factory=list)


def _parse_date(value: str, field_name: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must use YYYY-MM-DD.") from exc


def _parse_acl_list(value: str, field_name: str) -> tuple[str, ...]:
    if not value:
        return ()
    if "," in value:
        raise ValueError(f"{field_name} must use semicolon-separated names.")
    names = tuple(name.strip() for name in value.split(";"))
    if any(not name for name in names) or len(names) != len(set(names)):
        raise ValueError(f"{field_name} contains an empty or duplicate name.")
    return names


def _resolve_manifest_path(root: Path, value: str) -> Path:
    relative_path = Path(value)
    if (
        relative_path.is_absolute()
        or "\\" in value
        or ".." in PurePath(value).parts
    ):
        raise ValueError("path must be relative and stay inside the input folder.")
    try:
        resolved = (root / relative_path).resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise ValueError("path is missing or outside the input folder.") from exc
    if not resolved.is_file():
        raise ValueError("path must refer to a regular file.")
    if resolved.suffix.casefold() not in SUPPORTED_SUFFIXES:
        raise ValueError("only PDF, DOCX, and TXT files are supported.")
    if resolved.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("file exceeds the 25 MiB import limit.")
    return resolved


def discover_supported_files(root: Path) -> list[Path]:
    files = []
    for candidate in root.rglob("*"):
        if (
            not candidate.is_file()
            or candidate.suffix.casefold() not in SUPPORTED_SUFFIXES
        ):
            continue
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError):
            continue
        files.append(resolved)
    return sorted(set(files))


def write_manifest_draft(root: Path, files: list[Path]) -> Path:
    destination = root / "manifest.draft.csv"
    with destination.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        for path in files:
            relative_path = path.relative_to(root).as_posix()
            first_directory = Path(relative_path).parts[0]
            writer.writerow(
                {
                    "source": (
                        first_directory
                        if first_directory in {"diwan", "shared"}
                        else ""
                    ),
                    "path": relative_path,
                }
            )
    return destination


def _dependency_order(rows: list[ManifestRow]) -> list[ManifestRow]:
    by_identity = {(row.source, row.record_id): row for row in rows}
    dependencies: dict[tuple[str, str], set[tuple[str, str]]] = defaultdict(set)
    dependents: dict[tuple[str, str], set[tuple[str, str]]] = defaultdict(set)
    for row in rows:
        identity = (row.source, row.record_id)
        for target_id in (row.supersedes, row.reply_id):
            target = (row.source, target_id or "")
            if target in by_identity:
                dependencies[identity].add(target)
                dependents[target].add(identity)

    ready = [
        (row.line, identity)
        for identity, row in by_identity.items()
        if not dependencies[identity]
    ]
    heapq.heapify(ready)
    ordered = []
    while ready:
        _line, identity = heapq.heappop(ready)
        ordered.append(by_identity[identity])
        for dependent in dependents[identity]:
            dependencies[dependent].discard(identity)
            if not dependencies[dependent]:
                heapq.heappush(
                    ready,
                    (by_identity[dependent].line, dependent),
                )
    if len(ordered) != len(rows):
        raise ValueError("manifest contains a cyclic version or reply relationship.")
    return ordered


def load_manifest(root: Path) -> tuple[list[ManifestRow], list[str], int]:
    errors: list[str] = []
    rows: list[ManifestRow] = []
    seen_ids: set[tuple[str, str]] = set()
    seen_paths: set[Path] = set()
    try:
        stream = (root / "manifest.csv").open(
            newline="",
            encoding="utf-8-sig",
        )
    except OSError as exc:
        return [], [f"manifest could not be opened ({type(exc).__name__})."], 0

    with stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        legacy_fields = set(MANIFEST_FIELDS) - {
            "kind",
            "reply_required",
            "family",
            "language",
        }
        family_language_optional_fields = set(MANIFEST_FIELDS) - {
            "family",
            "language",
        }
        if (
            len(headers) != len(set(headers))
            or frozenset(headers)
            not in {
                frozenset(MANIFEST_FIELDS),
                frozenset(family_language_optional_fields),
                frozenset(legacy_fields),
            }
        ):
            return [], ["manifest columns do not match the required schema."], 0

        for raw in reader:
            line = reader.line_num
            if not raw or all(not (value or "").strip() for value in raw.values()):
                continue
            if None in raw:
                errors.append(f"manifest row {line}: too many columns.")
                continue
            values = {
                key: (raw.get(key) or "").strip()
                for key in MANIFEST_FIELDS
            }
            try:
                reply_required_value = values["reply_required"].casefold()
                if reply_required_value not in {"", "true", "false"}:
                    raise ValueError("reply_required must be true or false.")
                required = ("id", "source", "path", "title", "status", "version")
                if any(not values[key] for key in required):
                    raise ValueError("a required field is empty.")
                source = values["source"].casefold()
                if source not in {"diwan", "shared"}:
                    raise ValueError("source must be diwan or shared.")
                path = _resolve_manifest_path(root, values["path"])
                identity = (source, values["id"])
                if identity in seen_ids:
                    raise ValueError("source and id must be unique in the manifest.")
                if path in seen_paths:
                    raise ValueError("a file path may appear only once.")
                row = ManifestRow(
                    line=line,
                    record_id=values["id"],
                    source=source,
                    path=path,
                    title=values["title"],
                    kind=values["kind"] or None,
                    department=values["department"] or None,
                    status=values["status"],
                    version=values["version"],
                    supersedes=values["supersedes"] or None,
                    date=_parse_date(values["date"], "date"),
                    due_date=_parse_date(values["due_date"], "due_date"),
                    reply_id=values["reply_id"] or None,
                    reply_required=reply_required_value == "true",
                    family=values["family"] or None,
                    language=values["language"] or None,
                    allowed_users=_parse_acl_list(
                        values["allowed_users"],
                        "allowed_users",
                    ),
                    allowed_roles=_parse_acl_list(
                        values["allowed_roles"],
                        "allowed_roles",
                    ),
                )
            except (OSError, ValueError) as exc:
                errors.append(f"manifest row {line}: {exc}")
                continue
            seen_ids.add(identity)
            seen_paths.add(path)
            rows.append(row)

    listed_paths = {row.path for row in rows}
    unlisted_files = sum(
        path not in listed_paths for path in discover_supported_files(root)
    )
    return _dependency_order(rows), errors, unlisted_files


def _content_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _request_for(row: ManifestRow, content_hash: str) -> DocumentIngestionRequest:
    return DocumentIngestionRequest(
        id=row.record_id,
        version=row.version,
        title=row.title,
        document_type=(
            row.kind or row.path.suffix.lstrip(".").casefold()
        ),
        source=row.source,
        file_ref="folder-import",
        department=row.department,
        status=row.status,
        date=row.date,
        supersedes=row.supersedes,
        due_date=row.due_date,
        reply_id=row.reply_id,
        reply_required=row.reply_required,
        family=row.family,
        language=row.language,
        content_hash=content_hash,
    )


class FolderImportProcessor:
    def __init__(
        self,
        adapter: LocalFixtureIngestionAdapter,
        ingestion_service: DocumentIngestionService | None,
        session_factory: sessionmaker[Session] | None,
        owner_id: int | None,
    ) -> None:
        self._adapter = adapter
        self._ingestion_service = ingestion_service
        self._session_factory = session_factory
        self._owner_id = owner_id

    def process(
        self,
        rows: list[ManifestRow],
        *,
        dry_run: bool,
        skipped: int = 0,
        issues: list[str] | None = None,
    ) -> ImportReport:
        report = ImportReport(
            skipped=skipped,
            failed=len(issues or []),
            rows_without_permissions=sum(
                not row.allowed_users and not row.allowed_roles
                for row in rows
            ),
            issues=list(issues or []),
        )
        for row in rows:
            try:
                content_hash = _content_hash(row.path)
                request = _request_for(row, content_hash)
                if dry_run:
                    metadata = DocumentMetadata.model_validate(
                        request.model_dump(exclude={"source", "file_ref"})
                    )
                    result = self._adapter.ingest(
                        row.source,
                        row.path,
                        metadata,
                    )
                    if result.status == "failed":
                        raise ValueError("local extraction returned a failed result.")
                    report.would_import += 1
                    report.low_ocr_confidence_pages += sum(
                        page.ocr_confidence is not None
                        and page.ocr_confidence < OCR_CONFIDENCE_THRESHOLD
                        for page in result.pages
                    )
                    continue

                if self._session_factory is None:
                    raise RuntimeError("The import database is not initialized.")
                user_ids, role_ids = self._resolve_permissions(
                    row,
                    self._session_factory,
                )
                duplicate = self._existing_duplicate(
                    row,
                    content_hash,
                    user_ids,
                    role_ids,
                    self._session_factory,
                )
                if duplicate == "same":
                    report.skipped += 1
                    continue
                if duplicate == "conflict":
                    raise ValueError(
                        "source, id, and version already exist with different content."
                    )
                if self._ingestion_service is None or self._owner_id is None:
                    raise RuntimeError("The import database is not initialized.")

                response = self._ingestion_service.ingest_path(
                    request,
                    row.path,
                    owner_id=self._owner_id,
                    allowed_user_ids=user_ids,
                    allowed_role_ids=role_ids,
                )
                report.imported += 1
                report.low_ocr_confidence_pages += self._low_confidence_pages(
                    response.document_id,
                    self._session_factory,
                )
            except (
                AIIngestionError,
                DocumentIngestionPersistenceError,
                DocumentIngestionServiceError,
                OSError,
                SQLAlchemyError,
                ValidationError,
                ValueError,
                RuntimeError,
            ) as exc:
                report.failed += 1
                detail = (
                    str(exc)
                    if isinstance(
                        exc,
                        (
                            AIIngestionError,
                            DocumentIngestionServiceError,
                            ValueError,
                        ),
                    )
                    else type(exc).__name__
                )
                report.issues.append(f"manifest row {row.line}: {detail}")
        return report

    @staticmethod
    def _existing_duplicate(
        row: ManifestRow,
        content_hash: str,
        allowed_user_ids: list[int],
        allowed_role_ids: list[int],
        session_factory: sessionmaker[Session],
    ) -> str | None:
        with session_factory() as session:
            existing = session.scalar(
                select(Document).where(
                    Document.source == row.source,
                    Document.source_record_id == row.record_id,
                    Document.version == row.version,
                )
            )
            if existing is not None:
                if existing.content_hash != content_hash:
                    return "conflict"
                expected_kind = (
                    row.kind or row.path.suffix.lstrip(".").casefold()
                )
                supersedes_record_id = (
                    session.scalar(
                        select(Document.source_record_id).where(
                            Document.id == existing.supersedes_document_id
                        )
                    )
                    if existing.supersedes_document_id is not None
                    else None
                )
                reply_record_id = (
                    session.scalar(
                        select(Document.source_record_id).where(
                            Document.id == existing.replied_by_id
                        )
                    )
                    if existing.replied_by_id is not None
                    else None
                )
                metadata_matches = (
                    existing.title == row.title
                    and existing.kind == expected_kind
                    and existing.department == row.department
                    and existing.status == row.status
                    and existing.date == row.date
                    and existing.due_date == row.due_date
                    and existing.family == row.family
                    and existing.language == row.language
                    and existing.reply_required == row.reply_required
                    and supersedes_record_id == row.supersedes
                    and reply_record_id == row.reply_id
                )
                existing_user_acls = set(
                    session.execute(
                        select(
                            DocumentACL.user_id,
                            DocumentACL.permission,
                        ).where(DocumentACL.document_id == existing.id)
                    )
                )
                existing_role_acls = set(
                    session.execute(
                        select(
                            DocumentRoleACL.role_id,
                            DocumentRoleACL.permission,
                        ).where(
                            DocumentRoleACL.document_id == existing.id
                        )
                    )
                )
                expected_user_acls = {
                    (user_id, "read") for user_id in allowed_user_ids
                }
                expected_role_acls = {
                    (role_id, "read") for role_id in allowed_role_ids
                }
                return (
                    "same"
                    if metadata_matches
                    and existing_user_acls == expected_user_acls
                    and existing_role_acls == expected_role_acls
                    else None
                )
            matching_hash = session.scalar(
                select(Document.id).where(Document.content_hash == content_hash)
            )
            return "same" if matching_hash is not None else None

    @staticmethod
    def _resolve_permissions(
        row: ManifestRow,
        session_factory: sessionmaker[Session],
    ) -> tuple[list[int], list[int]]:
        with session_factory() as session:
            user_ids = {
                user.username: user.id
                for user in session.scalars(
                    select(User).where(User.username.in_(row.allowed_users))
                )
            }
            role_ids = {
                role.name: role.id
                for role in session.scalars(
                    select(Role).where(Role.name.in_(row.allowed_roles))
                )
            }
        if set(user_ids) != set(row.allowed_users):
            raise ValueError("allowed_users names an unknown account.")
        if set(role_ids) != set(row.allowed_roles):
            raise ValueError("allowed_roles names an unknown role.")
        return list(user_ids.values()), list(role_ids.values())

    @staticmethod
    def _low_confidence_pages(
        document_id: int,
        session_factory: sessionmaker[Session],
    ) -> int:
        with session_factory() as session:
            pages = session.scalars(
                select(DocumentPage).where(
                    DocumentPage.document_id == document_id,
                    DocumentPage.ocr_provider == "tesseract",
                )
            )
            return sum(
                page.ocr_confidence is not None
                and page.ocr_confidence < OCR_CONFIDENCE_THRESHOLD
                for page in pages
            )


def _source_engine() -> Engine:
    if settings.database_url is None:
        raise RuntimeError("DATABASE_URL is required.")
    url = make_url(settings.database_url.get_secret_value())
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if (
        url.drivername != "postgresql+psycopg"
        or (url.host or "").casefold()
        not in {"localhost", "127.0.0.1", "::1", "postgres"}
    ):
        raise ValueError("Folder imports require a local PostgreSQL database.")
    if "sslmode" not in url.query:
        url = url.set(query={**url.query, "sslmode": "disable"})
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def _copy_authentication_accounts(
    source_engine: Engine,
    target_engine: Engine,
) -> None:
    with Session(source_engine) as source_session:
        source_roles = source_session.scalars(select(Role)).all()
        source_users = source_session.scalars(
            select(User).options(selectinload(User.roles))
        ).all()
        with Session(target_engine) as target_session, target_session.begin():
            roles_by_name: dict[str, Role] = {}
            for source_role in source_roles:
                target_role = target_session.scalar(
                    select(Role).where(Role.name == source_role.name)
                )
                if target_role is None:
                    target_role = Role(
                        name=source_role.name,
                        description=source_role.description,
                    )
                    target_session.add(target_role)
                else:
                    target_role.description = source_role.description
                roles_by_name[source_role.name] = target_role
            target_session.flush()

            for source_user in source_users:
                target_user = target_session.scalar(
                    select(User).where(User.username == source_user.username)
                )
                if target_user is None:
                    target_user = User(
                        username=source_user.username,
                        password_hash=source_user.password_hash,
                        full_name=source_user.full_name,
                        is_active=source_user.is_active,
                    )
                    target_session.add(target_user)
                else:
                    target_user.password_hash = source_user.password_hash
                    target_user.full_name = source_user.full_name
                    target_user.is_active = source_user.is_active
                target_user.roles = [
                    roles_by_name[role.name]
                    for role in source_user.roles
                ]


def _prepare_import_database() -> tuple[Engine, sessionmaker[Session], int]:
    if settings.cavt_dataset != "imported":
        raise RuntimeError("Set CAVT_DATASET=imported before importing.")
    if settings.demo_mode:
        raise RuntimeError("Folder imports require the PostgreSQL dataset.")
    target_engine = get_engine()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    source_engine = _source_engine()
    try:
        _copy_authentication_accounts(source_engine, target_engine)
    finally:
        source_engine.dispose()
    with Session(target_engine) as session:
        owner_id = session.scalar(select(User.id).order_by(User.id).limit(1))
    if owner_id is None:
        raise RuntimeError(
            "No application accounts were found in the configured database."
        )
    return target_engine, get_session_factory(), owner_id


def _remove_imported_data() -> int:
    engine = get_engine()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    with Session(engine) as session, session.begin():
        return _delete_imported_documents(session)


def _delete_imported_documents(session: Session) -> int:
    document_count = session.scalar(
        select(func.count()).select_from(Document)
    ) or 0
    session.execute(delete(FilingPreview))
    session.execute(delete(RecordLink))
    session.execute(delete(DocumentRoleACL))
    session.execute(delete(DocumentACL))
    session.execute(delete(Chunk))
    session.execute(delete(DocumentPage))
    session.execute(delete(AuditEvent))
    session.execute(
        update(Document).values(
            supersedes_document_id=None,
            replied_by_id=None,
        )
    )
    session.execute(delete(Document))
    return document_count


def _handle_missing_manifest(root: Path, *, dry_run: bool) -> ImportReport:
    files = discover_supported_files(root)
    report = ImportReport(skipped=len(files))
    if dry_run:
        report.issues.append(
            "manifest.csv is missing; no draft was written during dry-run."
        )
        return report
    try:
        write_manifest_draft(root, files)
    except FileExistsError:
        report.failed = 1
        report.issues.append(
            "manifest.csv is missing and manifest.draft.csv already exists."
        )
        return report
    report.issues.append(
        "manifest.csv is missing; manifest.draft.csv was created and no data was imported."
    )
    return report


def _run_import(root: Path, *, dry_run: bool) -> ImportReport:
    if not root.is_dir():
        raise ValueError("the input directory does not exist.")
    root = root.resolve(strict=True)
    if not (root / "manifest.csv").is_file():
        return _handle_missing_manifest(root, dry_run=dry_run)

    rows, errors, unlisted_files = load_manifest(root)
    if not rows:
        return ImportReport(
            skipped=unlisted_files,
            failed=len(errors),
            issues=errors,
        )

    adapter = LocalFixtureIngestionAdapter(
        MultilingualE5QueryEmbeddingAdapter(),
        ocr_provider="tesseract",
    )
    if dry_run:
        processor = FolderImportProcessor(
            adapter,
            ingestion_service=None,
            session_factory=None,
            owner_id=None,
        )
        return processor.process(
            rows,
            dry_run=True,
            skipped=unlisted_files,
            issues=errors,
        )

    _target_engine, session_factory, owner_id = _prepare_import_database()
    ingestion_service = DocumentIngestionService(
        adapter=adapter,
        persistence_service=DocumentIngestionPersistenceService(session_factory),
    )
    return FolderImportProcessor(
        adapter,
        ingestion_service,
        session_factory,
        owner_id,
    ).process(
        rows,
        dry_run=False,
        skipped=unlisted_files,
        issues=errors,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import a local CAVT document folder."
    )
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    arguments = parser.parse_args()

    if settings.cavt_dataset != "imported":
        parser.error("CAVT_DATASET=imported is required.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    if arguments.remove:
        if arguments.directory is not None or arguments.dry_run or not arguments.confirm:
            parser.error("--remove requires --confirm and no directory or --dry-run.")
        try:
            removed = _remove_imported_data()
        except (
            CommandError,
            OSError,
            SQLAlchemyError,
            RuntimeError,
            ValueError,
        ) as exc:
            print(
                json.dumps(
                    {
                        "removed": 0,
                        "failed": 1,
                        "error": type(exc).__name__,
                    }
                )
            )
            return 1
        print(json.dumps({"removed": removed, "failed": 0}))
        return 0
    if arguments.confirm or arguments.directory is None:
        parser.error("provide a directory; --confirm is only valid with --remove.")

    try:
        report = _run_import(arguments.directory, dry_run=arguments.dry_run)
    except (
        OSError,
        CommandError,
        SQLAlchemyError,
        RuntimeError,
        ValidationError,
        ValueError,
    ) as exc:
        print(
            json.dumps(
                {
                    "imported": 0,
                    "would_import": 0,
                    "skipped": 0,
                    "failed": 1,
                    "low_ocr_confidence_pages": 0,
                    "rows_without_permissions": 0,
                    "issues": [type(exc).__name__],
                }
            )
        )
        return 1
    print(json.dumps(asdict(report), ensure_ascii=False))
    return int(bool(report.failed))


if __name__ == "__main__":
    raise SystemExit(main())
