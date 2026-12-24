import argparse
import concurrent.futures
import statistics
import time

import httpx


def run(base_url: str, username: str, password: str, users: int, requests: int) -> dict:
    with httpx.Client(base_url=base_url, timeout=30) as client:
        login = client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        login.raise_for_status()
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        latencies = []
        statuses = []

        def request_one(index: int) -> tuple[int, float]:
            started = time.perf_counter()
            response = client.post(
                "/api/search",
                headers=headers,
                json={
                    "query": "approved procurement procedure",
                    "page_number": 1,
                    "page_size": 20,
                },
            )
            elapsed = time.perf_counter() - started
            return response.status_code, elapsed

        with concurrent.futures.ThreadPoolExecutor(max_workers=users) as pool:
            futures = [pool.submit(request_one, i) for i in range(requests)]
            for future in concurrent.futures.as_completed(futures):
                status, elapsed = future.result()
                statuses.append(status)
                latencies.append(elapsed)

    latencies.sort()
    p95_index = max(0, int(len(latencies) * 0.95) - 1)
    return {
        "concurrency": users,
        "requests": requests,
        "http_200_count": statuses.count(200),
        "p50_seconds": round(statistics.median(latencies), 4),
        "p95_seconds": round(latencies[p95_index], 4),
        "target_p95_seconds": 3.0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--users", type=int, default=3)
    parser.add_argument("--requests", type=int, default=30)
    args = parser.parse_args()
    print(run(args.base_url, args.username, args.password, args.users, args.requests))
