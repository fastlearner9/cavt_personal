import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.t2
def test_tesseract_ocr_benchmark_runs_ten_synthetic_pages(tmp_path):
    executable = shutil.which("tesseract")
    if executable is None:
        pytest.skip("Tesseract and 10-page synthetic OCR corpus are unavailable")
    result = subprocess.run(
        [executable, "--list-langs"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0
    assert "ara" in result.stdout
    assert "eng" in result.stdout
    from app.ocr_benchmark import run

    benchmark = run(tmp_path / "ocr_sample.png")

    assert benchmark["pages"] == 10
    assert benchmark["quality"]["clean"]["pages"] == 5
    assert benchmark["quality"]["low_quality"]["pages"] == 2
    assert benchmark["empty_pages"] == []
    assert benchmark["sample"]["raw_output"]
    assert (tmp_path / "ocr_sample.png").is_file()


def test_surya_benchmark_is_explicitly_skipped_until_tooling_exists():
    if shutil.which("surya") is None:
        pytest.skip("Surya is not installed; licence and weights are unverified")


def test_playwright_chromium_executable_is_installed():
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        assert Path(playwright.chromium.executable_path).is_file()
