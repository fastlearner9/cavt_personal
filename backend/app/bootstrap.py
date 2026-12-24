import os

from sqlalchemy import func, select, text

from app.database import get_engine
from app.models import Document
from app.postgres_seed import seed
from app.synthetic_corpus import generate


SYNTHETIC_RECORD_COUNT = len(generate())


def run() -> dict:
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
        return {"synthetic_seeded": False, "reason": "synthetic corpus exists"}
    return {"synthetic_seeded": True, "seed": seed()}


if __name__ == "__main__":
    print(run())
