import re
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from typing import Protocol

from sqlalchemy import func, literal, literal_column, or_, select
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.ai.search import AIQueryEmbeddingAdapter
from app.auth import document_access_condition
from app.models import Chunk, Document
from app.text_normalization import arabic_search_aliases, normalize_arabic
from app.config import settings


SEARCH_EMBEDDING_DIMENSION = 384
DEFAULT_SEARCH_LIMIT = 20
MAX_SEARCH_LIMIT = 100
DEFAULT_VECTOR_RETRIEVAL_LIMIT = 100
DEFAULT_KEYWORD_RETRIEVAL_LIMIT = 100
MAX_RETRIEVAL_LIMIT = 1000
RRF_K = 60
VECTOR_RRF_WEIGHT = 1.25
KEYWORD_RRF_WEIGHT = 1.0
DOCUMENT_REFERENCE_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]{0,15}-\d{1,8}(?:-[A-Z0-9]+)*\b",
    re.IGNORECASE,
)


class InvalidQueryEmbeddingError(ValueError):
    """Raised when the AI adapter returns an invalid search embedding."""


@dataclass(frozen=True)
class DocumentSearchResult:
    chunk_id: int
    document_id: int
    page_number: int
    text: str
    relevance_score: float


class SearchService(Protocol):
    def search(
        self,
        query: str,
        *,
        user_id: int,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
    ) -> list[DocumentSearchResult]:
        ...


