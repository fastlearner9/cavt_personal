from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import perf_counter
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ai.answer import (
    AnswerEvidence,
    AnswerGenerationAdapter,
    FilingReport,
    FilingSuggestion,
)
from app.auth import document_access_condition
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentPage,
    FilingPreview,
    Role,
    User,
    user_roles,
)
from app.schemas import (
    AskCitation,
    AskRequest,
    AskResponse,
    FilingFields,
    FilingPreviewConfirmResponse,
    FilingPreviewDetailResponse,
    FilingPreviewResponse,
    FilingPreviewUpdateRequest,
)
from app.services.answer_evidence import build_answer_evidence
from app.services.audit import record_audit_event


PREVIEW_EXPIRY = timedelta(hours=24)


class FilingResourceNotFound(RuntimeError):
    """Raised when a filing resource is missing or not accessible."""


class FilingTransitionConflict(RuntimeError):
    """Raised when a preview is stale, expired, or no longer pending."""


class InvalidFilingSuggestion(RuntimeError):
    """Raised when the suggestion adapter returns invalid or ungrounded data."""


class InvalidFilingPreviewFields(RuntimeError):
    """Raised when an edit would produce invalid destination fields."""


@dataclass(frozen=True)
class GuideEvidence:
    evidence: AnswerEvidence
    chunk: Chunk
    document: Document


