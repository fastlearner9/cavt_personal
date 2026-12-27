import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docx import Document

from app.config import BACKEND_DIR
from app.folder_import import MANIFEST_FIELDS


CORPUS_ROOT = BACKEND_DIR.parent / "incoming" / "retrieval-v3-synthetic"
TUNING_PATH = BACKEND_DIR / "eval" / "retrieval_v3_tuning.jsonl"
CONFIRMATION_PATH = BACKEND_DIR / "eval" / "retrieval_v3_confirmation.jsonl"
MARKER_NAME = ".generated-retrieval-v3-synthetic"
DIRECTIONS = (
    ("ar_to_ar", "ar", "ar"),
    ("en_to_en", "en", "en"),
    ("ar_to_en", "ar", "en"),
    ("en_to_ar", "en", "ar"),
)
CHAPTER_TITLES = {
    "en": ("Governance", "Requests", "Controls", "Records and review"),
    "ar": ("الحوكمة", "الطلبات", "الضوابط", "السجلات والمراجعة"),
}
SECTION_TITLES = {
    "en": ("Purpose", "Responsibilities", "Review", "Records"),
    "ar": ("الغرض", "المسؤوليات", "المراجعة", "السجلات"),
}
QUESTION_TEMPLATES = {
    "en": (
        "Which {section} rules apply to {topic} in chapter {chapter} of the {edition} edition in {edition_language}?",
        "What does chapter {chapter} specify about {section} for {topic} in the {edition} edition in {edition_language}?",
        "For {topic}, summarize the {section} requirements in chapter {chapter} of the {edition} edition in {edition_language}.",
        "How does the policy handle {topic} {section} in chapter {chapter} of the {edition} edition in {edition_language}?",
        "Locate the {section} provisions for {topic} in chapter {chapter} of the {edition} edition in {edition_language}.",
    ),
    "ar": (
        "ما قواعد {section} المتعلقة بـ{topic} في الفصل {chapter} في النسخة {edition} من النسخة {edition_language}؟",
        "ماذا يحدد الفصل {chapter} بشأن {section} لـ{topic} في النسخة {edition} من النسخة {edition_language}؟",
        "لخص متطلبات {section} الخاصة بـ{topic} في الفصل {chapter} في النسخة {edition} من النسخة {edition_language}.",
        "كيف تعالج السياسة {section} لـ{topic} في الفصل {chapter} في النسخة {edition} من النسخة {edition_language}؟",
        "أين ترد أحكام {section} الخاصة بـ{topic} في الفصل {chapter} في النسخة {edition} من النسخة {edition_language}؟",
    ),
}


@dataclass(frozen=True)
class PolicyFamily:
    key: str
    title: dict[str, str]
    topic: dict[str, str]
    department: str
    role: str
    owner: dict[str, str]


@dataclass(frozen=True)
class CorpusFiles:
    root: Path
    tuning_path: Path
    confirmation_path: Path
    document_count: int
    tuning_count: int
    confirmation_count: int


def _families() -> tuple[PolicyFamily, ...]:
    topics = (
        (
            "Equipment loan policy",
            "سياسة إعارة المعدات",
            "equipment loans",
            "إعارة المعدات",
            "Operations",
            "staff",
            "the service desk",
            "مكتب الخدمات",
        ),
        (
            "Records retention policy",
            "سياسة حفظ السجلات",
            "records retention",
            "حفظ السجلات",
            "Records",
            "staff",
            "the records officer",
            "مسؤول السجلات",
        ),
        (
            "Purchasing control policy",
            "سياسة ضوابط الشراء",
            "purchase controls",
            "ضوابط الشراء",
            "Procurement",
            "staff",
            "the purchasing officer",
            "مسؤول المشتريات",
        ),
        (
            "Training administration policy",
            "سياسة إدارة التدريب",
            "training administration",
            "إدارة التدريب",
            "Training",
            "staff",
            "the training coordinator",
            "منسق التدريب",
        ),
        (
            "Facility scheduling policy",
            "سياسة جدولة المرافق",
            "facility scheduling",
            "جدولة المرافق",
            "Facilities",
            "staff",
            "the facilities officer",
            "مسؤول المرافق",
        ),
        (
            "Partnership review policy",
            "سياسة مراجعة الشراكات",
            "partnership reviews",
            "مراجعة الشراكات",
            "Programs",
            "reviewer",
            "the agreement reviewer",
            "مراجع الاتفاقيات",
        ),
    )
    return tuple(
        PolicyFamily(
            key=hashlib.sha256(f"retrieval-v3-family:{index}".encode()).hexdigest()[:12],
            title={"en": item[0], "ar": item[1]},
            topic={"en": item[2], "ar": item[3]},
            department=item[4],
            role=item[5],
            owner={"en": item[6], "ar": item[7]},
        )
        for index, item in enumerate(topics, start=1)
    )