class DocumentSearchService:
    def __init__(
        self,
        session: Session,
        embedding_adapter: AIQueryEmbeddingAdapter,
    ) -> None:
        self._session = session
        self._embedding_adapter = embedding_adapter

    def search(
        self,
        query: str,
        *,
        user_id: int,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
        vector_retrieval_limit: int = DEFAULT_VECTOR_RETRIEVAL_LIMIT,
        keyword_retrieval_limit: int = DEFAULT_KEYWORD_RETRIEVAL_LIMIT,
    ) -> list[DocumentSearchResult]:
        normalized_query = self._validate_search_parameters(
            query=query,
            user_id=user_id,
            limit=limit,
            offset=offset,
            vector_retrieval_limit=vector_retrieval_limit,
            keyword_retrieval_limit=keyword_retrieval_limit,
        )
        query_embedding = self._validated_embedding(
            self._embedding_adapter.embed_query(normalized_query)
        )
        vector_rows = self._vector_search(
            user_id=user_id,
            query_embedding=query_embedding,
            retrieval_limit=vector_retrieval_limit,
        )
        keyword_rows = self._keyword_search(
            user_id=user_id,
            query=normalized_query,
            retrieval_limit=keyword_retrieval_limit,
        )
        fused = self._fuse_rankings(vector_rows, keyword_rows)
        dialect = self._session.bind.dialect.name if self._session.bind else ""
        if (
            dialect == "postgresql"
            and settings.database_url is not None
            and settings.database_url.get_secret_value().startswith("postgres")
            and fused
            and fused[0].relevance_score
            < settings.abstention_min_rrf_score
        ):
            fused = []
        return fused[offset : offset + limit]

    @staticmethod
    def _validate_search_parameters(
        *,
        query: str,
        user_id: int,
        limit: int,
        offset: int,
        vector_retrieval_limit: int,
        keyword_retrieval_limit: int,
    ) -> str:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Search query must not be empty.")
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("User ID must be a positive integer.")
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise ValueError("Search limit must be an integer.")
        if not 1 <= limit <= MAX_SEARCH_LIMIT:
            raise ValueError(f"Search limit must be between 1 and {MAX_SEARCH_LIMIT}.")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("Search offset must be a non-negative integer.")
        for name, retrieval_limit in (
            ("Vector", vector_retrieval_limit),
            ("Keyword", keyword_retrieval_limit),
        ):
            if isinstance(retrieval_limit, bool) or not isinstance(
                retrieval_limit, int
            ):
                raise ValueError(f"{name} retrieval limit must be an integer.")
            if not 1 <= retrieval_limit <= MAX_RETRIEVAL_LIMIT:
                raise ValueError(
                    f"{name} retrieval limit must be between 1 and "
                    f"{MAX_RETRIEVAL_LIMIT}."
                )
        return query.strip()

    @staticmethod
    def _eligible_chunk_filters(
        user_id: int,
    ) -> tuple[ColumnElement[bool], ...]:
        return (
            document_access_condition(user_id, "read"),
            or_(
                Document.ingestion_status == "success",
                Document.ingestion_status.is_(None),
            ),
        )

    def _vector_search(
        self,
        *,
        user_id: int,
        query_embedding: list[float],
        retrieval_limit: int,
    ) -> list[Row]:
        distance = Chunk.embedding_384.cosine_distance(query_embedding)
        statement = (
            select(
                Chunk.id.label("chunk_id"),
                Document.id.label("document_id"),
                Chunk.page_number.label("page_number"),
                Chunk.original_text.label("text"),
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(
                *self._eligible_chunk_filters(user_id),
                Chunk.embedding_384.is_not(None),
            )
            .order_by(distance.asc(), Chunk.id.asc())
            .limit(retrieval_limit)
        )
        return self._session.execute(statement).all()

    def _keyword_search(
        self,
        *,
        user_id: int,
        query: str,
        retrieval_limit: int,
    ) -> list[Row]:
        dialect = self._session.bind.dialect.name if self._session.bind else ""
        if dialect == "postgresql":
            normalized_query = normalize_arabic(query).casefold()
            searchable_text = func.coalesce(
                Chunk.normalized_search_text,
                Chunk.normalized_text,
            )
            configs = ("arabic", "english", "simple")
        else:
            normalized_query = query.casefold()
            searchable_text = Chunk.normalized_text
            configs = ("simple",)
        matches = []
        ranks = []
        query_variants = (normalized_query, *arabic_search_aliases(query))
        for config_name in configs:
            config = literal_column(f"'{config_name}'")
            document_vector = func.to_tsvector(config, searchable_text)
            for query_variant in query_variants:
                query_vector = func.plainto_tsquery(config, query_variant)
                matches.append(document_vector.op("@@")(query_vector))
                ranks.append(func.ts_rank_cd(document_vector, query_vector))
        for reference in DOCUMENT_REFERENCE_PATTERN.findall(query):
            normalized_reference = reference.casefold()
            matches.append(
                or_(
                    func.lower(Document.source_record_id)
                    == normalized_reference,
                    func.lower(Document.reference) == normalized_reference,
                )
            )
            ranks.append(literal(1.0))
        rank = ranks[0]
        for query_rank in ranks[1:]:
            rank = rank + query_rank
        statement = (
            select(
                Chunk.id.label("chunk_id"),
                Document.id.label("document_id"),
                Chunk.page_number.label("page_number"),
                Chunk.original_text.label("text"),
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(
                *self._eligible_chunk_filters(user_id),
                or_(*matches),
            )
            .order_by(rank.desc(), Chunk.id.asc())
            .limit(retrieval_limit)
        )
        return self._session.execute(statement).all()

    @staticmethod
    def _fuse_rankings(
        vector_rows: Sequence[Row],
        keyword_rows: Sequence[Row],
    ) -> list[DocumentSearchResult]:
        scores: dict[int, float] = {}
        results: dict[int, tuple[int, int, str]] = {}
        for weight, rows in (
            (VECTOR_RRF_WEIGHT, vector_rows),
            (KEYWORD_RRF_WEIGHT, keyword_rows),
        ):
            for rank, row in enumerate(rows, start=1):
                chunk_id = row.chunk_id
                results.setdefault(
                    chunk_id,
                    (row.document_id, row.page_number, row.text),
                )
                scores[chunk_id] = (
                    scores.get(chunk_id, 0.0)
                    + weight / (RRF_K + rank)
                )

        ordered_chunk_ids = sorted(
            scores,
            key=lambda chunk_id: (-scores[chunk_id], chunk_id),
        )
        return [
            DocumentSearchResult(
                chunk_id=chunk_id,
                document_id=results[chunk_id][0],
                page_number=results[chunk_id][1],
                text=results[chunk_id][2],
                relevance_score=scores[chunk_id],
            )
            for chunk_id in ordered_chunk_ids
        ]

    @staticmethod
    def _validated_embedding(embedding: Sequence[float]) -> list[float]:
        if (
            isinstance(embedding, (str, bytes))
            or not isinstance(embedding, Sequence)
            or len(embedding) != SEARCH_EMBEDDING_DIMENSION
        ):
            raise InvalidQueryEmbeddingError(
                "Query embedding must contain exactly 384 dimensions."
            )

        values: list[float] = []
        for value in embedding:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise InvalidQueryEmbeddingError(
                    "Query embedding values must be finite numbers."
                )
            converted = float(value)
            if not isfinite(converted):
                raise InvalidQueryEmbeddingError(
                    "Query embedding values must be finite numbers."
                )
            values.append(converted)

        squared_norm = sum(value * value for value in values)
        if not isfinite(squared_norm) or squared_norm == 0:
            raise InvalidQueryEmbeddingError(
                "Query embedding must have a finite, non-zero norm."
            )
        return values
