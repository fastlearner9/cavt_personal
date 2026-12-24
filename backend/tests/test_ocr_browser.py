import shutil
import subprocess

import pytest


@pytest.mark.t2
def test_tesseract_ocr_benchmark_is_explicitly_skipped_if_not_installed():
    executable = shutil.which("tesseract")
    if executable is None:
        pytest.skip("Tesseract and 8-page synthetic OCR corpus are unavailable")
    result = subprocess.run(
        [executable, "--list-langs"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0
    assert "ara" in result.stdout
    assert "eng" in result.stdout


def test_surya_benchmark_is_explicitly_skipped_until_tooling_exists():
    if shutil.which("surya") is None:
        pytest.skip("Surya is not installed; licence and weights are unverified")


def test_playwright_browser_suite_is_explicitly_skipped_if_not_installed():
    pytest.importorskip("playwright")
