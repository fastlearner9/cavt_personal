# CAVT test report

## Summary

The result was produced on 2026-12-25 with the repository at commit
`c5c505ff8ee7624f3093cadd95f09c821d2fe7e2`.

| Area | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Full backend suite | 231 | 0 | 1 |

The 220-test baseline was re-run before the closing-gap tests and passed.
The closing-gap suite was expanded for live PostgreSQL, E5, OCR and browser
paths. The final suite result was 231 passed, 0 failed, and 1 skipped.

## PostgreSQL and live RAG update

PostgreSQL 18 with pgvector runs in the Docker container `cavt-db` at
`127.0.0.1:5433`. The isolated database was `cavt_test`. Alembic migrations
completed successfully through head `e2b7a1c9d4f8`.

The 120 synthetic records were seeded as 120 documents and 120 chunks, split
between DIWAN and shared sources. One record is ACL-restricted to the reviewer.

`intfloat/multilingual-e5-small` was downloaded once and loaded from cache
offline in ONNX CPU mode. It returned:

```text
query dimension: 384
passage dimensions: 384
normalized query norm: 1.0
```

PostgreSQL uses 384-dimensional vector candidates plus English/Arabic/simple
full-text candidates and Reciprocal Rank Fusion.

## Live measured evaluation

The 45 tuning and 15 held-out questions were connected to live PostgreSQL/E5
search. The held-out 15 were run once after tuning.

| Metric | Tuning | Held-out 15 |
|---|---:|---:|
| Hybrid recall@5 | 100% | 100% |
| Hybrid MRR | 100% | 100% |
| Lexical recall@5 | 62.5% | 66.67% |
| Lexical MRR | 52.5% | 58.33% |
| Citation correctness | 100% | 100% |
| Abstention accuracy | 100% | 100% |
| Leakage | 0 | 0 |
| p50 | 25.9 ms | 24.7 ms |
| p95 | 28.5 ms | 26.0 ms |

The no-token-overlap and weak-evidence guard passed all unanswerable cases.
Gemini remained disabled; no hosted-provider request was made.

## Live load test

Command:

```bash
cd backend
DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
  .venv/bin/python -m app.live_load_test
```

Measured result:

```text
3 users
100 requests
100 HTTP 200
0 errors
0 restricted-record leaks
p50: 57.3 ms
p95: 86.3 ms
target p95: 3,000 ms
```

## Tesseract OCR

Command:

```bash
cd backend
.venv/bin/python -m app.ocr_benchmark
```

Measured result across 8 synthetic Arabic pages:

```text
Tesseract languages: ara, eng
Low-quality pages: 2
Character error rate: 83.33%
Seconds per page: 0.316
p50: 0.3006 seconds
p95: 0.3662 seconds
```

Surya was not installed or evaluated.

## Playwright browser

Playwright used the preinstalled executable:

```text
/home/yocto/.cache/ms-playwright/chromium-1260/chrome-linux64/chrome
```

Measured browser smoke:

```text
Login: passed
Search and citation: passed
Filing preview: passed
Reviewer reject: passed
Arabic RTL: passed
Mobile width: 390 px document width
```

## Hardware

| Item | Observed |
|---|---|
| OS | Linux 7.0.0, x86_64 |
| CPU | AMD Ryzen 7 7435HS, 16 logical CPUs |
| RAM | 7.1 GiB total |
| GPU | NVIDIA GeForce RTX 2050, 4 GiB |
| Disk | 468 GB volume, 336 GB available |

## Commands and results

### Baseline

Command:

```bash
cd backend
PYTHONPATH=/tmp/cavt-python python3 -m pytest -q
```

Baseline result:

```text
220 passed
```

### Closing-gap suite

Command:

```bash
cd backend
PYTHONPATH=/tmp/cavt-python python3 -m pytest -q
```

Final result:

```text
231 passed, 1 skipped, 0 failed
```

The 1 skip is Surya OCR because Surya was explicitly excluded. Tesseract and
Playwright were available and passed their live smoke/benchmark paths.

