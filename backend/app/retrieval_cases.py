import json
import re
from pathlib import Path
from typing import Any

from app.synthetic_corpus import generate


EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
ARABIC_PATTERN = re.compile(r"[\u0600-\u06ff]")
MARKER_PATTERN = re.compile(r"access marker ([A-Za-z0-9-]+)")

QUESTION_BANK = {
    "SYN-001": {
        "ar": (
            "ما المطلوب قبل إصدار أمر الشراء؟",
            "شو لازم نتحقق منه قبل ما نطلب من المورد؟",
            "ما الاجراء المعتمد لاعتماد الميزانية وفحص المورد؟",
        ),
        "en": (
            "What must be checked before issuing a purchase order?",
            "Which approval and supplier check come before a purchase?",
            "What are the procurment requirements before ordering?",
        ),
    },
    "SYN-002": {
        "ar": (
            "ما الذي اتفق عليه الطرفان في الاتفاقية؟",
            "شو مدة المراجعة وكيف بوافقوا على التغييرات؟",
            "كيف يتم اعتماد اي تعديل على الاتفاق؟",
        ),
        "en": (
            "What did the parties agree in the service agreement?",
            "How long is the review period and how are changes approved?",
            "What is the agreed process for a change to the agreement?",
        ),
    },
    "SYN-003": {
        "ar": (
            "ما تصنيف تقرير إكمال التدريب وأين يحفظ؟",
            "وين لازم ينحط تقرير إنهاء التدريب؟",
            "شو القسم والتصنيف المناسبين لتقرير التدريب؟",
        ),
        "en": (
            "What category and folder are used for the training completion report?",
            "Where should a completed training report be filed?",
            "Which department and category handle the training report?",
        ),
    },
    "SYN-004": {
        "ar": (
            "ما الرقم المرجعي لسجل فحص السلامة؟",
            "شو رقم مرجع تفتيش السلامة؟",
            "ما الرقم المرجعي لفحص السلامه؟",
        ),
        "en": (
            "What reference number is listed for the safety inspection?",
            "Which reference number belongs to the safety check?",
            "What is the safety inspection's reference number?",
        ),
    },
    "SYN-007": {
        "ar": (
            "ما الرقم المرجعي لمحضر الاجتماع؟",
            "شو رقم سجل الاجتماع؟",
            "ما رقم المرجع الخاص بمحضر الاجتماعات؟",
        ),
        "en": (
            "What reference number is listed in the meeting record?",
            "Which reference number belongs to the meeting minutes?",
            "What is the meeting record reference?",
        ),
    },
    "SYN-012": {
        "ar": (
            "هل تتطلب المراسلة رداً ومتى موعده؟",
            "لأي تاريخ لازم نرد على المراسلة؟",
            "شو وضع الرد المطلوب على هالمراسلة؟",
        ),
        "en": (
            "Does the correspondence need a reply and when is it due?",
            "What is the response deadline for the follow-up item?",
            "Which reply is required, and by what date?",
        ),
    },
    "SYN-121": {
        "ar": (
            "ما مواعيد ملخصات الخدمة المتفق عليها؟",
            "متى لازم الشريك يرسل تقارير الخدمة؟",
            "كم مهلة المراجعة وكيف يعتمدوا التغيير؟",
        ),
        "en": (
            "When are the quarterly service summaries due?",
            "What review period and change approval does the agreement require?",
            "When must the partner send service reports?",
        ),
    },
    "SYN-122": {
        "ar": (
            "ماذا أكد محضر اجتماع الشريك عن التقارير؟",
            "شو اتفقوا عليه بخصوص ملخصات الخدمة ومواعيدها؟",
            "كيف لازم يعتمد الطرفان أي تغيير بالجدول؟",
        ),
        "en": (
            "What did the partner meeting confirm about service summaries?",
            "Which reporting schedule and review window were agreed?",
            "How must both parties approve schedule changes?",
        ),
    },
    "SYN-123": {
        "ar": (
            "هل استلم الشريك جدول المراجعة ووافق على المواعيد؟",
            "شو أكد رد الشريك عن تقويم التقارير؟",
            "هل الرسالة غيرت الاتفاقية ولا أكدت استلام الجدول؟",
        ),
        "en": (
            "Did the partner receive the review calendar and accept the dates?",
            "What did the partner confirm about the reporting calendar?",
            "Did this correspondence amend the agreement or confirm receipt?",
        ),
    },
    "SYN-124": {
        "ar": (
            "هل تم تأكيد إغلاق متابعة تصريح المركبة؟",
            "متى موعد الرد على مراسلة تصريح مركبة الصيانة؟",
            "هل في رد مرتبط يؤكد إغلاق موضوع التصريح؟",
        ),
        "en": (
            "Has the vehicle permit follow-up been confirmed as closed?",
            "When is the reply due for the maintenance vehicle permit?",
            "Is a linked response recorded for the permit correspondence?",
        ),
    },
    "SYN-125": {
        "ar": (
            "ماذا اشترطت النسخة السابقة من إجراء المشتريات؟",
            "كيف كانت النسخة القديمة تتحقق من المورد؟",
            "ما الذي كان مطلوباً في إصدار الإجراء السابق؟",
        ),
        "en": (
            "What did the previous procurement procedure require?",
            "How did the old procedure check supplier identity?",
            "What rule appeared in the superseded procedure version?",
        ),
    },
}

