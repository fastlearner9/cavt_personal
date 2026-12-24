import secrets
import sys
from datetime import date

from sqlalchemy import inspect, select

from app.config import settings
from app.database import get_engine
from app.models import (
    Base,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    Role,
    User,
)
from app.security import hash_password


SYNTHETIC_RECORDS = (
    {
        "reference": "DEMO-PROC-001",
        "title": "Synthetic records access procedure",
        "kind": "procedure",
        "status": "approved",
        "language": "en",
        "text": (
            "Approved procedure: staff may request access to a shared record "
            "from the records office. The records office must verify the "
            "requester's role and grant read access before retrieval."
        ),
    },
    {
        "reference": "DEMO-PROC-002",
        "title": "إجراء مراجعة السجلات التجريبي",
        "kind": "procedure",
        "status": "approved",
        "language": "ar",
        "text": (
            "الإجراء المعتمد: يجب على مسؤول السجلات التحقق من صلاحية المستخدم "
            "قبل منح إذن قراءة السجل. لا يجوز عرض السجلات المقيدة للمستخدمين "
            "غير المصرح لهم."
        ),
    },
    {
        "reference": "DEMO-AGR-001",
        "title": "Synthetic partner agreement timeline",
        "kind": "agreement",
        "status": "active",
        "language": "en",
        "date": date(2026, 1, 15),
        "due_date": date(2027, 6, 15),
        "text": (
            "Synthetic agreement timeline: the pilot agreement was signed "
            "on 2026-01-15, the first review is due 2027-06-15, and renewal "
            "requires a reviewer decision before 2027-12-01."
        ),
    },
    {
        "reference": "DEMO-REPORT-001",
        "title": "Synthetic training completion report",
        "kind": "report",
        "status": "submitted",
        "language": "en",
        "date": date(2026, 8, 15),
        "due_date": date(2027, 8, 15),
        "text": (
            "Synthetic training report: 24 fictional participants completed "
            "the records orientation. Follow-up review is due 2027-08-15."
        ),
    },
    {
        "reference": "DEMO-GUIDE-001",
        "title": "Synthetic filing guide",
        "kind": "guide",
        "status": "approved",
        "language": "en",
        "text": (
            "Filing rule: training completion reports belong in "
            "/Demo/Training/Reports. Use category Training, department "
            "Programs, and tag training-report."
        ),
    },
    {
        "reference": "DEMO-RESTRICTED-001",
        "title": "Synthetic restricted reviewer-only record",
        "kind": "memo",
        "status": "restricted",
        "language": "en",
        "reviewer_only": True,
        "text": (
            "Synthetic restricted test content: RESTRICTED-DEMO-CANARY. "
            "This fictional record is granted only to the reviewer account."
        ),
    },
)


def main() -> None:
    if not settings.demo_mode:
        raise SystemExit("Set DEMO_MODE=true before initializing the local demo.")
    if (
        settings.database_url is None
        or not settings.database_url.get_secret_value().startswith("sqlite")
    ):
        raise SystemExit(
            "The demo initializer requires a SQLite DATABASE_URL. "
            "It will not initialize a PostgreSQL database."
        )
    if (
        settings.jwt_secret_key is None
        or not settings.jwt_secret_key.get_secret_value().strip()
    ):
        raise SystemExit("Set a non-empty local JWT_SECRET_KEY before initializing.")

    engine = get_engine()
    existing = inspect(engine)
    if existing.has_table("users"):
        with engine.connect() as connection:
            if connection.scalar(select(User.id).limit(1)) is not None:
                raise SystemExit(
                    "This demo database already contains users; refusing to overwrite it."
                )
    Base.metadata.create_all(engine)

    staff_password = secrets.token_urlsafe(18)
    reviewer_password = secrets.token_urlsafe(18)

    from sqlalchemy.orm import Session

    with Session(engine) as session, session.begin():
        staff_role = Role(name="staff", description="Synthetic demo staff")
        reviewer_role = Role(name="reviewer", description="Synthetic demo reviewer")
        staff = User(
            username="demo-staff",
            password_hash=hash_password(staff_password),
            full_name="Synthetic Demo Staff",
            is_active=True,
        )
        reviewer = User(
            username="demo-reviewer",
            password_hash=hash_password(reviewer_password),
            full_name="Synthetic Demo Reviewer",
            is_active=True,
        )
        staff.roles.append(staff_role)
        reviewer.roles.append(reviewer_role)
        session.add_all([staff, reviewer])
        session.flush()

        for index, record in enumerate(SYNTHETIC_RECORDS):
            document = Document(
                source="shared",
                source_record_id=record["reference"],
                reference=record["reference"],
                family="synthetic-demo",
                language=record["language"],
                status=record["status"],
                date=record.get("date"),
                kind=record["kind"],
                title=record["title"],
                document_type=record["kind"],
                owner_id=staff.id,
                version="1",
                due_date=record.get("due_date"),
                ingestion_status="success",
            )
            session.add(document)
            session.flush()
            page_number = 1
            session.add(
                DocumentPage(
                    document_id=document.id,
                    page_number=page_number,
                    original_text=record["text"],
                    weak_ocr=False,
                )
            )
            vector = [0.0] * 384
            vector[index] = 1.0
            session.add(
                Chunk(
                    document_id=document.id,
                    page_number=page_number,
                    chunk_index=0,
                    original_text=record["text"],
                    normalized_text=record["text"].casefold(),
                    embedding_384=vector,
                    weak_ocr=False,
                )
            )
            readers = [reviewer] if record.get("reviewer_only") else [staff, reviewer]
            session.add_all(
                DocumentACL(
                    document_id=document.id,
                    user_id=reader.id,
                    permission="read",
                )
                for reader in readers
            )

    print("Synthetic local demo database initialized.")
    print("Staff  username: demo-staff")
    print(f"Staff  password: {staff_password}")
    print("Review username: demo-reviewer")
    print(f"Review password: {reviewer_password}")
    print("Save these generated passwords now; they will not be printed again.")
    print("All six demo records are synthetic; one canary record is reviewer-only.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Demo initialization failed: {error}", file=sys.stderr)
        raise