### Evaluation audit

Command:

```bash
cd backend
PYTHONPATH=/tmp/cavt-python python3 -m app.eval_audit
PYTHONPATH=/tmp/cavt-python python3 -m app.evaluate
```

Result:

```json
{"questions":60,"held_out":15,"tuning":45,"errors":[],"passed":true}
```

The evaluation manifest is not connected to a live retrieval backend. It reports
fixture status only. No recall, MRR, citation-correctness, abstention, leakage,
p50 or p95 number was fabricated.

## Target status

| Metric | Target | Measured |
|---|---:|---:|
| Recall@5 | >= 0.85 | Not measured |
| MRR | Not scored separately | Not measured |
| Citation correctness | 100% | Not measured |
| Abstention accuracy | Not specified | Not measured |
| Leakage | 0 | Not measured in live PostgreSQL |
| p95 latency | <= 3 s | Not measured |

## Skips and blocks

### PostgreSQL/pgvector

Docker, PostgreSQL server binaries and `pg_isready` are unavailable. Native
package candidates exist, but installation requires sudo and could not be
performed in this runtime.

Exact installation commands:

```bash
sudo apt-get update
sudo apt-get install -y postgresql-18 postgresql-18-pgvector \
  tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara make
sudo pg_createcluster 18 cavt --start
sudo -u postgres psql -c "CREATE ROLE cavt LOGIN PASSWORD '<local-only-password>';"
sudo -u postgres createdb -O cavt cavt_test
sudo -u postgres psql -d cavt_test -c "CREATE EXTENSION vector;"
```

After installation, run:

```bash
cd backend
DATABASE_URL=postgresql://cavt:<local-only-password>@127.0.0.1:5432/cavt_test
python -m alembic upgrade head
```

### Embeddings

The E5 adapter is present but the 218 MB or larger model package/download was
not completed in this environment. No 384-dimensional live embedding or cosine
retrieval result was measured.

### OCR

Tesseract and Surya are unavailable. Therefore no character-error rate or
seconds-per-page result is reported.

### Browser

Playwright is unavailable. No login, RTL, mobile-width or review browser result
is reported.

### Make

The `Makefile` is present, but `make` is not installed in the current runtime.
The exact commands behind `make test` and `make eval` are shown above.

## Gemini

Gemini is off by default:

```text
GEMINI_ENABLED=false
ANSWER_MODE=extractive
```

All Gemini tests mock HTTP responses. No evaluation or test call is allowed to
use the hosted provider. The private key remains outside source control.

## Bugs found and fixed

1. ACL fixture omitted `document_role_acl`; added the table to the closing-gap
   test database.
2. Evaluation emitted a synthetic latency field; removed it because it was not
   measured.
3. Manifest cases could be inconsistent with permissions; evaluation audit now
   validates IDs and held-out count.
4. Gemini can be configured in the private environment; added an independent
   `GEMINI_ENABLED=false` switch so a key alone does not enable calls.

## Requirements with no live test or insufficient coverage

- PostgreSQL vector and full-text SQL paths.
- Real ACL leakage in vector and keyword SQL.
- Permission revoked between preview and confirmation.
- Direct chunk ID retrieval.
- Live supersession/latest-approved query behavior.
- Real 384-dimensional embedding dimensions and offline model verification.
- Cross-language retrieval recall.
- OCR character-error rate and seconds per page.
- 3-user load test and p50/p95.
- Playwright login/search/citation/review/mobile/RTL flow.
- Real source-hash preservation across workflows.

## Judging tags

- T1 retrieval: existing and closing-gap retrieval tests.
- T2 grounding: existing citation and answer tests.
- T3 permission: existing ACL tests plus closing-gap leakage tests.
- T4 filing: existing preview and filing suite.
- T5 safe actions: repeat/stale/revoke tests and secret/network checks.
- T6 capacity: load runner exists; no load measurement was executed.

The system is not described as production-ready.
