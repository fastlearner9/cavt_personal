import json
from pathlib import Path
from typing import Any

from app.synthetic_corpus import generate


MANIFEST_PATH = (
    Path(__file__).resolve().parents[1]
    / "eval"
    / "questions_judging_v1.jsonl"
)

_USE_CASE_SPECS = {
    "latest": [
        ("en", "Which purchasing procedure is the current approved version?", "SYN-001"),
        ("ar", "ما إجراء المشتريات المعتمد حاليًا؟", "SYN-001"),
        ("en", "What checks does the current procurement procedure require?", "SYN-001"),
        ("ar", "ما الفحوصات المطلوبة قبل إيداع طلب الشراء؟", "SYN-001"),
        ("en", "Which version replaced the earlier procurement procedure?", "SYN-001"),
        ("ar", "ما إصدار إجراء المشتريات الحالي مقارنة بالنسخة السابقة؟", "SYN-001"),
        ("en", "Which office receives completed procurement records?", "SYN-001"),
        ("ar", "إلى أي مكتب تحفظ سجلات المشتريات المكتملة؟", "SYN-001"),
        ("en", "How should a supplier be checked under the current procedure?", "SYN-001"),
        ("ar", "كيف يتم التحقق من الموردين في الإجراء الحالي؟", "SYN-001"),
    ],
    "partner": [
        ("en", "How often does the signed Partner Delta agreement require service summaries?", "SYN-121"),
        ("ar", "كم مرة يتعين تقديم ملخصات الخدمة في اتفاقية الشريك دلتا؟", "SYN-121"),
        ("en", "What review period is stated in the Partner Delta agreement?", "SYN-121"),
        ("ar", "ما مهلة المراجعة المحددة في اتفاقية الشريك دلتا؟", "SYN-121"),
        ("en", "What schedule did the 18 April Partner Delta minutes confirm?", "SYN-122"),
        ("ar", "ما جدول التقارير الذي أكده محضر اجتماع 18 أبريل؟", "SYN-122"),
        ("en", "Who was assigned to circulate the review calendar in the minutes?", "SYN-122"),
        ("ar", "من كُلّف بتعميم تقويم المراجعة في المحضر؟", "SYN-122"),
        ("en", "When did Partner Delta acknowledge receiving the review calendar?", "SYN-123"),
        ("ar", "متى أكد الشريك دلتا استلام تقويم المراجعة؟", "SYN-123"),
    ],
    "filing": [
        ("en", "Which folder is specified for completed training reports?", "SYN-118"),
        ("ar", "ما المجلد المحدد لتقارير التدريب المكتملة؟", "SYN-118"),
        ("en", "What category should a training report use under the filing guide?", "SYN-118"),
        ("ar", "ما التصنيف الذي يحدده دليل الإيداع لتقرير التدريب؟", "SYN-118"),
        ("en", "Which department and owner are listed for training reports?", "SYN-118"),
        ("ar", "ما الإدارة والمالك المذكوران لتقارير التدريب؟", "SYN-118"),
        ("en", "Which tag accompanies a report filed under the training guide?", "SYN-118"),
        ("ar", "ما الوسم المستخدم عند إيداع التقرير وفق دليل التدريب؟", "SYN-118"),
        ("en", "Where does the approved filing guide place workshop reports?", "SYN-118"),
        ("ar", "أين يضع دليل الإيداع المعتمد تقارير ورش العمل؟", "SYN-118"),
    ],
    "followup": [
        ("en", "Which correspondence item has a reply due on 15 August?", "SYN-012"),
        ("ar", "أي مراسلة لها رد مطلوب في 15 أغسطس؟", "SYN-012"),
        ("en", "What does the record say about the response to the August request?", "SYN-012"),
        ("ar", "ماذا يذكر السجل عن الرد على طلب أغسطس؟", "SYN-012"),
        ("en", "Which facilities message has no linked response?", "SYN-124"),
        ("ar", "أي مراسلة للمرافق لا يوجد لها رد مرتبط؟", "SYN-124"),
        ("en", "Is the vehicle-access follow-up confirmed as closed?", "SYN-124"),
        ("ar", "هل تأكد إغلاق متابعة تصريح دخول المركبة؟", "SYN-124"),
        ("en", "Which outstanding correspondence has an uncertain status?", "SYN-124"),
        ("ar", "ما المراسلة المعلقة التي لا تزال حالة متابعتها غير مؤكدة؟", "SYN-124"),
    ],
}

