import re
import unicodedata


HARAKAT_RE = re.compile(
    "[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\ufe70-\ufe7f]",
)
TATWEEL_RE = re.compile("\u0640")
ARABIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩",
    "0123456789",
)
PERSIAN_DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹",
    "0123456789",
)


def normalize_arabic(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    normalized = HARAKAT_RE.sub("", normalized)
    normalized = TATWEEL_RE.sub("", normalized)
    normalized = normalized.translate(ARABIC_DIGITS).translate(PERSIAN_DIGITS)
    normalized = normalized.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    normalized = normalized.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    normalized = normalized.replace("ة", "ه")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized
