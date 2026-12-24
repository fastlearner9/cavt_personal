import concurrent.futures
import statistics
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import Document


USERS = (
    ("cavt-staff", "1234"),
    ("cavt-staff-two", "1234"),
    ("cavt-reviewer", "1234"),
)


def run(base_url: str = "http://127.0.0.1:8765", requests: int = 100) -> dict:
    latencies = []
    statuses = []
    leaks = []

    with httpx.Client(base_url=base_url, timeout=60) as client:
        with Session(get_engine()) as session:
            restricted = session.scalar(
                select(Document).where(Document.source_record_id == "SYN-119")
            )
            restricted_id = restricted.id if restricted is not None else -1
        tokens = {}
        for username, password in USERS:
            response = client.post(
                "/api/auth/login",
                json={"username": username, "password": password},
            )
            response.raise_for_status()
            tokens[username] = response.json()["access_token"]

        def request_one(index: int) -> tuple:
            username = USERS[index % len(USERS)][0]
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
            leak = False
            if response.status_code == 200:
                for row in response.json()["results"]:
                    if (
                        username.startswith("cavt-staff")
                        and row["document_id"] == restricted_id
                    ):
                        leak = True
            return response.status_code, elapsed, leak

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            for status, elapsed, leak in pool.map(request_one, range(requests)):
                statuses.append(status)
                latencies.append(elapsed)
                if leak:
                    leaks.append(leak)

    latencies.sort()
    p50 = latencies[int((len(latencies) - 1) * 0.50)]
    p95 = latencies[max(0, int((len(latencies) - 1) * 0.95))]
    return {
        "concurrency": 3,
        "users": [username for username, _password in USERS],
        "requests": requests,
        "http_200_count": statuses.count(200),
        "errors": sum(status != 200 for status in statuses),
        "restricted_leaks": len(leaks),
        "p50_seconds": round(p50, 4),
        "p95_seconds": round(p95, 4),
        "target_p95_seconds": 3.0,
    }


if __name__ == "__main__":
    print(run())