def _record_id(family_key: str, language: str, version: int) -> str:
    return hashlib.sha256(
        f"retrieval-v3-record:{family_key}:{language}:{version}".encode()
    ).hexdigest()[:24].upper()


def _section_key(family_key: str, chapter: int, section: int) -> str:
    return f"{family_key}/{chapter}.{section}"


def _body_text(
    family: PolicyFamily,
    language: str,
    chapter: int,
    section: int,
    version: int,
) -> tuple[str, str, str]:
    value = 17 + chapter * 5 + section * 3 + len(family.key) % 7
    if version == 2:
        value += 9
    days = 4 + chapter + section
    category = SECTION_TITLES[language][section - 1]
    if language == "en":
        paragraph = (
            f"This synthetic {family.topic[language]} rule defines {category.lower()} "
            f"for chapter {chapter}, section {chapter}.{section}. {family.owner[language]} "
            f"checks the request against the recorded schedule before work begins. "
            f"The review interval is {days} days, and the controlled value is {value} "
            f"units. Every exception needs a dated explanation, an assigned reviewer, "
            "and an entry in the local register. This fictional procedure has no effect "
            "outside this test corpus."
        )
        table_key = f"{category} interval"
        table_value = f"{days} days; limit {value} units"
    else:
        paragraph = (
            f"تحدد هذه القاعدة الاصطناعية الخاصة بـ{family.topic[language]} "
            f"أحكام {category} للفصل {chapter} والقسم {chapter}.{section}. "
            f"يتحقق {family.owner[language]} من الطلب وفق الجدول المسجل قبل بدء العمل. "
            f"مدة المراجعة {days} أيام والقيمة المحددة {value} وحدات. يحتاج كل استثناء "
            "إلى سبب مؤرخ ومراجع محدد وقيد في السجل المحلي. هذا الإجراء الخيالي مخصص "
            "لمجموعة الاختبار ولا ينطبق خارجها."
        )
        table_key = f"مدة {category}"
        table_value = f"{days} أيام؛ الحد {value} وحدة"
    detail = (
        f"Chapter {chapter} of {family.title[language]} uses a separate checkpoint "
        f"for {family.topic[language]}. The {family.owner[language]} records the "
        f"checkpoint with its section number {chapter}.{section} and retains the "
        f"supporting note for {days + 2} days. Draft and approved editions are "
        "synthetic examples; no real institution or procedure is represented."
        if language == "en"
        else (
            f"يستخدم الفصل {chapter} من {family.title[language]} نقطة تحقق مستقلة "
            f"بشأن {family.topic[language]}. يوثق {family.owner[language]} النقطة "
            f"مع رقم القسم {chapter}.{section} ويحفظ الملاحظة الداعمة {days + 2} يوما. "
            "الإصدارات المعتمدة والمسودات أمثلة اصطناعية ولا تمثل مؤسسة أو إجراء حقيقيا."
        )
    )
    return paragraph, detail, f"{table_key}|{table_value}"


def _write_policy_docx(
    path: Path,
    family: PolicyFamily,
    language: str,
    version: int,
) -> None:
    document = Document()
    status_text = "Approved edition" if version == 1 else "Draft edition"
    if language == "ar":
        status_text = "نسخة معتمدة" if version == 1 else "مسودة"
    document.add_heading(
        f"SYNTHETIC — {family.title[language]} — {status_text}",
        level=0,
    )
    for chapter in range(1, 5):
        chapter_title = CHAPTER_TITLES[language][chapter - 1]
        document.add_heading(
            (
                f"Chapter {chapter}: {chapter_title}"
                if language == "en"
                else f"الفصل {chapter}: {chapter_title}"
            ),
            level=1,
        )
        for section in range(1, 5):
            section_title = SECTION_TITLES[language][section - 1]
            document.add_heading(
                f"{chapter}.{section} {section_title}",
                level=2,
            )
            paragraph, detail, table_entry = _body_text(
                family,
                language,
                chapter,
                section,
                version,
            )
            document.add_paragraph(paragraph)
            document.add_paragraph(detail)
            table = document.add_table(rows=2, cols=2)
            table.style = "Table Grid"
            if language == "en":
                table.cell(0, 0).text = "Synthetic control"
                table.cell(0, 1).text = "Synthetic value"
            else:
                table.cell(0, 0).text = "ضابط اصطناعي"
                table.cell(0, 1).text = "قيمة اصطناعية"
            table_key, table_value = table_entry.split("|", maxsplit=1)
            table.cell(1, 0).text = table_key
            table.cell(1, 1).text = table_value
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)


def _query_text(
    *,
    query_language: str,
    topic: str,
    section: str,
    chapter: int,
    edition: str,
    edition_language: str,
    variant: int,
) -> str:
    template = QUESTION_TEMPLATES[query_language][variant % len(
        QUESTION_TEMPLATES[query_language]
    )]
    return template.format(
        topic=topic,
        section=section,
        chapter=chapter,
        edition=edition,
        edition_language=edition_language,
    )


