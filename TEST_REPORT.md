# CAVT test report

## Phase 1 — Reproducibility (2026-12-25)

This report contains results reproduced during the current phase. Earlier
unverified load, browser, and OCR figures have been removed rather than carried
forward.

### Environment

- Backend interpreter: Python 3.14.4 at `backend/.venv/bin/python`.
- The installed package set exactly matched `backend/requirements.lock.txt`.
- `pip check`: `No broken requirements found.`
- A separate disposable virtualenv was installed from the lock and used to
  reproduce `make test` and live `make eval` against a newly created empty
  database; it was removed after verification.
- PostgreSQL, queried over the configured database connection: 18.7.
- pgvector extension: 1.0.0.
- Test database: isolated, newly created `*_test` database; no existing database
  was dropped or reset.
- Gemini was disabled, extractive answers were selected, and the E5 model was
  loaded with `HF_HUB_OFFLINE=1`.

Docker API access was denied, so the running container identity was not
independently verified or restarted.

### Full test suite

Command:

```bash
make BACKEND_PYTHON=.venv-repro-check/bin/python test
```

Result:

```text
231 passed, 1 skipped, 0 failed
SKIPPED [1] tests/test_ocr_browser.py:25: Surya is not installed; licence and weights are unverified
```

The Surya test is reported as skipped, not passed. Four dependency/test
warnings were emitted.

### Live evaluation on a fresh database

The isolated database was created empty, then `make eval` ran migrations,
seeded synthetic records, and performed live evaluation through PostgreSQL and
the offline E5 model. The database URL was supplied privately through the process environment and is
intentionally omitted.

Command:

```bash
make BACKEND_PYTHON=.venv-repro-check/bin/python eval
```

Migration and seed output:

```text
Alembic head: e2b7a1c9d4f8
documents: 120
chunks: 120
restricted_documents: 1
```

Measured results:

| Metric | Tuning (45) | Held-out (15) |
|---|---:|---:|
| Hybrid recall@5 | 100% | 100% |
| Lexical recall@5 | 62.5% | 66.67% |
| Hybrid MRR | 100% | 100% |
| Lexical MRR | 52.5% | 58.33% |
| Citation correctness | 100% | 100% |
| Abstention accuracy | 100% | 100% |
| Observed leakage | 0 | 0 |
| p50 search latency | 66.8 ms | 65.9 ms |
| p95 search latency | 70.0 ms | 68.0 ms |

Live output:

```json
{"seed": {"documents": 120, "chunks": 120, "restricted_documents": 1, "created_or_updated": 120}, "evaluation": {"mode": "live-postgresql-e5", "total": 60, "tuning": 45, "held_out": 15, "tuning_metrics": {"hybrid_recall_at_5": 1.0, "lexical_recall_at_5": 0.625, "hybrid_mrr": 1.0, "lexical_mrr": 0.525, "citation_correctness": 1.0, "abstention_accuracy": 1.0, "leakage": 0, "p50_seconds": 0.0668, "p95_seconds": 0.07}, "held_out_metrics": {"hybrid_recall_at_5": 1.0, "lexical_recall_at_5": 0.6667, "hybrid_mrr": 1.0, "lexical_mrr": 0.5833, "citation_correctness": 1.0, "abstention_accuracy": 1.0, "leakage": 0, "p50_seconds": 0.0659, "p95_seconds": 0.068}}}
```

This is the programmatic 60-question set built by `app.evaluate.build_questions`
(45 tuning and 15 held out), not a verified run of the committed
`backend/eval/questions.jsonl` or the new paraphrased evaluation requested in
Phase 3. The committed file and the programmatic set must be audited for
consistency. These metrics are not production evidence.

### Offline embedding check

Command:

```bash
cd backend
DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 .venv/bin/python - <<'PY'
import math
from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter

adapter = MultilingualE5QueryEmbeddingAdapter()
query = adapter.embed_query("offline model verification")
passage = adapter.embed_passages(["synthetic verification passage"])[0]
print(f"query_dimensions={len(query)}")
print(f"passage_dimensions={len(passage)}")
print(f"query_norm={math.sqrt(sum(value * value for value in query)):.6f}")
print(f"passage_norm={math.sqrt(sum(value * value for value in passage)):.6f}")
PY
```

The end-to-end `make eval` run above loaded cached model files offline and
reported live metrics. A separate query/passage embedding probe returned:

```text
query_dimensions=384
passage_dimensions=384
query_norm=1.000000
passage_norm=1.000000
```

### Reproducibility changes

- Test/evaluation Make targets now explicitly use `backend/.venv`.
- `make eval` is the live, offline PostgreSQL/E5 path; it refuses non-test
  databases, checks PostgreSQL/pgvector versions, applies migrations, seeds
  synthetic data, and launches the API on loopback for the run.
- Docker and README dependency installation now use the fully pinned
  `backend/requirements.lock.txt`.
- Compose targets `pgvector/pgvector:1.0.0-pg18`, database `cavt_test`, and
  loopback port `127.0.0.1:5433`.
- No references to the former temporary external environment remain in the repository.

### Phase 1 open problems / next steps

- The separate disposable virtualenv reproduced the locked install and both
  Make targets; it was removed after verification.
- `docker ps` failed with `permission denied` on `/var/run/docker.sock`; Compose
  was parsed and checked, but the actual container image/name could not be
  inspected or restarted. To inspect it with elevated Docker access, run:

  ```bash
  sudo docker ps --format '{{.Names}} {{.Image}} {{.Ports}}'
  ```

- Load, browser, and OCR measurements will be rerun in their relevant phases.

## Phase 2 — Permissions

### Scope and implementation

- Added 15 restricted synthetic records: five reviewer-role records, five
  staff-role records, and five records granted directly to `cavt-staff-two`.
- Added one superseded version fixture to test version-family ACL filtering.
- Added ACL-filtered direct chunk, version-history, and follow-up-list APIs.
- Seeded a synthetic filename per record so denied responses can be checked for
  filename leakage without using real files.
- Added a PostgreSQL integration matrix for four users, 16 restricted/version
  records, and nine surfaces: vector, full-text, hybrid, answer, document ID,
  chunk ID, version history, follow-up list, and filing (576 matrix cases).
- Denied-response checks cover titles, references/IDs, filenames, and source
  snippets. Existing and absent IDs are compared for document, chunk, version,
  and filing responses. Permission revoked after preview is rejected at
  confirmation.

### ACL mutation check

The read ACL predicate was temporarily removed from the shared search
eligibility filters. The targeted PostgreSQL test failed as intended:

```bash
cd backend
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
  .venv/bin/python -m pytest -q tests/test_postgres_permissions.py \
  -k 'vector and cavt-reviewer and SYN-109'
```

```text
FAILED ...[vector-SYN-109-cavt-reviewer]
AssertionError: ('cavt-reviewer', 'SYN-109', 'vector')
1 failed, 577 deselected
```

The ACL predicate was restored before the full-suite run.

### Full PostgreSQL test suite

Command:

```bash
make test
```

Result:

```text
809 passed, 1 skipped, 0 failed, 4 warnings in 23.56s
SKIPPED [1] tests/test_ocr_browser.py:25: Surya is not installed; licence and weights are unverified
```

The skip is not counted as a pass. The test run used PostgreSQL 18 with
pgvector 1.0.0, the offline E5 model, synthetic data, extractive answers, and
Gemini disabled.

### Open problems / next steps

- Docker API access remains unavailable to this process, so the container
  identity has not been independently inspected.
- Phase 3: audit the committed evaluation manifest and run the new paraphrased
  questions without tuning on the held-out set.

The application is not production-ready.
