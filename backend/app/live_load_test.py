import concurrent.futures
import math
import statistics
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import document_access_condition
from app.config import require_demo_password
from app.database import get_engine
from app.models import Document, DocumentACL, User
from app.security import hash_password


USERNAMES = (
    "cavt-staff",
    "cavt-reviewer",
    "cavt-load-observer",
)


def run(base_url: str = "http://127.0.0.1:8765", requests: int = 100) -> dict:
    if requests < 1:
        raise ValueError("Load test requires at least one request.")
    latencies = []
    statuses = []
    permission_violations = []
    result_rows_checked = 0
    demo_password = require_demo_password()

    with httpx.Client(base_url=base_url, timeout=60) as client:
        with Session(get_engine()) as session:
            observer = session.scalar(
                select(User).where(User.username == "cavt-load-observer")
            )
            if observer is None:
                observer = User(
                    username="cavt-load-observer",
                    password_hash=hash_password(demo_password),
                    full_name="Synthetic Load Observer",
                )
                session.add(observer)
                session.flush()
            observer.password_hash = hash_password(demo_password)
            allowed_document = session.scalar(
                select(Document).where(Document.source_record_id == "SYN-001")
            )
            if allowed_document is None:
                raise RuntimeError("Synthetic load-test corpus is not seeded.")
            direct_acl = session.scalar(
                select(DocumentACL).where(
                    DocumentACL.user_id == observer.id,
                    DocumentACL.document_id == allowed_document.id,
                )
            )
            if direct_acl is None:
                session.add(
                    DocumentACL(
                        user_id=observer.id,
                        document_id=allowed_document.id,
                        permission="read",
                    )
                )
            session.commit()
            permitted_document_ids = {}
            for username in USERNAMES:
                user = session.scalar(
                    select(User).where(User.username == username)
                )
                if user is None:
                    raise RuntimeError(f"Missing seeded load-test user: {username}")
                permitted_document_ids[username] = set(
                    session.scalars(
                        select(Document.id).where(
                            document_access_condition(user.id, "read")
                        )
                    )
                )
        tokens = {}
        for username in USERNAMES:
            response = client.post(
                "/api/auth/login",
                json={"username": username, "password": demo_password},
            )
            response.raise_for_status()
            tokens[username] = response.json()["access_token"]

        def request_one(index: int) -> tuple:
            username = USERNAMES[index % len(USERNAMES)]
            headers = {"Authorization": f"Bearer {tokens[username]}"}
            started = time.perf_counter()
            response = client.post(
                "/api/search",
                headers=headers,
                json={
                    "query": "latest approved procurement procedure",
                    "page_number": 1,
                    "page_size": 20,
                },
            )
            elapsed = time.perf_counter() - started
            violations = []
            results = []
            if response.status_code == 200:
                results = response.json()["results"]
                for row in results:
                    if row["document_id"] not in permitted_document_ids[username]:
                        violations.append(row["document_id"])
            return response.status_code, elapsed, len(results), violations

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            for status, elapsed, row_count, violations in pool.map(
                request_one, range(requests)
            ):
                statuses.append(status)
                latencies.append(elapsed)
                result_rows_checked += row_count
                permission_violations.extend(violations)

    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
    return {
        "concurrency": 3,
        "users": [username for username, _password in USERS],
        "requests": requests,
        "http_200_count": statuses.count(200),
        "errors": sum(status != 200 for status in statuses),
        "responses_checked": statuses.count(200),
        "document_results_checked": result_rows_checked,
        "permission_violations": permission_violations,
        "p50_seconds": round(p50, 4),
        "p95_seconds": round(p95, 4),
        "target_p95_seconds": 3.0,
    }


if __name__ == "__main__":
    print(run())