def _build_questions(
    count_per_direction: int,
    *,
    offset: int,
    split: str,
) -> list[dict[str, Any]]:
    families = _families()
    questions: list[dict[str, Any]] = []
    for direction_index, (direction, query_language, target_language) in enumerate(
        DIRECTIONS
    ):
        for index in range(count_per_direction):
            case_index = index + offset
            family = families[(case_index * 5 + direction_index) % len(families)]
            chapter = case_index % 4 + 1
            section = (case_index // 4 + direction_index) % 4 + 1
            version = 1 + (case_index + direction_index) % 2
            record_id = _record_id(family.key, target_language, version)
            section_id = _section_key(family.key, chapter, section)
            edition = (
                "approved" if version == 1 else "draft"
            ) if query_language == "en" else (
                "المعتمدة" if version == 1 else "المسودة"
            )
            edition_language = (
                ("English" if target_language == "en" else "Arabic")
                if query_language == "en"
                else ("الإنجليزية" if target_language == "en" else "العربية")
            )
            query = _query_text(
                query_language=query_language,
                topic=family.topic[query_language],
                section=SECTION_TITLES[query_language][section - 1],
                chapter=chapter,
                edition=edition,
                edition_language=edition_language,
                variant=case_index + direction_index,
            )
            user = "reviewer" if family.role == "reviewer" else "staff"
            question_id = hashlib.sha256(
                f"retrieval-v3-question:{split}:{direction}:{case_index}:{query_language}".encode()
            ).hexdigest()[:16]
            questions.append(
                {
                    "id": question_id,
                    "direction": direction,
                    "language": query_language,
                    "query": query,
                    "expected_document_ids": [record_id],
                    "expected_section_ids": [section_id],
                    "target_languages": [target_language],
                    "user": user,
                    "expected_behavior": "retrieve",
                }
            )
    return questions


def _manifest_rows(root: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for family in _families():
        for language in ("ar", "en"):
            approved_id = _record_id(family.key, language, 1)
            for version in (1, 2):
                record_id = _record_id(family.key, language, version)
                relative_path = (
                    Path("policies")
                    / language
                    / f"{record_id}.docx"
                )
                _write_policy_docx(
                    root / relative_path,
                    family,
                    language,
                    version,
                )
                title_suffix = "Approved" if version == 1 else "Draft"
                if language == "ar":
                    title_suffix = "معتمدة" if version == 1 else "مسودة"
                rows.append(
                    {
                        "id": record_id,
                        "source": "shared",
                        "path": relative_path.as_posix(),
                        "title": f"Synthetic — {family.title[language]} — {title_suffix}",
                        "kind": "policy",
                        "department": family.department,
                        "status": "approved" if version == 1 else "draft",
                        "version": str(version),
                        "supersedes": "" if version == 1 else approved_id,
                        "date": "2026-01-15",
                        "due_date": "",
                        "reply_id": "",
                        "reply_required": "",
                        "allowed_users": "",
                        "allowed_roles": family.role,
                        "family": family.key,
                        "language": language,
                    }
                )
    return rows


def _write_jsonl(path: Path, questions: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for question in questions:
            handle.write(json.dumps(question, ensure_ascii=False) + "\n")


def generate_corpus(
    root: Path = CORPUS_ROOT,
    *,
    tuning_path: Path = TUNING_PATH,
    confirmation_path: Path = CONFIRMATION_PATH,
) -> CorpusFiles:
    root = root.resolve()
    marker = root / MARKER_NAME
    if root.exists() and any(root.iterdir()) and not marker.is_file():
        raise FileExistsError(
            "Refusing to overwrite an unmarked synthetic corpus directory."
        )
    root.mkdir(parents=True, exist_ok=True)
    marker.write_text("Generated synthetic retrieval corpus v3.\n", encoding="utf-8")
    rows = _manifest_rows(root)
    with (root / "manifest.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    tuning = _build_questions(15, offset=0, split="tuning")
    confirmation = _build_questions(5, offset=15, split="confirmation")
    _write_jsonl(tuning_path, tuning)
    _write_jsonl(confirmation_path, confirmation)
    return CorpusFiles(
        root=root,
        tuning_path=tuning_path,
        confirmation_path=confirmation_path,
        document_count=len(rows),
        tuning_count=len(tuning),
        confirmation_count=len(confirmation),
    )


def main() -> None:
    files = generate_corpus()
    print(
        json.dumps(
            {
                "documents": files.document_count,
                "tuning_questions": files.tuning_count,
                "confirmation_questions": files.confirmation_count,
                "output": "git-ignored synthetic corpus",
            }
        )
    )


if __name__ == "__main__":
    main()
