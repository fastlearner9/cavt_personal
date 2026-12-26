import os

from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.config import settings
from app.database import get_engine
from app.models import Chunk, Document, DocumentPage
from app.postgres_seed import seed
from app.synthetic_corpus import generate
from app.text_normalization import normalize_arabic


SYNTHETIC_RECORD_COUNT = len(generate())


def _sync_procurement_fixture(engine: Engine) -> bool:
    record = next(
        item for item in generate() if item["external_id"] == "SYN-001"
    )
    with Session(engine) as session:
        document = session.scalar(
            select(Document).where(
                Document.source_record_id == record["external_id"]
            )
        )
        if document is None:
            raise RuntimeError("The synthetic procurement procedure is missing.")
        page = session.scalar(
            select(DocumentPage).where(
                DocumentPage.document_id == document.id,
                DocumentPage.page_number == 1,
            )
        )
        chunks = session.scalars(
            select(Chunk).where(Chunk.document_id == document.id)
        ).all()
        if (
            page is None
            or len(chunks) != 1
            or chunks[0].page_number != 1
        ):
            raise RuntimeError(
                "The seeded procurement procedure has an unexpected layout."
            )
        chunk = chunks[0]
        if (
            document.title == record["title"]
            and document.content_hash == record["content_hash"]
            and page.original_text == record["body"]
            and chunk.original_text == record["body"]
        ):
            return False

    adapter = MultilingualE5QueryEmbeddingAdapter()
    embedding = adapter.embed_passages(
        [f"{record['title']}\n{record['body']}"]
    )[0]
    normalized_body = (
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
    with Session(engine) as session, session.begin():
        document = session.scalar(
            select(Document).where(
                Document.source_record_id == record["external_id"]
            )
        )
        if document is None:
            raise RuntimeError("The synthetic procurement procedure is missing.")
        page = session.scalar(
            select(DocumentPage).where(
                DocumentPage.document_id == document.id,
                DocumentPage.page_number == 1,
            )
        )
        chunks = session.scalars(
            select(Chunk).where(Chunk.document_id == document.id)
        ).all()
        if page is None or len(chunks) != 1 or chunks[0].page_number != 1:
            raise RuntimeError(
                "The seeded procurement procedure changed during synchronization."
            )
        document.title = record["title"]
        document.content_hash = record["content_hash"]
        page.original_text = record["body"]
        chunks[0].original_text = record["body"]
        chunks[0].normalized_text = normalized_body
        chunks[0].normalized_search_text = normalized_search_text
        chunks[0].embedding_384 = embedding
        chunks[0].embedding_model = adapter.model_name
    return True


def run() -> dict:
    if settings.cavt_dataset == "imported":
        return {
            "synthetic_seeded": False,
            "reason": "imported dataset is active",
        }
    enabled = os.environ.get(
        "BOOTSTRAP_SYNTHETIC_DATA",
        "false",
    ).casefold() == "true"
    if not enabled:
        return {"synthetic_seeded": False, "reason": "bootstrap disabled"}
    engine = get_engine()
    with engine.connect() as connection:
        database_name = connection.execute(
            text("select current_database()")
        ).scalar_one()
        if not database_name.endswith("_test"):
            raise RuntimeError(
                "Synthetic bootstrap refuses databases not ending in _test."
            )
        document_count = connection.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.source_record_id.like("SYN-%"))
        )
        has_seed = connection.scalar(
            select(Document.id)
            .where(Document.source_record_id == "SYN-001")
            .limit(1)
        )
    if document_count and (
        document_count != SYNTHETIC_RECORD_COUNT or has_seed is None
    ):
        raise RuntimeError(
            "Synthetic records are incomplete; refusing to overwrite them."
        )
    if document_count:
        synchronized = _sync_procurement_fixture(engine)
        return {
            "synthetic_seeded": False,
            "reason": (
                "procurement procedure synchronized"
                if synchronized
                else "synthetic corpus exists"
            ),
        }
    return {"synthetic_seeded": True, "seed": seed()}


if __name__ == "__main__":
    print(run())