class FilingWorkflowService:
    def __init__(
        self,
        session: Session,
        suggestion_adapter: AnswerGenerationAdapter,
    ) -> None:
        self._session = session
        self._suggestion_adapter = suggestion_adapter

    def create_preview(self, request: AskRequest, *, proposer_id: int) -> AskResponse:
        started_at = perf_counter()
        if request.task != "filing" or request.document_id is None:
            raise ValueError("Filing requires a report document_id.")

        report_document = self._resolve_report(request.document_id, proposer_id)
        accessible_guides = self._approved_guides(proposer_id)
        if not accessible_guides:
            raise FilingResourceNotFound

        matching_guides = self._matching_guides(
            report_document.family,
            accessible_guides,
        )
        if not matching_guides:
            return self._ask_response(
                state="insufficient",
                answer=self._no_matching_rule_message(request.locale),
                started_at=started_at,
            )

        report_evidence = self._document_evidence(
            report_document,
            proposer_id,
        )
        guide_evidence = self._guide_evidence(matching_guides, proposer_id)
        if not report_evidence or not guide_evidence:
            return self._ask_response(
                state="insufficient",
                answer=self._no_matching_rule_message(request.locale),
                started_at=started_at,
            )

        report = FilingReport(
            document_id=(
                report_document.source_record_id or report_document.id
            ),
            title=report_document.title,
            reference=report_document.reference,
            source=self._source(report_document),
            family=report_document.family,
            language=report_document.language,
            status=report_document.status,
            date=report_document.date,
            kind=report_document.kind,
            department=report_document.department,
            evidence=[item.evidence for item in report_evidence],
        )
        rules = [item.evidence for item in guide_evidence]
        guide_ids = {item.chunk.id for item in guide_evidence}

        self._session.commit()
        suggestion = self._suggest(report, rules)
        if suggestion is None:
            return self._ask_response(
                state="insufficient",
                answer=self._no_matching_rule_message(request.locale),
                started_at=started_at,
            )
        if suggestion.guide_evidence_id not in guide_ids:
            raise InvalidFilingSuggestion(
                "The filing suggestion cited an unavailable guide rule."
            )

        created_response: AskResponse | None = None
        with self._session.begin():
            current_report = self._get_report_by_id(
                report_document.id,
                proposer_id,
            )
            if current_report is None:
                raise FilingResourceNotFound
            selected_guide = self._get_authorized_guide_evidence(
                suggestion.guide_evidence_id,
                guide_ids,
                proposer_id,
            )
            if selected_guide is None:
                raise FilingResourceNotFound
            reviewer_id = self._assign_reviewer(
                proposer_id,
                current_report.id,
                selected_guide.document.id,
            )
            if reviewer_id is None:
                created_response = self._ask_response(
                    state="review",
                    answer=self._no_reviewer_message(request.locale),
                    started_at=started_at,
                )
            else:
                preview = FilingPreview(
                    document_id=current_report.id,
                    proposer_id=proposer_id,
                    reviewer_id=reviewer_id,
                    revision=1,
                    status="pending",
                    expires_at=datetime.now(timezone.utc) + PREVIEW_EXPIRY,
                    category=suggestion.category,
                    department=suggestion.department,
                    owner=suggestion.owner,
                    folder=suggestion.folder,
                    tags=list(suggestion.tags),
                    guide_citation=str(suggestion.guide_evidence_id),
                )
                self._session.add(preview)
                self._session.flush()
                record_audit_event(
                    self._session,
                    proposer_id,
                    "filing-preview-created",
                    "filing-preview",
                    preview.id,
                    {
                        "revision": preview.revision,
                        "status": preview.status,
                        "reviewer_id": reviewer_id,
                    },
                )
                citation = self._guide_citation("c1", selected_guide)
                preview_response = self._preview_response(
                    preview,
                    current_report,
                    guide_citation_id="c1",
                )
                created_response = self._ask_response(
                    state="review",
                    answer=self._suggestion_ready_message(request.locale),
                    started_at=started_at,
                    citations=[citation],
                    preview=preview_response.model_dump(mode="json"),
                )
        assert created_response is not None
        return created_response

    def list_pending(self, reviewer_id: int) -> list[FilingPreviewResponse]:
        previews = list(
            self._session.scalars(
                select(FilingPreview)
                .where(
                    FilingPreview.reviewer_id == reviewer_id,
                    FilingPreview.status == "pending",
                )
                .order_by(FilingPreview.id)
                .with_for_update()
            )
        )
        responses: list[FilingPreviewResponse] = []
        changed = False
        now = datetime.now(timezone.utc)
        for preview in previews:
            related = self._authorized_related_documents(preview, reviewer_id)
            if related is None:
                continue
            report, _guide = related
            if self._is_expired(preview.expires_at, now):
                self._expire(preview, actor_id=None)
                changed = True
                continue
            responses.append(
                self._preview_response(
                    preview,
                    report,
                    guide_citation_id=None,
                )
            )
        if changed:
            self._session.commit()
        return responses

    def get_preview(
        self,
        preview_id: int,
        *,
        user_id: int,
    ) -> FilingPreviewDetailResponse:
        with self._session.begin_nested():
            preview = self._lock_preview(preview_id)
            self._require_reader(preview, user_id)
            related = self._authorized_related_documents(preview, user_id)
            if related is None:
                raise FilingResourceNotFound
            report, guide = related
            if preview.status == "pending" and self._is_expired(
                preview.expires_at,
                datetime.now(timezone.utc),
            ):
                self._expire(preview, actor_id=None)
                self._session.flush()
                expired = True
            else:
                expired = False
            response = FilingPreviewDetailResponse(
                preview=self._preview_response(
                    preview,
                    report,
                    guide_citation_id="c1",
                ),
                citations=[self._guide_citation("c1", guide)],
            )
        if expired:
            self._session.commit()
        return response

    def edit_preview(
        self,
        preview_id: int,
        request: FilingPreviewUpdateRequest,
        *,
        reviewer_id: int,
    ) -> FilingPreviewDetailResponse:
        expired = False
        with self._session.begin_nested():
            preview, report, guide = self._prepare_transition(
                preview_id,
                actor_id=reviewer_id,
                require_reviewer=True,
            )
            expired = self._mark_expired_if_needed(preview, reviewer_id)
            if not expired:
                self._require_current_revision(preview, request.revision)
                updates = request.model_dump(
                    exclude_unset=True,
                    exclude={"revision"},
                )
                try:
                    fields = FilingFields.model_validate(
                        {
                            "category": preview.category,
                            "department": preview.department,
                            "owner": preview.owner,
                            "folder": preview.folder,
                            "tags": preview.tags,
                            **updates,
                        }
                    )
                except ValidationError as exc:
                    raise InvalidFilingPreviewFields(
                        "The preview edit contains invalid fields."
                    ) from exc
                preview.category = fields.category
                preview.department = fields.department
                preview.owner = fields.owner
                preview.folder = fields.folder
                preview.tags = fields.tags
                preview.revision += 1
                self._audit_transition(
                    preview,
                    reviewer_id,
                    "filing-preview-edited",
                )
                self._session.flush()
            response = FilingPreviewDetailResponse(
                preview=self._preview_response(
                    preview,
                    report,
                    guide_citation_id="c1",
                ),
                citations=[self._guide_citation("c1", guide)],
            )
        self._commit_or_conflict(expired)
        return response

    def confirm_preview(
        self,
        preview_id: int,
        revision: int,
        *,
        confirmed: bool,
        reviewer_id: int,
    ) -> FilingPreviewConfirmResponse:
        if not confirmed:
            raise ValueError("Confirmation must be explicit.")
        expired = False
        with self._session.begin_nested():
            preview, _report, _guide = self._prepare_transition(
                preview_id,
                actor_id=reviewer_id,
                require_reviewer=True,
            )
            expired = self._mark_expired_if_needed(preview, reviewer_id)
            if not expired:
                self._require_current_revision(preview, revision)
                preview.status = "approved"
                self._audit_transition(
                    preview,
                    reviewer_id,
                    "filing-preview-confirmed",
                )
                self._session.flush()
            response = FilingPreviewConfirmResponse(
                id=preview.id,
                revision=preview.revision,
                state="confirmed",
                simulated=True,
            )
        self._commit_or_conflict(expired)
        return response

    def reject_preview(
        self,
        preview_id: int,
        revision: int,
        reason: str,
        *,
        reviewer_id: int,
    ) -> FilingPreviewDetailResponse:
        expired = False
        with self._session.begin_nested():
            preview, report, guide = self._prepare_transition(
                preview_id,
                actor_id=reviewer_id,
                require_reviewer=True,
            )
            expired = self._mark_expired_if_needed(preview, reviewer_id)
            if not expired:
                self._require_current_revision(preview, revision)
                preview.status = "rejected"
                preview.rejection_reason = reason
                self._audit_transition(
                    preview,
                    reviewer_id,
                    "filing-preview-rejected",
                )
                self._session.flush()
            response = FilingPreviewDetailResponse(
                preview=self._preview_response(
                    preview,
                    report,
                    guide_citation_id="c1",
                ),
                citations=[self._guide_citation("c1", guide)],
            )
        self._commit_or_conflict(expired)
        return response

    def withdraw_preview(
        self,
        preview_id: int,
        revision: int,
        *,
        proposer_id: int,
    ) -> FilingPreviewDetailResponse:
        expired = False
        with self._session.begin_nested():
            preview, report, guide = self._prepare_transition(
                preview_id,
                actor_id=proposer_id,
                require_reviewer=False,
                require_proposer=True,
            )
            expired = self._mark_expired_if_needed(preview, proposer_id)
            if not expired:
                self._require_current_revision(preview, revision)
                preview.status = "withdrawn"
                self._audit_transition(
                    preview,
                    proposer_id,
                    "filing-preview-withdrawn",
                )
                self._session.flush()
            response = FilingPreviewDetailResponse(
                preview=self._preview_response(
                    preview,
                    report,
                    guide_citation_id="c1",
                ),
                citations=[self._guide_citation("c1", guide)],
            )
        self._commit_or_conflict(expired)
        return response

    def _resolve_report(
        self,
        identifier: int | str,
        user_id: int,
    ) -> Document:
        statement = select(Document).where(
            document_access_condition(user_id, "read")
        )
        if isinstance(identifier, int) and not isinstance(identifier, bool):
            statement = statement.where(Document.id == identifier)
        else:
            statement = statement.where(Document.source_record_id == identifier)
        reports = list(self._session.scalars(statement.limit(2)))
        if len(reports) != 1:
            raise FilingResourceNotFound
        return reports[0]

    def _get_report_by_id(
        self,
        document_id: int,
        user_id: int,
    ) -> Document | None:
        return self._session.scalar(
            select(Document).where(
                Document.id == document_id,
                document_access_condition(user_id, "read"),
            )
        )

    def _approved_guides(self, user_id: int) -> list[Document]:
        return list(
            self._session.scalars(
                select(Document)
                .where(
                    Document.kind == "guide",
                    Document.status == "approved",
                    or_(
                        Document.ingestion_status == "success",
                        Document.ingestion_status.is_(None),
                    ),
                    document_access_condition(user_id, "read"),
                )
                .order_by(Document.id)
            )
        )

    @staticmethod
    def _matching_guides(
        report_family: str | None,
        guides: list[Document],
    ) -> list[Document]:
        if report_family is None:
            return guides
        family_matches = [guide for guide in guides if guide.family == report_family]
        if family_matches:
            return family_matches
        return [guide for guide in guides if guide.family is None]

    def _document_evidence(
        self,
        document: Document,
        user_id: int,
    ) -> list[GuideEvidence]:
        return self._load_evidence([document.id], user_id)

    def _guide_evidence(
        self,
        guides: list[Document],
        user_id: int,
    ) -> list[GuideEvidence]:
        return self._load_evidence([guide.id for guide in guides], user_id)

    def _load_evidence(
        self,
        document_ids: list[int],
        user_id: int,
    ) -> list[GuideEvidence]:
        if not document_ids:
            return []
        rows = self._session.execute(
            select(Chunk, Document, DocumentPage)
            .join(Document, Document.id == Chunk.document_id)
            .outerjoin(
                DocumentPage,
                (DocumentPage.document_id == Chunk.document_id)
                & (DocumentPage.page_number == Chunk.page_number),
            )
            .where(
                Document.id.in_(document_ids),
                document_access_condition(user_id, "read"),
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
            )
            .order_by(Chunk.id)
        )
        return [
            GuideEvidence(
                evidence=build_answer_evidence(chunk, document, page),
                chunk=chunk,
                document=document,
            )
            for chunk, document, page in rows
            if chunk.original_text.strip()
        ]

    def _suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        raw = self._suggestion_adapter.suggest(report, guide_rules)
        if raw is None:
            return None
        try:
            payload = raw.model_dump(mode="python") if isinstance(raw, BaseModel) else raw
            return FilingSuggestion.model_validate(payload)
        except (TypeError, ValueError, ValidationError) as exc:
            raise InvalidFilingSuggestion(
                "The filing suggestion was invalid."
            ) from exc

    def _get_authorized_guide_evidence(
        self,
        chunk_id: int,
        guide_ids: set[int],
        user_id: int,
    ) -> GuideEvidence | None:
        if chunk_id not in guide_ids:
            return None
        row = self._session.execute(
            select(Chunk, Document, DocumentPage)
            .join(Document, Document.id == Chunk.document_id)
            .outerjoin(
                DocumentPage,
                (DocumentPage.document_id == Chunk.document_id)
                & (DocumentPage.page_number == Chunk.page_number),
            )
            .where(
                Chunk.id == chunk_id,
                Document.kind == "guide",
                Document.status == "approved",
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
                document_access_condition(user_id, "read"),
            )
        ).one_or_none()
        if row is None:
            return None
        chunk, document, page = row
        return GuideEvidence(
            evidence=build_answer_evidence(chunk, document, page),
            chunk=chunk,
            document=document,
        )

    def _assign_reviewer(
        self,
        proposer_id: int,
        report_id: int,
        guide_id: int,
    ) -> int | None:
        reviewer_ids = self._session.scalars(
            select(User.id)
            .join(user_roles, user_roles.c.user_id == User.id)
            .join(Role, Role.id == user_roles.c.role_id)
            .where(
                Role.name == "reviewer",
                User.is_active.is_(True),
                User.id != proposer_id,
            )
            .distinct()
            .order_by(User.id)
        )
        for reviewer_id in reviewer_ids:
            if self._has_read_access(reviewer_id, report_id) and self._has_read_access(
                reviewer_id,
                guide_id,
            ):
                return reviewer_id
        return None

    def _has_read_access(self, user_id: int, document_id: int) -> bool:
        return (
            self._session.scalar(
                select(Document.id).where(
                    Document.id == document_id,
                    document_access_condition(user_id, "read"),
                )
            )
            is not None
        )

    def _prepare_transition(
        self,
        preview_id: int,
        *,
        actor_id: int,
        require_reviewer: bool,
        require_proposer: bool = False,
    ) -> tuple[FilingPreview, Document, GuideEvidence]:
        preview = self._lock_preview(preview_id)
        if require_reviewer:
            if preview.reviewer_id != actor_id or not self._has_reviewer_role(
                actor_id
            ):
                raise FilingResourceNotFound
        elif require_proposer and preview.proposer_id != actor_id:
            raise FilingResourceNotFound
        related = self._authorized_related_documents(preview, actor_id)
        if related is None:
            raise FilingResourceNotFound
        report, guide = related
        if preview.status != "pending":
            raise FilingTransitionConflict
        return preview, report, guide

    @staticmethod
    def _require_current_revision(
        preview: FilingPreview,
        revision: int,
    ) -> None:
        if preview.revision != revision:
            raise FilingTransitionConflict

    def _lock_preview(self, preview_id: int) -> FilingPreview:
        preview = self._session.scalar(
            select(FilingPreview)
            .where(FilingPreview.id == preview_id)
            .with_for_update()
        )
        if preview is None:
            raise FilingResourceNotFound
        return preview

    def _require_reader(self, preview: FilingPreview, user_id: int) -> None:
        if preview.proposer_id == user_id:
            return
        if preview.reviewer_id == user_id and self._has_reviewer_role(user_id):
            return
        raise FilingResourceNotFound

    def _has_reviewer_role(self, user_id: int) -> bool:
        return (
            self._session.scalar(
                select(User.id)
                .join(user_roles, user_roles.c.user_id == User.id)
                .join(Role, Role.id == user_roles.c.role_id)
                .where(
                    User.id == user_id,
                    User.is_active.is_(True),
                    Role.name == "reviewer",
                )
            )
            is not None
        )

    def _authorized_related_documents(
        self,
        preview: FilingPreview,
        user_id: int,
    ) -> tuple[Document, GuideEvidence] | None:
        report = self._get_report_by_id(preview.document_id, user_id)
        if report is None:
            return None
        try:
            guide_chunk_id = int(preview.guide_citation or "")
        except ValueError:
            return None
        guide = self._get_authorized_guide_evidence(
            guide_chunk_id,
            {guide_chunk_id},
            user_id,
        )
        if guide is None:
            return None
        return report, guide

    def _mark_expired_if_needed(
        self,
        preview: FilingPreview,
        actor_id: int,
    ) -> bool:
        if self._is_expired(preview.expires_at, datetime.now(timezone.utc)):
            self._expire(preview, actor_id=actor_id)
            self._session.flush()
            return True
        return False

    @staticmethod
    def _is_expired(expires_at: datetime, now: datetime) -> bool:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= now

    def _expire(self, preview: FilingPreview, *, actor_id: int | None) -> None:
        preview.status = "expired"
        self._audit_transition(
            preview,
            actor_id,
            "filing-preview-expired",
        )

    def _audit_transition(
        self,
        preview: FilingPreview,
        actor_id: int | None,
        action: str,
    ) -> AuditEvent:
        return record_audit_event(
            session=self._session,
            actor_id=actor_id,
            action=action,
            resource_type="filing-preview",
            resource_id=preview.id,
            details={
                "revision": preview.revision,
                "status": preview.status,
            },
        )

    def _commit_or_conflict(self, expired: bool) -> None:
        self._session.commit()
        if expired:
            raise FilingTransitionConflict

    def _preview_response(
        self,
        preview: FilingPreview,
        report: Document,
        *,
        guide_citation_id: str | None,
    ) -> FilingPreviewResponse:
        return FilingPreviewResponse(
            id=preview.id,
            revision=preview.revision,
            state=self._public_state(preview.status),
            document_id=report.source_record_id or report.id,
            reviewer_id=preview.reviewer_id,
            category=preview.category,
            department=preview.department,
            owner=preview.owner,
            folder=preview.folder,
            tags=list(preview.tags),
            expires_at=preview.expires_at,
            guide_citation_id=guide_citation_id,
            rejection_reason=preview.rejection_reason,
        )

    @staticmethod
    def _public_state(status: str) -> str:
        return "confirmed" if status == "approved" else status

    @staticmethod
    def _guide_citation(
        citation_id: str,
        guide: GuideEvidence,
    ) -> AskCitation:
        document = guide.document
        return AskCitation(
            id=citation_id,
            document_id=document.source_record_id or document.id,
            reference=document.reference,
            page=guide.chunk.page_number,
            title=document.title,
            source=document.source if document.source in {"diwan", "shared"} else None,
            status=document.status,
            date=document.date,
            version=document.version,
            quote=guide.chunk.original_text,
        )

    @staticmethod
    def _source(document: Document) -> str | None:
        if document.source in {"diwan", "shared"}:
            return document.source
        return None

    @staticmethod
    def _ask_response(
        *,
        state: str,
        answer: str,
        started_at: float,
        citations: list[AskCitation] | None = None,
        preview: dict[str, Any] | None = None,
    ) -> AskResponse:
        return AskResponse(
            state=state,
            answer=answer,
            elapsed_ms=max(0, int((perf_counter() - started_at) * 1000)),
            citations=citations or [],
            warnings=[],
            items=[],
            preview=preview,
        )

    @staticmethod
    def _no_matching_rule_message(locale: str) -> str:
        return (
            "لم يتم العثور على قاعدة إيداع مناسبة."
            if locale == "ar"
            else "No matching filing guide rule was found."
        )

    @staticmethod
    def _no_reviewer_message(locale: str) -> str:
        return (
            "لا يوجد مراجع مؤهل متاح."
            if locale == "ar"
            else "No eligible reviewer is available."
        )

    @staticmethod
    def _suggestion_ready_message(locale: str) -> str:
        return (
            "تم إعداد اقتراح الإيداع للمراجعة البشرية."
            if locale == "ar"
            else "A filing suggestion is ready for human review."
        )
