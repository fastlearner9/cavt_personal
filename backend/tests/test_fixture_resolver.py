from pathlib import Path

import pytest

from app.config import settings
from app.services.fixtures import FixtureResolutionError, resolve_fixture_file


@pytest.fixture
def fixture_root(tmp_path: Path) -> Path:
    for source in ("diwan", "shared"):
        (tmp_path / source).mkdir()
    return tmp_path


@pytest.mark.parametrize("source", ["diwan", "shared"])
def test_resolves_pdf_for_each_logical_source(
    fixture_root: Path,
    source: str,
) -> None:
    fixture = fixture_root / source / "sample-p2.pdf"
    fixture.write_bytes(b"temporary fixture")

    resolved = resolve_fixture_file(
        source,
        "sample-p2",
        fixture_root=fixture_root,
    )

    assert resolved == fixture.resolve()
    assert resolved.is_file()


def test_uses_configured_fixture_root(
    fixture_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = fixture_root / "shared" / "configured.pdf"
    fixture.write_bytes(b"temporary fixture")
    monkeypatch.setattr(settings, "document_fixture_root", fixture_root)

    assert resolve_fixture_file("shared", "configured") == fixture.resolve()


@pytest.mark.parametrize(
    "file_ref",
    [
        "",
        ".",
        "..",
        "../outside",
        r"..\outside",
        "/etc/passwd",
        "sample.pdf",
        "x" * 129,
    ],
)
def test_rejects_invalid_or_path_like_references(
    fixture_root: Path,
    file_ref: str,
) -> None:
    with pytest.raises(FixtureResolutionError, match="Invalid fixture reference"):
        resolve_fixture_file("shared", file_ref, fixture_root=fixture_root)


def test_rejects_unsupported_source(fixture_root: Path) -> None:
    with pytest.raises(FixtureResolutionError, match="Unsupported fixture source"):
        resolve_fixture_file("external", "sample", fixture_root=fixture_root)


def test_rejects_missing_fixture(fixture_root: Path) -> None:
    with pytest.raises(FixtureResolutionError, match="was not found"):
        resolve_fixture_file("shared", "missing", fixture_root=fixture_root)


def test_rejects_directory_fixture(fixture_root: Path) -> None:
    (fixture_root / "shared" / "folder.pdf").mkdir()

    with pytest.raises(FixtureResolutionError, match="directory"):
        resolve_fixture_file("shared", "folder", fixture_root=fixture_root)


def test_rejects_unsupported_file_type(fixture_root: Path) -> None:
    (fixture_root / "shared" / "notes.txt").write_text("temporary fixture")

    with pytest.raises(
        FixtureResolutionError,
        match="Unsupported fixture file type",
    ):
        resolve_fixture_file("shared", "notes", fixture_root=fixture_root)


def test_rejects_symlink_resolving_outside_fixture_root(
    fixture_root: Path,
    tmp_path: Path,
) -> None:
    outside_file = tmp_path.parent / f"{tmp_path.name}-outside.pdf"
    outside_file.write_bytes(b"outside fixture")
    (fixture_root / "shared" / "escape.pdf").symlink_to(outside_file)

    with pytest.raises(
        FixtureResolutionError,
        match="outside",
    ):
        resolve_fixture_file("shared", "escape", fixture_root=fixture_root)


def test_rejects_source_directory_symlink_outside_fixture_root(
    fixture_root: Path,
    tmp_path: Path,
) -> None:
    outside_directory = tmp_path.parent / f"{tmp_path.name}-outside"
    outside_directory.mkdir()
    (outside_directory / "sample.pdf").write_bytes(b"outside fixture")
    (fixture_root / "diwan").rmdir()
    (fixture_root / "diwan").symlink_to(outside_directory, target_is_directory=True)

    with pytest.raises(
        FixtureResolutionError,
        match="outside",
    ):
        resolve_fixture_file("diwan", "sample", fixture_root=fixture_root)


def test_rejects_nonexistent_fixture_root(tmp_path: Path) -> None:
    with pytest.raises(FixtureResolutionError, match="root does not exist"):
        resolve_fixture_file(
            "shared",
            "sample",
            fixture_root=tmp_path / "missing",
        )
