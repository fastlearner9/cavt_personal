import json
from collections import defaultdict
from collections.abc import Sequence

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    DocumentRoleACL,
)
from app.schemas import DocumentIngestionRequest, IngestionResult
from app.services.audit import record_audit_event


class DocumentIngestionPersistenceError(RuntimeError):
    """Raised when an ingestion result cannot be safely persisted."""


class FailedIngestionResultError(DocumentIngestionPersistenceError):
    """Raised when a failed AI result is submitted for persistence."""


class PartialIngestionConflictError(DocumentIngestionPersistenceError):
    """Raised when partial results would replace valid document content."""


class DuplicateDocumentIdentityError(DocumentIngestionPersistenceError):
    """Raised when a source identity/version collides with another document."""


class DocumentIngestionDatabaseError(DocumentIngestionPersistenceError):
    """Raised when a database constraint rejects ingestion persistence."""


class DocumentIngestionPersistenceService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def persist(
        self,
        request: DocumentIngestionRequest,
        result: IngestionResult,
        *,
        owner_id: int,
        actor_id: int | None = None,
        allowed_user_ids: Sequence[int] | None = None,
        allowed_role_ids: Sequence[int] | None = None,
    ) -> int:
        request, result = self._validate_inputs(request, result)
        if (allowed_user_ids is None) != (allowed_role_ids is None):
            raise DocumentIngestionPersistenceError(
                "User and role ACLs must be provided together."
            )
        explicit_acls = allowed_user_ids is not None
        user_ids = tuple(allowed_user_ids or ())
        role_ids = tuple(allowed_role_ids or ())
        for label, identifiers in (
            ("user", user_ids),
            ("role", role_ids),
        ):
            if any(
                isinstance(identifier, bool)
                or not isinstance(identifier, int)
                or identifier <= 0
                for identifier in identifiers
            ) or len(set(identifiers)) != len(identifiers):
                raise DocumentIngestionPersistenceError(
                    f"Invalid {label} ACL identifiers."
                )
        if result.status == "failed":
            raise FailedIngestionResultError(
                "Failed ingestion results are not persisted."
            )
        if (
            isinstance(owner_id, bool)
            or not isinstance(owner_id, int)
            or owner_id <= 0
        ):
            raise DocumentIngestionPersistenceError(
                "A trusted positive owner_id is required."
            )

        self._validate_result_content(result)

        try:
            with self._session_factory.begin() as session:
                document = session.scalar(
                    select(Document)
                    .where(
                        Document.source == request.source,
                        Document.source_record_id == request.id,
                        Document.version == request.version,
                    )
                    .with_for_update()
                )
                created = document is None

                if (
                    result.status == "partial"
                    and document is not None
                    and document.ingestion_status in {None, "success"}
                ):
                    raise PartialIngestionConflictError(
                        "Partial ingestion cannot replace valid document content."
                    )

                superseded_document = self._resolve_superseded_document(
                    session,
                    request,
                    document,
                )
                reply_document = self._resolve_reply_document(
                    session,
                    request,
                    document,
                )

                if document is None:
                    document = Document(owner_id=owner_id)
                    if superseded_document is not None:
                        document.logical_document_id = (
                            superseded_document.logical_document_id
                        )
                    session.add(document)

                self._apply_metadata(document, request, result)
                if request.reply_id is not None or created:
                    document.replied_by_id = (
                        reply_document.id if reply_document is not None else None
                    )
                if superseded_document is not None:
                    document.logical_document_id = (
                        superseded_document.logical_document_id
                    )
                    document.supersedes_document_id = superseded_document.id
                else:
                    document.supersedes_document_id = None

                session.flush()
                if explicit_acls:
                    session.execute(
                        delete(DocumentACL).where(
                            DocumentACL.document_id == document.id
                        )
                    )
                    session.execute(
                        delete(DocumentRoleACL).where(
                            DocumentRoleACL.document_id == document.id
                        )
                    )
                    session.add_all(
                        DocumentACL(
                            document_id=document.id,
                            user_id=user_id,
                            permission="read",
                        )
                        for user_id in user_ids
                    )
                    session.add_all(
                        DocumentRoleACL(
                            document_id=document.id,
                            role_id=role_id,
                            permission="read",
                        )
                        for role_id in role_ids
                    )
                else:
                    owner_read_access = session.scalar(
                        select(DocumentACL).where(
                            DocumentACL.document_id == document.id,
                            DocumentACL.user_id == document.owner_id,
                            DocumentACL.permission == "read",
                        )
                    )
                    if owner_read_access is None:
                        session.add(
                            DocumentACL(
                                document_id=document.id,
                                user_id=document.owner_id,
                                permission="read",
                            )
                        )

                if (
                    created
                    and superseded_document is not None
                    and not explicit_acls
                ):
                    inherited_user_acls = session.scalars(
                        select(DocumentACL).where(
                            DocumentACL.document_id == superseded_document.id
                        )
                    ).all()
                    for inherited_acl in inherited_user_acls:
                        existing_acl = session.scalar(
                            select(DocumentACL).where(
                                DocumentACL.document_id == document.id,
                                DocumentACL.user_id == inherited_acl.user_id,
                            )
                        )
                        if existing_acl is None:
                            session.add(
                                DocumentACL(
                                    document_id=document.id,
                                    user_id=inherited_acl.user_id,
                                    permission=inherited_acl.permission,
                                )
                            )
                        elif inherited_acl.permission == "write":
                            existing_acl.permission = "write"

                    inherited_role_acls = session.scalars(
                        select(DocumentRoleACL).where(
                            DocumentRoleACL.document_id == superseded_document.id
                        )
                    ).all()
                    for inherited_acl in inherited_role_acls:
                        existing_acl = session.scalar(
                            select(DocumentRoleACL).where(
                                DocumentRoleACL.document_id == document.id,
                                DocumentRoleACL.role_id == inherited_acl.role_id,
                            )
                        )
                        if existing_acl is None:
                            session.add(
                                DocumentRoleACL(
                                    document_id=document.id,
                                    role_id=inherited_acl.role_id,
                                    permission=inherited_acl.permission,
                                )
                            )
                        elif inherited_acl.permission == "write":
                            existing_acl.permission = "write"

                if not created:
                    session.execute(
                        delete(Chunk).where(Chunk.document_id == document.id)
                    )
                    session.execute(
                        delete(DocumentPage).where(
                            DocumentPage.document_id == document.id
                        )
                    )

                self._add_pages_and_chunks(session, document.id, result)
                record_audit_event(
                    session=session,
                    actor_id=actor_id,
                    action=(
                        "document-ingestion-created"
                        if created
                        else "document-ingestion-updated"
                    ),
                    resource_type="document",
                    resource_id=document.id,
                    details={
                        "status": result.status,
                        "page_count": len(result.pages),
                        "chunk_count": len(result.chunks),
                        "version": request.version,
                    },
                )
                session.flush()
                document_id = document.id
        except IntegrityError as exc:
            constraint_name = getattr(
                getattr(exc.orig, "diag", None),
                "constraint_name",
                None,
            )
            if constraint_name in {
                "uq_documents_source_record_version",
                "uq_documents_logical_version",
            }:
                raise DuplicateDocumentIdentityError(
                    "A document already exists for this source identity and version."
                ) from exc
            raise DocumentIngestionDatabaseError(
                "Database rejected the ingestion transaction."
            ) from exc

        return document_id

    @staticmethod
    def _validate_inputs(
        request: DocumentIngestionRequest,
        result: IngestionResult,
    ) -> tuple[DocumentIngestionRequest, IngestionResult]:
        try:
            validated_request = DocumentIngestionRequest.model_validate(
                request.model_dump(mode="python")
            )
            validated_result = IngestionResult.model_validate(
                result.model_dump(mode="python")
            )
        except ValidationError as exc:
            raise DocumentIngestionPersistenceError(
                "Invalid ingestion request or result."
            ) from exc
        return validated_request, validated_result

    @staticmethod
    def _validate_result_content(result: IngestionResult) -> None:
        page_numbers = [page.page_number for page in result.pages]
        if len(page_numbers) != len(set(page_numbers)):
            raise DocumentIngestionPersistenceError(
                "Ingestion result contains duplicate page numbers."
            )

        valid_page_numbers = set(page_numbers)
        if any(
            chunk.page_number not in valid_page_numbers
            for chunk in result.chunks
        ):
            raise DocumentIngestionPersistenceError(
                "Every chunk must reference a page in the ingestion result."
            )

        try:
            json.dumps(result.warnings, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise DocumentIngestionPersistenceError(
                "Ingestion warnings must be JSON serializable."
            ) from exc

    @staticmethod
    def _resolve_superseded_document(
        session: Session,
        request: DocumentIngestionRequest,
        document: Document | None,
    ) -> Document | None:
        if request.supersedes is None:
            return None

        candidates: Sequence[Document] = session.scalars(
            select(Document)
            .where(
                Document.source == request.source,
                Document.source_record_id == request.supersedes,
            )
            .with_for_update()
        ).all()
        candidates = [
            candidate
            for candidate in candidates
            if document is None or candidate.id != document.id
        ]
        if len(candidates) != 1:
            raise DocumentIngestionPersistenceError(
                "Superseded source record is missing or ambiguous."
            )
        return candidates[0]

    @staticmethod
    def _resolve_reply_document(
        session: Session,
        request: DocumentIngestionRequest,
        document: Document | None,
    ) -> Document | None:
        if request.reply_id is None:
            return None
        candidates = session.scalars(
            select(Document)
            .where(
                Document.source == request.source,
                Document.source_record_id == request.reply_id,
            )
            .with_for_update()
        ).all()
        candidates = [
            candidate
            for candidate in candidates
            if document is None or candidate.id != document.id
        ]
        if len(candidates) != 1:
            raise DocumentIngestionPersistenceError(
                "Reply source record is missing or ambiguous."
            )
        return candidates[0]

    @staticmethod
    def _apply_metadata(
        document: Document,
        request: DocumentIngestionRequest,
        result: IngestionResult,
    ) -> None:
        document.source = request.source
        document.source_record_id = request.id
        document.reference = request.reference
        document.family = request.family
        document.language = request.language
        document.status = request.status
        document.date = request.date
        document.kind = request.document_type
        document.title = request.title
        document.document_type = request.document_type
        document.department = request.department
        document.version = request.version
        document.closed_by = request.closed_by
        document.due_date = request.due_date
        document.reply_required = request.reply_required
        document.partner = request.partner
        document.content_hash = request.content_hash
        document.ingestion_status = result.status
        document.ingestion_warnings = result.warnings

    @staticmethod
    def _add_pages_and_chunks(
        session: Session,
        document_id: int,
        result: IngestionResult,
    ) -> None:
        session.add_all(
            DocumentPage(
                document_id=document_id,
                page_number=page.page_number,
                original_text=page.original_text,
                weak_ocr=page.weak_ocr,
                ocr_confidence=page.ocr_confidence,
                ocr_provider=page.ocr_provider,
            )
            for page in result.pages
        )

        chunk_indices: defaultdict[int, int] = defaultdict(int)
        chunks: list[Chunk] = []
        for chunk in result.chunks:
            chunk_index = chunk_indices[chunk.page_number]
            chunk_indices[chunk.page_number] += 1
            chunks.append(
                Chunk(
                    document_id=document_id,
                    page_number=chunk.page_number,
                    chunk_index=chunk_index,
                    original_text=chunk.original_text,
                    normalized_text=chunk.normalized_text,
                    normalized_search_text=chunk.normalized_text,
                    embedding=None,
                    embedding_384=list(chunk.embedding),
                    embedding_model=chunk.embedding_model,
                    weak_ocr=chunk.weak_ocr,
                    locator=chunk.locator,
                )
            )
        session.add_all(chunks)
