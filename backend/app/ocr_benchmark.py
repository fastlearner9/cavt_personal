import os
import subprocess
import tempfile
import time

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont, ImageFilter


GROUND_TRUTH = [
    "طلب مشتريات معتمد رقم 1",
    "إجراء إدارة المراسلات رقم 2",
    "تقرير تدريب سنوي رقم 3",
    "اتفاقية شراكة رقم 4",
    "متابعة المعاملة رقم 5",
    "سجل قرار مجلس رقم 6",
    "إيداع الوثائق رقم 7",
    "قائمة الإجراءات المعلقة رقم 8",
]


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


def run() -> dict:
    font_path = "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"
    font = ImageFont.truetype(font_path, 34)
    chars = 0
    errors = 0
    seconds = []
    low_quality = 0

    with tempfile.TemporaryDirectory() as directory:
        for index, truth in enumerate(GROUND_TRUTH, start=1):
            image = Image.new("RGB", (1000, 180), "white")
            draw = ImageDraw.Draw(image)
            shaped = arabic_reshaper.reshape(truth)
            display = get_display(shaped)
            draw.text((500, 70), display, font=font, fill="black", anchor="mm")
            if index in {5, 8}:
                low_quality += 1
                image = image.filter(ImageFilter.GaussianBlur(1.2))
                pixels = image.load()
                for y in range(0, image.height, 8):
                    for x in range(0, image.width, 17):
                        pixels[x, y] = (220, 220, 220)
            path = os.path.join(directory, f"synthetic-arabic-{index}.png")
            image.save(path)

            started = time.perf_counter()
            result = subprocess.run(
                ["tesseract", path, "stdout", "-l", "ara+eng", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            seconds.append(time.perf_counter() - started)
            if result.returncode != 0:
                raise RuntimeError("Tesseract failed.")
            recognized = "".join(
                char for char in result.stdout.strip() if not char.isspace()
            )
            truth_compact = "".join(char for char in truth if not char.isspace())
            chars += len(truth_compact)
            errors += levenshtein(truth_compact, recognized)

    return {
        "pages": len(GROUND_TRUTH),
        "low_quality_pages": low_quality,
        "tesseract_languages": ["ara", "eng"],
        "character_error_rate": round(errors / chars, 4) if chars else None,
        "seconds_per_page": round(sum(seconds) / len(seconds), 4),
        "p50_seconds": round(sorted(seconds)[len(seconds) // 2 - 1], 4),
        "p95_seconds": round(sorted(seconds)[int(len(seconds) * 0.95) - 1], 4),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), ensure_ascii=False))
