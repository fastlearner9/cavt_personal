import json
import re
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features


GROUND_TRUTH = [
    "طلب مشتريات معتمد رقم 1",
    "إجراء إدارة المراسلات رقم 2",
    "تقرير تدريب سنوي رقم 3",
    "اتفاقية شراكة رقم 4",
    "متابعة المعاملة رقم 5",
    "سجل قرار مجلس رقم 6",
    "إيداع الوثائق رقم 7",
    "قائمة الإجراءات المعلقة رقم 8",
    "ملخص اجتماع الشراكة رقم 9",
    "المراجعة السنوية للوثائق رقم 10",
]
FONT_PATH = Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf")
SAMPLE_IMAGE = Path(__file__).resolve().parents[1] / "eval" / "ocr_sample.png"
LOW_QUALITY_PAGES = {5, 10}
PAGE_TYPES = (
    "clean", "clean", "skewed", "clean", "low_quality", "stamp",
    "clean", "table", "clean", "low_quality",
)
DPI = 300
SAMPLE_PAGE = 2


def levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (ca != cb),
                )
            )
        previous = current
    return previous[-1]


def _normalize_for_cer(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", normalized).strip()


def _render_page(text: str, font: ImageFont.FreeTypeFont) -> Image.Image:
    image = Image.new("RGB", (1400, 280), "white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (700, 110),
        text,
        font=font,
        fill="black",
        anchor="mm",
        direction="rtl",
        language="ar",
    )
    return image


def _degrade(image: Image.Image, page_number: int) -> Image.Image:
    page_type = PAGE_TYPES[page_number - 1]
    if page_type == "low_quality":
        degraded = image.filter(ImageFilter.GaussianBlur(1.2))
        pixels = degraded.load()
        for y in range(0, degraded.height, 8):
            for x in range(0, degraded.width, 17):
                pixels[x, y] = (220, 220, 220)
        return degraded
    if page_type == "skewed":
        return image.rotate(2.0, resample=Image.Resampling.BICUBIC, expand=False, fillcolor="white")
    if page_type == "table":
        draw = ImageDraw.Draw(image)
        draw.rectangle((150, 55, 1250, 225), outline="black", width=3)
        draw.line((150, 140, 1250, 140), fill="black", width=2)
        return image
    if page_type == "stamp":
        draw = ImageDraw.Draw(image)
        draw.ellipse((1160, 12, 1380, 100), outline=(170, 40, 40), width=5)
        draw.text((1270, 55), "نسخة", fill=(170, 40, 40), anchor="mm")
    return image


def _preprocess(image: Image.Image) -> Image.Image:
    grayscale = ImageOps.autocontrast(image.convert("L"))
    return grayscale.point(lambda pixel: 255 if pixel > 165 else 0)


def _run_tesseract(path: Path) -> tuple[str, float]:
    started = time.perf_counter()
    result = subprocess.run(
        [
            "tesseract",
            str(path),
            "stdout",
            "-l",
            "ara+eng",
            "--psm",
            "6",
            "--dpi",
            str(DPI),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    elapsed = time.perf_counter() - started
    if result.returncode != 0:
        raise RuntimeError(f"Tesseract failed: {result.stderr.strip()}")
    if not result.stdout.strip():
        image = Image.open(path).convert("L")
        bounds = ImageOps.invert(image).getbbox()
        if bounds is not None:
            margin = max(10, int(image.width * 0.03))
            cropped = image.crop(
                (
                    max(0, bounds[0] - margin),
                    max(0, bounds[1] - margin),
                    min(image.width, bounds[2] + margin),
                    min(image.height, bounds[3] + margin),
                )
            )
            fallback_path = path.with_name(f"{path.stem}-line.png")
            cropped.save(fallback_path, dpi=(DPI, DPI))
            fallback_started = time.perf_counter()
            fallback = subprocess.run(
                [
                    "tesseract",
                    str(fallback_path),
                    "stdout",
                    "-l",
                    "ara+eng",
                    "--psm",
                    "13",
                    "--dpi",
                    str(DPI),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            elapsed += time.perf_counter() - fallback_started
            if fallback.returncode != 0:
                raise RuntimeError(
                    f"Tesseract single-line fallback failed: "
                    f"{fallback.stderr.strip()}"
                )
            result = fallback
    return result.stdout, elapsed


def run(sample_image_path: Path | None = None) -> dict:
    if not FONT_PATH.is_file():
        raise RuntimeError(f"Arabic font is missing: {FONT_PATH}")
    if not features.check("raqm"):
        raise RuntimeError("Pillow was built without RAQM support")
    font = ImageFont.truetype(str(FONT_PATH), 54)
    sample_image_path = sample_image_path or SAMPLE_IMAGE
    metrics = {
        quality: {"characters": 0, "errors": 0, "words": 0, "word_errors": 0, "seconds": []}
        for quality in sorted(set(PAGE_TYPES))
    }
    sample_raw_output = ""
    empty_pages = []
    sample_image_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as directory:
        for page_number, truth in enumerate(GROUND_TRUTH, start=1):
            quality = PAGE_TYPES[page_number - 1]
            image = _degrade(_render_page(truth, font), page_number)
            path = Path(directory) / f"synthetic-arabic-{page_number}.png"
            image.save(path, dpi=(DPI, DPI))
            if page_number == SAMPLE_PAGE:
                image.save(sample_image_path, dpi=(DPI, DPI))

            processed_path = Path(directory) / f"processed-{page_number}.png"
            _preprocess(image).save(processed_path, dpi=(DPI, DPI))
            raw_output, elapsed = _run_tesseract(processed_path)
            if page_number == SAMPLE_PAGE:
                sample_raw_output = raw_output.strip()
            if not raw_output.strip():
                empty_pages.append(page_number)
            expected = _normalize_for_cer(truth)
            recognized = _normalize_for_cer(raw_output)
            group = metrics[quality]
            group["characters"] += len(expected)
            group["errors"] += levenshtein(expected, recognized)
            expected_words = expected.split()
            recognized_words = recognized.split()
            group["words"] += len(expected_words)
            group["word_errors"] += levenshtein(expected_words, recognized_words)
            group["seconds"].append(elapsed)

    quality_results = {}
    for quality, values in metrics.items():
        quality_results[quality] = {
            "pages": len(values["seconds"]),
            "character_error_rate": round(
                values["errors"] / values["characters"], 4
            ),
            "word_error_rate": round(values["word_errors"] / values["words"], 4),
            "seconds_per_page": round(
                sum(values["seconds"]) / len(values["seconds"]),
                4,
            ),
        }
    all_seconds = [
        elapsed
        for values in metrics.values()
        for elapsed in values["seconds"]
    ]
    ordered_seconds = sorted(all_seconds)
    total_characters = sum(values["characters"] for values in metrics.values())
    total_errors = sum(values["errors"] for values in metrics.values())
    total_words = sum(values["words"] for values in metrics.values())
    total_word_errors = sum(values["word_errors"] for values in metrics.values())
    return {
        "pages": len(GROUND_TRUTH),
        "page_types": list(PAGE_TYPES),
        "empty_pages": empty_pages,
        "dpi": DPI,
        "languages": ["ara", "eng"],
        "rendering": "Pillow RAQM with logical Unicode text and direction=rtl",
        "preprocessing": "grayscale, autocontrast, threshold at 165",
        "cer_formula": "Levenshtein(reference, raw Tesseract output) / reference characters; NFC and whitespace-normalized",
        "wer_formula": "Levenshtein(reference words, raw OCR words) / reference words; NFC and whitespace-normalized",
        "quality": quality_results,
        "character_error_rate": round(total_errors / total_characters, 4),
        "word_error_rate": round(total_word_errors / total_words, 4),
        "seconds_per_page": round(sum(all_seconds) / len(all_seconds), 4),
        "p50_seconds": round(ordered_seconds[len(ordered_seconds) // 2], 4),
        "p95_seconds": round(ordered_seconds[-1], 4),
        "sample": {
            "page": SAMPLE_PAGE,
            "image": str(sample_image_path),
            "ground_truth": GROUND_TRUTH[SAMPLE_PAGE - 1],
            "raw_output": sample_raw_output,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
