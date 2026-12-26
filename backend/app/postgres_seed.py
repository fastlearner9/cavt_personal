from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.config import require_demo_password, settings
from app.database import get_engine
from app.models import (
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
    Role,
    User,
)
from app.security import hash_password
from app.synthetic_corpus import generate
from app.text_normalization import normalize_arabic


def seed() -> dict:
    if settings.demo_mode:
        raise RuntimeError("PostgreSQL seed refuses DEMO_MODE=true.")
    demo_password = require_demo_password()
    engine = get_engine()
    records = generate()
    logical_document_ids = {
        record["external_id"]: uuid4()
        for record in records
    }
    for record in records:
        supersedes_id = record.get("supersedes_id")
        if supersedes_id:
            if supersedes_id not in logical_document_ids:
                raise ValueError(
                    f"Unknown superseded synthetic record: {supersedes_id}"
                )
            logical_document_ids[record["external_id"]] = (
                logical_document_ids[supersedes_id]
            )
    baseline_users = {"cavt-staff", "cavt-reviewer"}
    restricted_ids = [
        record["external_id"]
        for record in records
        if not baseline_users.issubset(record["acl"]["users"])
    ]
    adapter = MultilingualE5QueryEmbeddingAdapter()

    with Session(engine) as session, session.begin():
        synthetic_ids = [record["external_id"] for record in records]
        synthetic_documents = session.scalars(
            select(Document).where(Document.source_record_id.in_(synthetic_ids))
        ).all()
        synthetic_document_ids = [document.id for document in synthetic_documents]
        if synthetic_document_ids:
            session.execute(
                delete(Chunk).where(Chunk.document_id.in_(synthetic_document_ids))
            )
            session.execute(
                delete(DocumentPage).where(
                    DocumentPage.document_id.in_(synthetic_document_ids)
                )
            )
            session.execute(
                delete(DocumentACL).where(
                    DocumentACL.document_id.in_(synthetic_document_ids)
                )
            )
            session.execute(
                delete(DocumentRoleACL).where(
                    DocumentRoleACL.document_id.in_(synthetic_document_ids)
                )
            )
            session.execute(
                delete(Document).where(Document.id.in_(synthetic_document_ids))
            )

        staff_role = session.scalar(select(Role).where(Role.name == "staff"))
        reviewer_role = session.scalar(select(Role).where(Role.name == "reviewer"))
        if staff_role is None:
            staff_role = Role(name="staff")
        if reviewer_role is None:
            reviewer_role = Role(name="reviewer")

        staff = session.scalar(select(User).where(User.username == "cavt-staff"))
        staff_two = session.scalar(select(User).where(User.username == "cavt-staff-two"))
        reviewer = session.scalar(select(User).where(User.username == "cavt-reviewer"))
        load_observer = session.scalar(
            select(User).where(User.username == "cavt-load-observer")
        )
        if staff is None:
            staff = User(
                username="cavt-staff",
                password_hash=hash_password(demo_password),
                is_active=True,
            )
            staff.roles.append(staff_role)
            session.add(staff)
        if staff_two is None:
            staff_two = User(
                username="cavt-staff-two",
                password_hash=hash_password(demo_password),
                is_active=True,
            )
            staff_two.roles.append(staff_role)
            session.add(staff_two)
        if reviewer is None:
            reviewer = User(
                username="cavt-reviewer",
                password_hash=hash_password(demo_password),
                is_active=True,
            )
            reviewer.roles.append(reviewer_role)
            session.add(reviewer)
        if load_observer is None:
            load_observer = User(
                username="cavt-load-observer",
                password_hash=hash_password(demo_password),
                full_name="Synthetic Load Observer",
                is_active=True,
            )
            session.add(load_observer)
        session.flush()
        for user in (staff, staff_two, reviewer, load_observer):
            user.password_hash = hash_password(demo_password)

        for user, role in (
            (staff, staff_role),
            (staff_two, staff_role),
            (reviewer, reviewer_role),
        ):
            if role not in user.roles:
                user.roles.append(role)

        passages = []
        for record in records:
            passages.append(
                f"{record['title']}\n{record['body']}"
            )
        embeddings = adapter.embed_passages(passages)

        created = 0
        documents_by_external_id: dict[str, Document] = {}
        for record, embedding in zip(records, embeddings):
            existing = session.scalar(
                select(Document).where(
                    Document.source == record["source"],
                    Document.source_record_id == record["external_id"],
                    Document.version == record["version"],
                )
            )
            if existing is not None:
                continue

            record_date = date.fromisoformat(record["date"])
            due_date = (
                date.fromisoformat(record["due_date"])
                if record["due_date"]
                else None
            )
            document = Document(
                source=record["source"],
                source_record_id=record["external_id"],
                reference=record["external_id"],
                family="synthetic-mvp",
                language=record["language"],
                status=record["status"],
                date=record_date,
                kind=record["doc_type"],
                logical_document_id=logical_document_ids[
                    record["external_id"]
                ],
                title=record["title"],
                document_type=record["doc_type"],
                owner_id=staff.id,
                department=record["department"],
                partner=record["partner"],
                version=record["version"],
                original_filename=f"{record['external_id']}.pdf",
                reply_required=record["reply_required"],
                due_date=due_date,
                content_hash=record["content_hash"],
                ingestion_status="success",
            )
            session.add(document)
            session.flush()
            documents_by_external_id[record["external_id"]] = document

            session.add(
                DocumentPage(
                    document_id=document.id,
                    page_number=1,
                    original_text=record["body"],
                    weak_ocr=False,
                    ocr_confidence=1.0,
                )
            )
            normalized = (
                normalize_arabic(record["body"])
                if record["language"] == "ar"
                else record["body"].casefold()
            )
            title_and_body = f"{record['title']}\n{record['body']}"
            normalized_search_text = (
                normalize_arabic(title_and_body)
                if record["language"] == "ar"
                else title_and_body.casefold()
            )
            session.add(
                Chunk(
                    document_id=document.id,
                    page_number=1,
                    chunk_index=0,
                    original_text=record["body"],
                    normalized_text=normalized,
                    normalized_search_text=normalized_search_text,
                    embedding_384=embedding,
                    embedding_model=adapter.model_name,
                    weak_ocr=False,
                    locator=record["locator"],
                )
            )

            for username in record["acl"]["users"]:
                acl_user = session.scalar(
                    select(User).where(User.username == username)
                )
                if acl_user is None:
                    raise ValueError(f"Synthetic ACL user is missing: {username}")
                session.add(
                    DocumentACL(
                        document_id=document.id,
                        user_id=acl_user.id,
                        permission="read",
                    )
                )
            for role_name in record["acl"]["roles"]:
                acl_role = session.scalar(
                    select(Role).where(Role.name == role_name)
                )
                if acl_role is None:
                    raise ValueError(f"Synthetic ACL role is missing: {role_name}")
                session.add(
                    DocumentRoleACL(
                        document_id=document.id,
                        role_id=acl_role.id,
                        permission="read",
                    )
                )
            if set(record["acl"]["users"]) == {"cavt-staff", "cavt-reviewer"}:
                for role_name in ("staff", "reviewer"):
                    acl_role = session.scalar(
                        select(Role).where(Role.name == role_name)
                    )
                    if acl_role is None:
                        raise ValueError(
                            f"Synthetic normal-record ACL role is missing: {role_name}"
                        )
                    session.add(
                        DocumentRoleACL(
                            document_id=document.id,
                            role_id=acl_role.id,
                            permission="read",
                        )
                    )
            created += 1

        for record in records:
            supersedes_id = record.get("supersedes_id")
            if not supersedes_id:
                continue
            current_document = documents_by_external_id.get(
                record["external_id"]
            )
            superseded_document = documents_by_external_id.get(supersedes_id)
            if current_document is None or superseded_document is None:
                raise ValueError(
                    "Synthetic version history is missing a linked document."
                )
            current_document.supersedes_document_id = superseded_document.id

            current_user_acls = session.scalars(
                select(DocumentACL).where(
                    DocumentACL.document_id == current_document.id
                )
            ).all()
            current_user_ids = {acl.user_id for acl in current_user_acls}
            for inherited_acl in session.scalars(
                select(DocumentACL).where(
                    DocumentACL.document_id == superseded_document.id
                )
            ):
                if inherited_acl.user_id not in current_user_ids:
                    session.add(
                        DocumentACL(
                            document_id=current_document.id,
                            user_id=inherited_acl.user_id,
                            permission=inherited_acl.permission,
                        )
                    )

            current_role_acls = session.scalars(
                select(DocumentRoleACL).where(
                    DocumentRoleACL.document_id == current_document.id
                )
            ).all()
            current_role_ids = {acl.role_id for acl in current_role_acls}
            for inherited_acl in session.scalars(
                select(DocumentRoleACL).where(
                    DocumentRoleACL.document_id == superseded_document.id
                )
            ):
                if inherited_acl.role_id not in current_role_ids:
                    session.add(
                        DocumentRoleACL(
                            document_id=current_document.id,
                            role_id=inherited_acl.role_id,
                            permission=inherited_acl.permission,
                        )
                    )

        observer_document = session.scalar(
            select(Document).where(Document.source_record_id == "SYN-001")
        )
        if observer_document is None:
            raise ValueError("Synthetic load-observer document is missing: SYN-001")
        observer_acl = session.scalar(
            select(DocumentACL).where(
                DocumentACL.document_id == observer_document.id,
                DocumentACL.user_id == load_observer.id,
                DocumentACL.permission == "read",
            )
        )
        if observer_acl is None:
            session.add(
                DocumentACL(
                    document_id=observer_document.id,
                    user_id=load_observer.id,
                    permission="read",
                )
            )

    with Session(engine) as session:
        counts = {
            "documents": session.query(Document).count(),
            "chunks": session.query(Chunk).count(),
            "restricted_documents": session.query(Document).filter(
                Document.source_record_id.in_(restricted_ids)
            ).count(),
            "created_or_updated": created,
        }
    return counts


if __name__ == "__main__":
    print(seed())