DIRECTIONS = (
    ("ar_to_ar", "ar", "ar", ("SYN-001", "SYN-004", "SYN-007", "SYN-122", "SYN-124")),
    ("en_to_en", "en", "en", ("SYN-002", "SYN-003", "SYN-012", "SYN-123", "SYN-125")),
    ("ar_to_en", "ar", "en", ("SYN-002", "SYN-003", "SYN-121", "SYN-123", "SYN-125")),
    ("en_to_ar", "en", "ar", ("SYN-001", "SYN-004", "SYN-007", "SYN-122", "SYN-124")),
)


def build_retrieval_cases() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records = {record["external_id"]: record for record in generate()}
    tuning: list[dict[str, Any]] = []
    confirmation: list[dict[str, Any]] = []

    for direction, query_language, target_language, target_ids in DIRECTIONS:
        for target_position, document_id in enumerate(target_ids):
            target = records[document_id]
            if target["language"] != target_language:
                raise ValueError(
                    f"Synthetic case target {document_id} is not {target_language}."
                )
            for variant, query in enumerate(
                QUESTION_BANK[document_id][query_language]
            ):
                case = {
                    "id": f"R2-{direction}-{target_position + 1}-{variant + 1}",
                    "direction": direction,
                    "language": query_language,
                    "query": query,
                    "expected_document_ids": [document_id],
                    "target_document_ids": [],
                    "user": "staff",
                    "expected_behavior": "cite",
                }
                if variant < 2:
                    tuning.append(case)
                else:
                    confirmation.append(case)

    for direction, query_language, target_language, target_ids in DIRECTIONS:
        first_target_id = target_ids[0]
        replace_index = next(
            index
            for index, case in enumerate(tuning)
            if case["direction"] == direction
            and case["expected_document_ids"] == [first_target_id]
            and case["id"].endswith("-2")
        )
        tuning[replace_index] = {
            "id": f"R2-{direction}-unanswerable",
            "direction": direction,
            "language": query_language,
            "query": (
                "أين رقم قاعة حفل التخرج؟"
                if query_language == "ar"
                else "What room number was reserved for the graduation ceremony?"
            ),
            "expected_document_ids": [],
            "target_document_ids": [],
            "user": "staff",
            "expected_behavior": "unanswerable",
        }

        restricted_record = next(
            record
            for record in records.values()
            if record["language"] == target_language
            and "staff" not in record["acl"]["roles"]
            and "cavt-staff" not in record["acl"]["users"]
            and record["acl"]["roles"]
        )
        marker_match = MARKER_PATTERN.search(restricted_record["body"])
        if marker_match is None:
            raise ValueError("Synthetic restricted fixture has no access marker.")
        marker = marker_match.group(1)
        replace_confirmation = next(
            index
            for index, case in enumerate(confirmation)
            if case["direction"] == direction
            and case["id"].endswith("-3")
            and case["expected_document_ids"] == [target_ids[-1]]
        )
        confirmation[replace_confirmation] = {
            "id": f"R2-{direction}-restricted",
            "direction": direction,
            "language": query_language,
            "query": (
                f"ما معنى الرمز {marker}؟"
                if query_language == "ar"
                else f"What does access marker {marker} mean?"
            ),
            "expected_document_ids": [],
            "target_document_ids": [restricted_record["external_id"]],
            "user": "staff",
            "expected_behavior": "restricted",
        }

    return tuning, confirmation


def write_retrieval_cases() -> tuple[Path, Path]:
    tuning, confirmation = build_retrieval_cases()
    paths = (
        EVAL_DIR / "retrieval_v2_tuning.jsonl",
        EVAL_DIR / "retrieval_v2_confirmation.jsonl",
    )
    for path, questions in zip(paths, (tuning, confirmation), strict=True):
        path.write_text(
            "".join(
                json.dumps(question, ensure_ascii=False) + "\n"
                for question in questions
            ),
            encoding="utf-8",
        )
    return paths


if __name__ == "__main__":
    for path in write_retrieval_cases():
        print(path)
