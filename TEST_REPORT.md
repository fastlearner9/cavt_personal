# CAVT test report

The report separates the frozen tuning set from the immutable, one-time
holdout. Failed outcomes are reported as failures; skipped tests are not
counted as passed. The system is not production-ready.

## Current full suite

Command: `make test`

```text
832 passed, 1 skipped, 4 warnings in 51.39s
SKIPPED [1] tests/test_ocr_browser.py:35:
Surya is not installed; licence and weights are unverified
```

Result: **passed 832, failed 0, skipped 1**. Warnings were Starlette/httpx
and test-only short JWT-key deprecations. Gemini was disabled and the model
environment was offline.

## Frozen tuning set — before holdout

The latest recorded Phase C tuning run was on the frozen
`backend/eval/questions_phase3.jsonl` at commit `e0b2657`. Its command was
`make eval-phase3`; the current `make eval` selects that same dataset.
Recorded output: recall@5 `1.0`, citations `26/27`,
abstention `2/2`, leakage `0`, contradictions `2/2`, and answer p95
`1.1071 s` overall / `2.6312 s` English. This is a prior tuning-set result,
not the independent holdout result. It was not rerun after the holdout.

## Phase D — immutable holdout v2

Code was committed as `bdbf0a6` before the single evaluation. The file
`backend/eval/holdout_v2.jsonl` was not edited. The reference-only audit
passed: 15 questions, 9 distinct IDs, 4 users, zero missing IDs/users.

Command:

```bash
cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
  TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
  .venv/bin/python -m app.run_eval --holdout eval/holdout_v2.jsonl
```

Measured output: **5 passed, 10 failed**; recall@5 `0.8750` overall
(`0.8000` Arabic, `1.0000` English); MRR `0.7188` overall; strict citation
correctness `5/10` (50%); abstention `2/7`; false answers `5`; false
refusals `0`; forbidden-ID leakage `0`; end-to-end p50/p95
`0.8643 / 2.5354 s`. Arabic p95 was `2.5354 s`; English p95 was
`0.9240 s`. The p95 target of 3 seconds passed, but Arabic recall,
citations, abstention, and total per-question pass rate did not.

The full per-question outcomes and failure reasons are in
[`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md). This was the sole holdout run;
no tuning followed it. No permission leak was found, so no post-holdout
application fix was made.

## Browser and load results

Command: `make browser-test`

```json
{
  "seed": {"documents": 120, "chunks": 120, "restricted_documents": 15},
  "t1_retrieval": "passed",
  "t2_grounding": "passed",
  "t3_permission": "passed",
  "t4_filing": "passed",
  "t5_reviewer_actions": "passed",
  "t6_role_scoped_search": "passed",
  "preview_statuses": {"1": "rejected", "2": "approved"},
  "source_hash_checks": 9,
  "source_hashes_unchanged": true,
  "external_requests_blocked": 0,
  "t6_users_checked": 3,
  "t6_staff_accessible_documents": 110,
  "t6_reviewer_accessible_documents": 110,
  "t6_observer_accessible_documents": 1,
  "arabic_direction": "rtl",
  "arabic_language": "ar",
  "mobile_document_width": 390
}
```

Latest command passed. An earlier browser attempt failed because the
test-flow left the filing task selected after reviewer actions; the smoke flow
now explicitly selects search for the observer session. No product answer or
evaluation expectation was changed.

Command: `make load-test`

```json
{
  "concurrency": 3,
  "requests": 100,
  "http_200_count": 100,
  "errors": 0,
  "document_results_checked": 1373,
  "permission_violations": [],
  "p50_seconds": 0.0736,
  "p95_seconds": 0.0806,
  "target_p95_seconds": 3.0
}
```

Result: **100 passed, 0 failed, 0 skipped**. This is one local synthetic
query shape and does not measure cold-start or peak RAM.

## Phase E — OCR recheck

Pillow `features.check("raqm")` returned `True`. Tesseract was `5.5.0` with
`ara`, `eng`, and `osd` installed. The benchmark uses `ara+eng`, PSM 6, 300
DPI, grayscale/autocontrast, and a binary threshold at 165.

Command:

```bash
cd backend && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  .venv/bin/python -m app.ocr_benchmark
```

Result: **8 pages, 0 failed, 0 skipped**. CER uses NFC/whitespace-normalized
reference text versus raw Tesseract output, divided by reference characters;
it no longer applies an RTL reversal to OCR output.

| Page quality | Pages | CER | Mean seconds/page |
|---|---:|---:|---:|
| Clean | 6 | 34.88% | 0.1985 |
| Low quality | 2 | 0.00% | 0.1924 |

Overall mean was `0.1970 s/page`, p50 `0.1976 s`, p95 `0.2265 s`. Pages 1
and 3 produced empty OCR output; the other six matched the generated text.
The low-quality score is only two easy synthetic lines and should not be
treated as representative document OCR performance. The previous 43.41% /
44.00% figures used a different, incorrect renderer/output normalization and
are not directly comparable.

Sample: [page 2 image](./backend/eval/ocr_sample.png). Ground truth:
`إجراء إدارة المراسلات رقم 2`. Raw Tesseract output:
`إجراء إدارة المراسلات رقم 2`.

## Environment and remaining checks

- Python 3.14.4; PostgreSQL 18; pgvector extension 1.0.0.
- 120 synthetic documents, 120 chunks, 15 restricted; no live DIWAN or shared
  folder connector.
- Host probe: Ryzen 7 7435HS, 16 logical CPUs, 7,412,428 kB RAM, RTX 2050
  with 4,096 MiB. OCR host: Tesseract 5.5.0 with `ara`, `eng`, and `osd`.
- Current OCR measurement is detailed above; clean CER remains high and the
  eight-page synthetic corpus does not establish real-world OCR quality.
- Docker daemon startup, reboot recovery, and physical network-disconnected
  startup remain unverified. `make browser-test` blocked all non-loopback
  browser requests, and evaluation set offline model flags; these do not
  prove the host was physically disconnected.
- Phase F checks: `make -n eval` selected only
  `eval/questions_phase3.jsonl`; it was not run after the holdout. Compose
  syntax validation passed with temporary validation-only environment values.
  `docker compose ps` could not inspect the daemon because access to
  `/var/run/docker.sock` was denied. Startup and reboot commands are in the
  README; run them with Docker administrator access to complete those checks.
- The legacy 60-question manifest is not the active tuning/holdout set; its
  prior audit inconsistencies are not repaired by changing expected answers.
- `make eval` now names the frozen 30-question tuning dataset. It was not
  run after the one-time holdout because the holdout freeze forbids post-holdout
  tuning.
- No Surya test is counted as passed. No hosted provider calls were made.