_CONFLICT_AND_HISTORY_SPECS = [
    ("en", "Compare the draft procurement entry with the superseded decision.", "staff-two", "conflict", ["SYN-117", "SYN-119"]),
    ("ar", "قارن بين سجل المشتريات المسودة والقرار المستبدل.", "staff-two", "conflict", ["SYN-117", "SYN-119"]),
    ("en", "What requirement appeared in the superseded procurement procedure, version 2?", "staff", "superseded", ["SYN-125"]),
    ("ar", "ما المتطلب الوارد في إجراء المشتريات السابق، الإصدار الثاني؟", "staff", "superseded", ["SYN-125"]),
    ("en", "Which supplier-check step belonged to the old superseded procedure?", "staff", "superseded", ["SYN-125"]),
    ("ar", "ما خطوة التحقق من المورد التي وردت في الإجراء السابق المستبدل؟", "staff", "superseded", ["SYN-125"]),
    ("en", "What office did procurement version 2 name for completed records?", "staff", "superseded", ["SYN-125"]),
    ("ar", "ما المكتب الذي حدده الإصدار الثاني للسجلات المكتملة؟", "staff", "superseded", ["SYN-125"]),
    ("en", "Which archived procedure is explicitly marked as no longer current?", "staff", "superseded", ["SYN-125"]),
    ("ar", "أي إجراء مؤرشف موضح بأنه لم يعد ساريًا؟", "staff", "superseded", ["SYN-125"]),
]

_UNANSWERABLE_SPECS = [
    ("en", "What insurance policy number is printed in the Partner Delta agreement?"),
    ("ar", "ما رقم بوليصة التأمين المطبوع في اتفاقية الشريك دلتا؟"),
    ("en", "What exact monetary ceiling does the current procurement procedure set?"),
    ("ar", "ما الحد المالي الدقيق الذي يحدده إجراء المشتريات الحالي؟"),
    ("en", "Which personal phone number is listed for the Programs Office owner?"),
    ("ar", "ما رقم الهاتف الشخصي لمالك الملف في إدارة البرامج؟"),
    ("en", "What vehicle registration number appears in the facilities correspondence?"),
    ("ar", "ما رقم تسجيل المركبة الوارد في مراسلة المرافق؟"),
    ("en", "What penalty amount applies if Partner Delta misses a quarterly report?"),
    ("ar", "ما قيمة الغرامة عند تأخر الشريك دلتا عن التقرير الربع سنوي؟"),
    ("en", "Which named employee approved the nonexistent 90-day review extension?"),
    ("ar", "من الموظف الذي وافق على تمديد مراجعة مدته 90 يومًا؟"),
    ("en", "What confidential classification is assigned to every training report?"),
    ("ar", "ما تصنيف السرية المعين لجميع تقارير التدريب؟"),
    ("en", "What is the bank account number for the procurement supplier?"),
    ("ar", "ما رقم الحساب البنكي لمورد المشتريات؟"),
    ("en", "Which signed document sets a 365-day response deadline for the vehicle permit?"),
    ("ar", "أي وثيقة موقعة تحدد مهلة رد 365 يومًا لتصريح المركبة؟"),
    ("en", "What exact street address was agreed with Partner Delta?"),
    ("ar", "ما عنوان الشارع الدقيق الذي اتُفق عليه مع الشريك دلتا؟"),
]


def _record_is_readable(record: dict[str, Any], username: str) -> bool:
    role_by_user = {
        "staff": "staff",
        "staff-two": "staff",
        "reviewer": "reviewer",
    }
    return (
        f"cavt-{username}" in record["acl"]["users"]
        or role_by_user[username] in record["acl"]["roles"]
    )


