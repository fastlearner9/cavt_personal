import json
import os
import re
import shutil
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine, exists, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, settings
from app.folder_import import _source_engine, load_manifest
from app.models import Document, DocumentACL, DocumentRoleACL, Role, User


ROOT_DIR = BACKEND_DIR.parent
INCOMING_DIR = ROOT_DIR / "incoming"
DOCKER_FIX = "sudo env HOME=/home/yocto docker compose up --build -d"
IMPORT_DRY_RUN = "make import DIR=incoming ARGS=--dry-run"


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str
    fix: str


def _root_environment() -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = ROOT_DIR / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    values.update(os.environ)
    return values


def _compose_ps() -> tuple[bool, list[dict[str, object]]]:
    try:
        result = subprocess.run(
            [
                "sudo",
                "-n",
                "env",
                "HOME=/home/yocto",
                "docker",
                "compose",
                "ps",
                "--all",
                "--format",
                "json",
            ],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, []
    if result.returncode != 0:
        return False, []
    containers = []
    for line in result.stdout.splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            containers.append(value)
        elif isinstance(value, list):
            containers.extend(
                entry for entry in value if isinstance(entry, dict)
            )
    return True, containers


def _container_for(
    containers: list[dict[str, object]],
    service: str,
) -> dict[str, object] | None:
    for container in containers:
        if str(container.get("Service", "")).casefold() == service:
            return container
    return None


def _cache_has_files() -> bool:
    cache = Path("/home/yocto/.cache/huggingface")
    try:
        return cache.is_dir() and next(cache.iterdir(), None) is not None
    except OSError:
        return False


def _env_is_set(values: dict[str, str], key: str) -> bool:
    return bool(values.get(key, "").strip())


def _gemini_checks(values: dict[str, str]) -> tuple[Check, Check]:
    mode = values.get("ANSWER_MODE", "extractive").strip().casefold()
    enabled = values.get("GEMINI_ENABLED", "false").strip().casefold() == "true"
    has_key = _env_is_set(values, "GEMINI_API_KEY")
    dataset = values.get("CAVT_DATASET", "synthetic").strip().casefold()
    approved = (
        values.get(
            "IMPORTED_DATA_EXTERNAL_PROCESSING_APPROVED",
            "false",
        ).strip().casefold()
        == "true"
    )
    presence = (
        f"ANSWER_MODE={'set' if _env_is_set(values, 'ANSWER_MODE') else 'missing'}, "
        f"GEMINI_ENABLED={'set' if _env_is_set(values, 'GEMINI_ENABLED') else 'missing'}, "
        f"GEMINI_API_KEY={'set' if has_key else 'missing'}; values hidden"
    )
    if dataset == "imported" and not approved:
        config_check = Check(
            "Extractive-only configuration",
            True,
            f"{presence}; external processing is blocked for imported data.",
            "No change needed unless this dataset is explicitly approved.",
        )
    else:
        configured = mode == "gemini" and enabled and has_key
        config_check = Check(
            "Extractive-only configuration",
            configured,
            (
                f"{presence}; Gemini configuration is ready."
                if configured
                else f"{presence}; Gemini is not fully enabled."
            ),
            (
                "Edit root .env to set ANSWER_MODE=gemini, "
                "GEMINI_ENABLED=true, and a non-empty GEMINI_API_KEY; "
                "then run `sudo env HOME=/home/yocto docker compose up -d app`."
            ),
        )

    try:
        rpm = int(values.get("GEMINI_REQUESTS_PER_MINUTE", "10"))
    except ValueError:
        rpm = 0
    quota_check = Check(
        "Gemini quota / 429",
        1 <= rpm <= 10,
        (
            "No Gemini request was sent. The configured request limit is "
            "within 10 per minute; a 429 requires waiting for quota reset."
            if 1 <= rpm <= 10
            else "The configured request limit is invalid or exceeds 10 per minute."
        ),
        "Wait for quota reset and use the automatic extractive fallback; no retry command.",
    )
    return config_check, quota_check


def _port_check() -> Check:
    try:
        with socket.create_connection(("127.0.0.1", 5433), timeout=1):
            return Check(
                "PostgreSQL port 5433",
                True,
                "The local database port accepts connections.",
                "No change needed.",
            )
    except OSError:
        return Check(
            "PostgreSQL port 5433",
            False,
            "The local database port refused a connection.",
            "sudo env HOME=/home/yocto docker compose up -d postgres",
        )


def _ocr_check() -> Check:
    tesseract = shutil.which("tesseract")
    poppler = shutil.which("pdftoppm")
    languages: set[str] = set()
    if tesseract is not None:
        try:
            result = subprocess.run(
                [tesseract, "--list-langs"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and result.returncode == 0:
            languages = {
                item.strip()
                for item in result.stdout.splitlines()[1:]
                if item.strip()
            }
    missing = {"ara", "eng"} - languages
    passed = tesseract is not None and poppler is not None and not missing
    detail = (
        "Local Tesseract, Poppler, and ara/eng data are available."
        if passed
        else (
            "Missing local OCR components: "
            + ", ".join(
                sorted(
                    ({"tesseract"} if tesseract is None else set())
                    | ({"pdftoppm"} if poppler is None else set())
                    | missing
                )
            )
            + "."
        )
    )
    return Check(
        "Scanned-page OCR",
        passed,
        detail,
        "sudo apt-get update && sudo apt-get install -y "
        "poppler-utils tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng",
    )


def _manifest_check(values: dict[str, str]) -> Check:
    dataset = values.get("CAVT_DATASET", "synthetic").strip().casefold()
    if not INCOMING_DIR.is_dir():
        return Check(
            "Import manifest",
            dataset != "imported",
            (
                "No import is pending; the ignored incoming directory is absent."
                if dataset != "imported"
                else "The imported dataset is selected, but incoming is absent."
            ),
            "make sample-files",
        )
    manifest = INCOMING_DIR / "manifest.csv"
    if not manifest.is_file():
        return Check(
            "Import manifest",
            dataset != "imported",
            (
                "No import is pending; manifest.csv is absent."
                if dataset != "imported"
                else "The imported dataset is selected, but manifest.csv is absent."
            ),
            "make import DIR=incoming",
        )
    try:
        rows, errors, _unlisted = load_manifest(INCOMING_DIR.resolve())
    except (OSError, ValueError):
        return Check(
            "Import manifest",
            False,
            "The manifest could not be parsed.",
            IMPORT_DRY_RUN,
        )
    bad_rows = sorted(
        {
            int(match.group(1))
            for error in errors
            if (match := re.search(r"manifest row (\d+)", error))
        }
    )
    if errors:
        row_detail = (
            f" Invalid manifest rows: {', '.join(map(str, bad_rows))}."
            if bad_rows
            else " The manifest header or encoding is invalid."
        )
        return Check(
            "Import manifest",
            False,
            f"{len(errors)} manifest issue(s) were found.{row_detail}",
            IMPORT_DRY_RUN,
        )
    if not rows:
        return Check(
            "Import manifest",
            False,
            "The manifest has no valid data rows.",
            IMPORT_DRY_RUN,
        )
    return Check(
        "Import manifest",
        True,
        f"{len(rows)} manifest row(s) passed structural and path checks.",
        "No change needed.",
    )


def _visibility_check(values: dict[str, str]) -> Check:
    dataset = values.get("CAVT_DATASET", "synthetic").strip().casefold()
    if dataset != "imported":
        return Check(
            "Imported-file visibility",
            True,
            "The synthetic dataset is selected; imported files are intentionally inactive.",
            "Set CAVT_DATASET=imported in the root .env and restart with "
            "`sudo env HOME=/home/yocto docker compose up -d app`.",
        )

    manifest = INCOMING_DIR / "manifest.csv"
    rows = []
    if manifest.is_file():
        try:
            rows, errors, _unlisted = load_manifest(INCOMING_DIR.resolve())
        except (OSError, ValueError):
            return Check(
                "Imported-file visibility",
                False,
                "The manifest could not be read.",
                IMPORT_DRY_RUN,
            )
        if errors:
            row_numbers = sorted(
                {
                    match.group(1)
                    for error in errors
                    if (match := re.search(r"manifest row (\d+)", error))
                }
            )
            detail = (
                f"Manifest row(s) {', '.join(row_numbers)} need correction."
                if row_numbers
                else "Manifest schema or encoding needs correction."
            )
            return Check(
                "Imported-file visibility",
                False,
                detail,
                IMPORT_DRY_RUN,
            )

    blank_rows = [
        str(row.line)
        for row in rows
        if not row.allowed_users and not row.allowed_roles
    ]
    unknown_rows: list[str] = []
    if any(row.allowed_users or row.allowed_roles for row in rows):
        try:
            source_engine = _source_engine()
            try:
                with Session(source_engine) as session:
                    usernames = set(session.scalars(select(User.username)))
                    role_names = set(session.scalars(select(Role.name)))
            finally:
                source_engine.dispose()
        except (OSError, SQLAlchemyError, RuntimeError, ValueError):
            return Check(
                "Imported-file visibility",
                False,
                "The base database is unavailable; ACL identities could not be checked.",
                "sudo env HOME=/home/yocto docker compose up -d postgres",
            )
        unknown_rows = [
            str(row.line)
            for row in rows
            if set(row.allowed_users) - usernames
            or set(row.allowed_roles) - role_names
        ]
    issues = []
    if blank_rows:
        issues.append(f"blank-permission manifest row(s): {', '.join(blank_rows)}")
    if unknown_rows:
        issues.append(f"unknown account/role manifest row(s): {', '.join(unknown_rows)}")
    if issues:
        return Check(
            "Imported-file visibility",
            False,
            "; ".join(issues) + ".",
            "Correct allowed_users/allowed_roles on the reported rows, then run "
            f"`{IMPORT_DRY_RUN}` and `make import DIR=incoming`.",
        )
    db_check = _imported_database_check(values)
    if not db_check.passed:
        return Check(
            "Imported-file visibility",
            False,
            db_check.detail,
            db_check.fix,
        )
    return Check(
        "Imported-file visibility",
        True,
        (
            "Imported database has documents with read permissions; "
            "manifest ACL names were checked when a manifest was present."
        ),
        "No change needed.",
    )


def _imported_database_check(values: dict[str, str]) -> Check:
    if values.get("CAVT_DATASET", "synthetic").strip().casefold() != "imported":
        return Check(
            "Imported database",
            True,
            "The synthetic dataset is selected; no imported database was queried.",
            "No change needed.",
        )
    target_url = values.get("IMPORTED_DATABASE_URL", "").strip()
    if not target_url:
        base_url = settings.database_url
        if base_url is None:
            return Check(
                "Imported database",
                False,
                "The base database URL is not configured.",
                "Configure DATABASE_URL in backend/.env, then run `make import DIR=incoming`.",
            )
        parsed = make_url(base_url.get_secret_value())
        if not parsed.database:
            return Check(
                "Imported database",
                False,
                "The base database URL does not name a database.",
                "Configure a local DATABASE_URL in backend/.env.",
            )
        target_url = parsed.set(database=f"{parsed.database}_imported").render_as_string(
            hide_password=False
        )
    try:
        url = make_url(target_url)
        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+psycopg")
        base_url = (
            make_url(settings.database_url.get_secret_value())
            if settings.database_url is not None
            else None
        )
        if (
            url.drivername != "postgresql+psycopg"
            or (url.host or "").casefold()
            not in {"localhost", "127.0.0.1", "::1", "postgres"}
        ):
            return Check(
                "Imported database",
                False,
                "The imported database URL is not local PostgreSQL; no connection was made.",
                "Configure a separate local PostgreSQL database in backend/.env.",
            )
        if base_url is not None and (
            url.host != base_url.host
            or url.port != base_url.port
            or url.database == base_url.database
        ):
            return Check(
                "Imported database",
                False,
                "The imported database must be separate from the local base database.",
                "Use the default _imported database name or set a separate local IMPORTED_DATABASE_URL.",
            )
        engine = create_engine(url, hide_parameters=True, pool_pre_ping=True)
        try:
            with Session(engine) as session:
                document_count = session.scalar(
                    select(func.count()).select_from(Document)
                ) or 0
                unreadable_count = session.scalar(
                    select(func.count())
                    .select_from(Document)
                    .where(
                        ~exists(
                            select(1).where(
                                DocumentACL.document_id == Document.id
                            )
                        ),
                        ~exists(
                            select(1).where(
                                DocumentRoleACL.document_id == Document.id
                            )
                        ),
                    )
                ) or 0
        finally:
            engine.dispose()
    except (OSError, SQLAlchemyError, ValueError):
        return Check(
            "Imported database",
            False,
            "The imported database is unavailable or not migrated; no data was changed.",
            "Run `make import DIR=incoming` after the local PostgreSQL service is ready.",
        )
    if document_count == 0:
        return Check(
            "Imported database",
            False,
            "The imported database contains no documents.",
            "Review/import rows with `make import DIR=incoming ARGS=--dry-run` "
            "then `make import DIR=incoming`.",
        )
    return Check(
        "Imported database",
        unreadable_count == 0,
        (
            f"{document_count} document(s) found; no blank-ACL records."
            if unreadable_count == 0
            else (
                f"{document_count} document(s) found; "
                f"{unreadable_count} have no user or role read ACL."
            )
        ),
        "Review blank allowed_users/allowed_roles rows, then run the dry-run "
        "and re-import after correcting permissions.",
    )


def run_checks() -> list[Check]:
    values = _root_environment()
    docker_access, containers = _compose_ps()
    if docker_access:
        docker_check = Check(
            "Docker access",
            True,
            "Compose status was read using HOME=/home/yocto.",
            "No change needed.",
        )
        app = _container_for(containers, "app")
        app_state = str(app.get("State", "")).casefold() if app else "missing"
        app_check = Check(
            "App / reranker",
            app_state == "running" and _cache_has_files(),
            (
                "The app is running and the mounted Hugging Face cache is non-empty."
                if app_state == "running" and _cache_has_files()
                else f"App state is {app_state}; host model cache is "
                f"{'non-empty' if _cache_has_files() else 'missing or empty'}."
            ),
            DOCKER_FIX + " (keep HOME=/home/yocto so the model cache is mounted)",
        )
    else:
        docker_check = Check(
            "Docker access",
            False,
            "Docker status could not be read without interactive sudo authorization.",
            DOCKER_FIX,
        )
        app_check = Check(
            "App / reranker",
            False,
            (
                "Container status is unknown; the host Hugging Face cache is "
                f"{'non-empty' if _cache_has_files() else 'missing or empty'}."
            ),
            DOCKER_FIX + " (keep HOME=/home/yocto so the model cache is mounted)",
        )

    gemini_config, quota = _gemini_checks(values)
    manifest = _manifest_check(values)
    return [
        docker_check,
        app_check,
        _port_check(),
        gemini_config,
        quota,
        _visibility_check(values),
        _imported_database_check(values),
        _ocr_check(),
        manifest,
    ]


def main() -> int:
    checks = run_checks()
    for check in checks:
        status_text = "PASS" if check.passed else "FAIL"
        print(f"{status_text} | {check.name} | {check.detail}")
        print(f"  Fix: {check.fix}")
    return int(any(not check.passed for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())
