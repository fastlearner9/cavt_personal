import re
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import document_access_condition
from app.models import Chunk, Document
from app.services.document_search import DocumentSearchResult


TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class _Candidate:
    chunk_id: int
    document_id: int
    page_number: int
    text: str
    score: float


class LocalDemoSearchService:
    """Small lexical search for synthetic local demos; not a production retriever."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def search(
        self,
        query: str,
        *,
        user_id: int,
        limit: int = 20,
        offset: int = 0,
        **_ignored: int,
    ) -> list[DocumentSearchResult]:
        terms = {match.group(0).casefold() for match in TOKEN_PATTERN.finditer(query)}
        if not terms:
            return []

        statement = (
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                document_access_condition(user_id, "read"),
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
            )
        )
        candidates: list[_Candidate] = []
        for chunk, document in self._session.execute(statement):
            text = f"{document.title} {chunk.normalized_text}"
            tokens = {
                match.group(0).casefold()
                for match in TOKEN_PATTERN.finditer(text)
            }
            overlap = len(terms & tokens)
            coverage = overlap / len(terms)
            if not overlap or (len(terms) > 1 and coverage < 0.5):
                continue
            phrase_bonus = 1.0 if query.casefold() in text.casefold() else 0.0
            score = coverage + phrase_bonus
            candidates.append(
                _Candidate(
                    chunk_id=chunk.id,
                    document_id=document.id,
                    page_number=chunk.page_number,
                    text=chunk.original_text,
                    score=score,
                )
            )

        candidates.sort(key=lambda result: (-result.score, result.chunk_id))
        return [
            DocumentSearchResult(
                chunk_id=result.chunk_id,
                document_id=result.document_id,
                page_number=result.page_number,
                text=result.text,
                relevance_score=result.score,
            )
            for result in candidates[offset : offset + limit]
        ]
