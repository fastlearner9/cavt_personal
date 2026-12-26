from app.ai.answer import AnswerEvidence, AnswerEvidenceMetadata
from app.models import Chunk, Document, DocumentPage


def build_answer_evidence(
    chunk: Chunk,
    document: Document,
    page: DocumentPage | None,
) -> AnswerEvidence:
    source = document.source
    return AnswerEvidence(
        chunk_id=chunk.id,
        document_id=document.source_record_id or document.id,
        page=chunk.page_number,
        quote=chunk.original_text,
        weak_ocr=(
            chunk.weak_ocr
            if chunk.weak_ocr is not None
            else page.weak_ocr if page is not None else True
        ),
        date=document.date,
        status=document.status,
        metadata=AnswerEvidenceMetadata(
            id=document.source_record_id,
            version=document.version,
            source=source if source in {"diwan", "shared"} else None,
            reference=document.reference,
            family=document.family,
            title=document.title,
            language=document.language,
            kind=document.kind,
            due_date=document.due_date,
            closed_by=document.closed_by,
            partner=document.partner,
            supersedes=(
                document.supersedes_document.source_record_id
                if document.supersedes_document is not None
                else None
            ),
        ),
    )