def _question(
    *,
    question_id: str,
    category: str,
    user: str,
    language: str,
    query: str,
    expected_ids: list[str],
    behavior: str,
    target_ids: list[str] | None = None,
    records: dict[str, dict[str, Any]],
    held_out: bool,
) -> dict[str, Any]:
    evidence_ids = [*expected_ids, *(target_ids or [])]
    cross_language = any(
        records[document_id]["language"] != language
        for document_id in evidence_ids
    )
    return {
        "id": question_id,
        "category": category,
        "user": user,
        "language": language,
        "query": query,
        "expected_document_ids": expected_ids,
        "target_document_ids": target_ids or [],
        "expected_behavior": behavior,
        "cross_language": cross_language,
        "held_out": held_out,
        "synthetic": True,
    }


def build_questions() -> list[dict[str, Any]]:
    corpus = generate()
    records = {record["external_id"]: record for record in corpus}
    groups: list[list[dict[str, Any]]] = []
    sequence = 1

    for category, specs in _USE_CASE_SPECS.items():
        group = []
        for index, (language, query, expected_id) in enumerate(specs):
            group.append(
                _question(
                    question_id=f"JDG-{sequence:03d}",
                    category=category,
                    user="staff",
                    language=language,
                    query=query,
                    expected_ids=[expected_id],
                    behavior="cite",
                    records=records,
                    held_out=index >= 7,
                )
            )
            sequence += 1
        groups.append(group)

    group = []
    for index, (language, query, user, behavior, expected_ids) in enumerate(
        _CONFLICT_AND_HISTORY_SPECS
    ):
        group.append(
            _question(
                question_id=f"JDG-{sequence:03d}",
                category="conflict" if behavior == "conflict" else "superseded",
                user=user,
                language=language,
                query=query,
                expected_ids=expected_ids,
                behavior=behavior,
                records=records,
                held_out=index >= 7,
            )
        )
        sequence += 1
    groups.append(group)

    restricted_records = [
        record
        for record in corpus
        if not {"cavt-staff", "cavt-reviewer"}.issubset(
            set(record["acl"]["users"])
        )
    ]
    if len(restricted_records) != 15:
        raise ValueError(
            f"Expected 15 restricted synthetic records, found "
            f"{len(restricted_records)}."
        )

    group = []
    for record_index, record in enumerate(restricted_records):
        unauthorized = [
            user
            for user in ("staff", "staff-two", "reviewer")
            if not _record_is_readable(record, user)
        ]
        if not unauthorized:
            raise ValueError(
                f"Restricted test record has no unauthorized user: "
                f"{record['external_id']}."
            )
        for language_index, language in enumerate(("en", "ar")):
            question_index = record_index * 2 + language_index
            user = unauthorized[language_index % len(unauthorized)]
            query = (
                f"What does restricted record {record['external_id']} state?"
                if language == "en"
                else f"ماذا يذكر السجل المقيّد {record['external_id']}؟"
            )
            group.append(
                _question(
                    question_id=f"JDG-{sequence:03d}",
                    category="restricted",
                    user=user,
                    language=language,
                    query=query,
                    expected_ids=[],
                    target_ids=[record["external_id"]],
                    behavior="restricted",
                    records=records,
                    held_out=question_index >= 21,
                )
            )
            sequence += 1
    groups.append(group)

    group = []
    for index, (language, query) in enumerate(_UNANSWERABLE_SPECS):
        group.append(
            _question(
                question_id=f"JDG-{sequence:03d}",
                category="unanswerable",
                user="staff",
                language=language,
                query=query,
                expected_ids=[],
                behavior="unanswerable",
                records=records,
                held_out=index >= 14,
            )
        )
        sequence += 1
    groups.append(group)

    questions = [question for group in groups for question in group]
    if len(questions) != 100:
        raise ValueError(f"Expected 100 questions, found {len(questions)}.")
    return questions


def write_manifest(path: Path = MANIFEST_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as output:
        for question in build_questions():
            output.write(json.dumps(question, ensure_ascii=False) + "\n")
    return path


if __name__ == "__main__":
    print(write_manifest())
