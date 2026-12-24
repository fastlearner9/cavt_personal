import re
from pathlib import Path

from app.config import BACKEND_DIR, settings


SUPPORTED_SOURCES = frozenset({"diwan", "shared"})
SUPPORTED_FIXTURE_SUFFIXES = frozenset({".pdf"})
FILE_REF_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class FixtureResolutionError(ValueError):
    """Raised when a backend fixture reference cannot be safely resolved."""


def _ensure_within_root(path: Path, root: Path) -> Path:
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise FixtureResolutionError("Fixture path does not exist.") from exc
    except RuntimeError as exc:
        raise FixtureResolutionError("Fixture path contains a symlink loop.") from exc

    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise FixtureResolutionError(
            "Resolved fixture path is outside the configured fixture root."
        ) from exc
    return resolved


def resolve_fixture_file(
    source: str,
    file_ref: str,
    *,
    fixture_root: Path | str | None = None,
) -> Path:
    """Resolve a backend-issued file token to a supported local fixture."""
    if not isinstance(source, str) or source not in SUPPORTED_SOURCES:
        raise FixtureResolutionError("Unsupported fixture source.")
    if not isinstance(file_ref, str) or FILE_REF_PATTERN.fullmatch(file_ref) is None:
        raise FixtureResolutionError("Invalid fixture reference.")

    configured_root = (
        Path(fixture_root)
        if fixture_root is not None
        else settings.document_fixture_root
    )
    if not configured_root.is_absolute():
        configured_root = BACKEND_DIR / configured_root

    try:
        root = configured_root.resolve(strict=True)
    except FileNotFoundError as exc:
        raise FixtureResolutionError("Configured fixture root does not exist.") from exc
    except RuntimeError as exc:
        raise FixtureResolutionError(
            "Configured fixture root contains a symlink loop."
        ) from exc
    if not root.is_dir():
        raise FixtureResolutionError("Configured fixture root is not a directory.")

    source_directory = _ensure_within_root(root / source, root)
    if not source_directory.is_dir():
        raise FixtureResolutionError("Source fixture location is not a directory.")

    matches = [
        path for path in source_directory.iterdir() if path.stem == file_ref
    ]
    if not matches:
        raise FixtureResolutionError("Fixture reference was not found.")
    if len(matches) > 1:
        raise FixtureResolutionError("Fixture reference is ambiguous.")

    resolved_file = _ensure_within_root(matches[0], root)
    if resolved_file.is_dir():
        raise FixtureResolutionError("Fixture reference resolves to a directory.")
    if not resolved_file.is_file():
        raise FixtureResolutionError("Fixture reference is not a regular file.")
    if resolved_file.suffix.lower() not in SUPPORTED_FIXTURE_SUFFIXES:
        raise FixtureResolutionError("Unsupported fixture file type.")
    return resolved_file
