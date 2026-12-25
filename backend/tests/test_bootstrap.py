from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import bootstrap
from app.models import Chunk, Document, DocumentPage, User
from app.synthetic_corpus import generate


def test_existing_seeded_procurement_is_synchronized_with_bilingual_text(
    monkeypatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    Document.__table__.create(engine)
    DocumentPage.__table__.create(engine)
    Chunk.__table__.create(engine)

    record = next(
        item for item in generate() if item["external_id"] == "SYN-001"
    )
    with Session(engine) as session, session.begin():
        owner = User(username="fixture-owner", password_hash="unused")
        session.add(owner)
        session.flush()
        document = Document(
            source=record["source"],
            source_record_id="SYN-001",
            reference="SYN-001",
            family="synthetic-mvp",
            language=record["language"],
            status="approved",
            kind="procedure",
            title=record["title"],
            document_type="procedure",
            owner_id=owner.id,
            version="3",
            content_hash="old-content",
            ingestion_status="success",
        )
        session.add(document)
        session.flush()
        session.add(
            DocumentPage(
                document_id=document.id,
                page_number=1,
                original_text="Old title-like procedure text.",
                weak_ocr=False,
            )
        )
        session.add(
            Chunk(
                document_id=document.id,
                page_number=1,
                chunk_index=0,
                original_text="Old title-like procedure text.",
                normalized_text="old title-like procedure text.",
                normalized_search_text="old title-like procedure text.",
                embedding_384=[0.0] * 384,
                embedding_model="old-model",
                weak_ocr=False,
            )
        )

    embedded_passages: list[list[str]] = []

    class StubEmbeddingAdapter:
        model_name = "stub-e5"

        def embed_passages(self, passages: list[str]) -> list[list[float]]:
            embedded_passages.append(passages)
            return [[0.25] * 384]

    monkeypatch.setattr(
        bootstrap,
        "MultilingualE5QueryEmbeddingAdapter",
        StubEmbeddingAdapter,
    )

    assert bootstrap._sync_procurement_fixture(engine) is True
    assert bootstrap._sync_procurement_fixture(engine) is False
    assert len(embedded_passages) == 1

    with Session(engine) as session:
        document = session.scalar(
            select(Document).where(Document.source_record_id == "SYN-001")
        )
        assert document is not None
        page = session.scalar(
            select(DocumentPage).where(DocumentPage.document_id == document.id)
        )
        chunk = session.scalar(
            select(Chunk).where(Chunk.document_id == document.id)
        )
        assert page is not None
        assert chunk is not None
        assert page.original_text == record["body"]
        assert chunk.original_text == record["body"]
        assert "documented budget approval" in chunk.original_text
        assert "توثيق اعتماد الميزانية قبل الشراء" in chunk.original_text
        assert chunk.embedding_384 == [0.25] * 384
        assert chunk.embedding_model == "stub-e5"

    engine.dispose()
