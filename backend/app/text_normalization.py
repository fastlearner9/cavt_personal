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
ARABIC_ENGLISH_SEARCH_ALIASES = (
    ("القرار المؤرشف", ("archived decision",)),
    ("اعتماد المشتريات", ("procurement approval",)),
    ("المشتريات", ("procurement",)),
    ("الموافقه", ("approval",)),
    ("اعتماد", ("approval",)),
    ("استبدل", ("superseded", "replaced")),
    ("مسوده", ("draft",)),
    ("ملخصات الخدمه", ("service reports",)),
    ("ملخصات", ("reports", "summaries")),
    ("الخدمه", ("service",)),
    ("مره", ("monthly", "frequency")),
    ("تعديل", ("changes", "amendment")),
    ("توقيع", ("sign-off",)),
    ("اتفاقيه", ("agreement",)),
    ("تقارير التدريب", ("training reports",)),
    ("الرد", ("reply", "response")),
    ("التحقق من المورد", ("supplier identity checks",)),
    ("يوافق", ("approve", "sign-off")),
    ("الاتفاق", ("agreement",)),
)
ARABIC_ENGLISH_RERANKER_ALIASES = (
    ("قارن", ("compare",)),
    ("سجل", ("record",)),
    ("القرار", ("decision",)),
    ("المستبدل", ("superseded",)),
)
FILING_METADATA_QUERY_MARKERS = (
    "department and owner",
    "owner and department",
    "الاداره والمالك",
    "المالك والاداره",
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


def is_filing_metadata_question(text: str) -> bool:
    normalized = normalize_arabic(text).casefold()
    return any(marker in normalized for marker in FILING_METADATA_QUERY_MARKERS)


def arabic_search_aliases(text: str) -> tuple[str, ...]:
    normalized = normalize_arabic(text).casefold()
    return tuple(
        dict.fromkeys(
            alias
            for phrase, aliases in ARABIC_ENGLISH_SEARCH_ALIASES
            if phrase in normalized
            for alias in aliases
        )
    )


def arabic_reranker_aliases(text: str) -> tuple[str, ...]:
    normalized = normalize_arabic(text).casefold()
    return tuple(
        dict.fromkeys(
            (
                *arabic_search_aliases(text),
                *(
                    alias
                    for phrase, aliases in ARABIC_ENGLISH_RERANKER_ALIASES
                    if phrase in normalized
                    for alias in aliases
                ),
            )
        )
    )
