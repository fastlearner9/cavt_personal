# CAVT test report

The report separates the frozen tuning set from the immutable, one-time
holdout. Failed outcomes are reported as failures; skipped tests are not
counted as passed. The system is not production-ready.

## Current full suite

Command: `make test`

```text
855 passed, 1 skipped, 4 warnings in 71.64s
SKIPPED [1] tests/test_ocr_browser.py:36:
Surya is not installed; licence and weights are unverified
```

Result: **passed 855, failed 0, skipped 1**. Warnings were Starlette/httpx
and test-only short JWT-key deprecations. Gemini was disabled and the model
environment was offline.

## Dev-check set via the holdout runner — 20 questions

Command:

```bash
cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
  TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
  .venv/bin/python -m app.run_eval --holdout eval/cavt_dev_check.jsonl
```

The reference audit passed (20 questions, 14 record IDs, 4 users; no missing
references). This is the dev-check set, not holdout v3. The holdout runner was
used unchanged; no question, expected answer, or scorer was edited.

| Metric | Initial run overall | Final run overall | Arabic final (9) | English final (11) |
|---|---:|---:|---:|---:|
| Passed / questions | 11/20 | 19/20 | 8/9 | 11/11 |
| Recall@5 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| Citation correctness | 8/10 (0.8000) | 10/10 (1.0000) | 5/5 (1.0000) | 5/5 (1.0000) |
| False answers / refusals | 2 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Leakage | 0 | 0 | 0 | 0 |
| End-to-end p95 | 1.3830 s | 2.0310 s | 2.1800 s | 1.8060 s |

Initial per-language p95 was Arabic 3.5600 s and English 1.2499 s. Final
request latency excludes model initialization because PostgreSQL-mode startup
now loads the local reranker before the service reports ready.

Initial failure diagnoses and outcomes:

| Questions | Diagnosis | General correction and final outcome |
|---|---|---|
| DEV-01 | The citation and Arabic answer were grounded, but `must_contain` required the English phrase `budget approval` for an Arabic question whose quote used the Arabic equivalent. | No test/scorer change. Remains the sole failed row; this is an expectation-language mismatch. |
| DEV-02 | Expected SYN-121 was retrieved, but the reranker cited related meeting minutes SYN-122, whose selected quote did not establish joint sign-off. | Bilingual query aliases and contextual passage windows; now cites the expected agreement. |
| DEV-03–05, DEV-09–10 | Correct record was retrieved/cited, but an isolated reference-number sentence was selected instead of the adjacent owner sentence. | Rerank adjacent two-sentence passages; all now pass. |
| DEV-06 | Approved guide SYN-118 was retrieved, but a near-tied superseded SYN-003 passage won. | Prefer current status among near-tied passages; now passes. |
| DEV-19–20 | The requested records were ACL-restricted and absent from authorized results; related accessible records were answered instead. Forbidden IDs did not appear. | Require an explicit requested record number to match authorized evidence; both now abstain with zero leakage. |

The final run had one failure, DEV-01, solely due to the English required phrase
in the evaluation row; the Arabic passage itself and citation were valid. No
question-specific answer rule was added.

## Frozen tuning set — 70 questions

Command: `make eval` (PostgreSQL 18 + pgvector, offline E5, 125 seeded records,
15 restricted). This latest tuning run uses the bilingual procurement content
and citation/version fixes in the current worktree; it is not the 30-question
check split or either holdout.

| Metric | Overall | Arabic (32) | English (38) |
|---|---:|---:|---:|
| Recall@5 | 0.8286 | 0.6667 | 0.9500 |
| MRR | 0.6810 | 0.5222 | 0.8000 |
| Strict citation correctness | 19/43 (0.4419) | 6/19 (0.3158) | 13/24 (0.5417) |
| Abstention accuracy | 9/14 (0.6429) | 5/7 (0.7143) | 4/7 (0.5714) |
| False answers / false refusals | 5 / 3 | 2 / 1 | 3 / 2 |
| Leakage | 0 | 0 | 0 |
| Answer p50 / p95 | 0.8091 / 1.4482 s | 0.8593 / 1.4841 s | 0.7308 / 1.2698 s |
| Search p50 / p95 | 0.0299 / 0.0424 s | 0.0304 / 0.0548 s | 0.0297 / 0.0424 s |

At the configured 0.2 threshold, the threshold scan reported 5 false answers
and 3 false refusals. Targets are not met for citations, Arabic recall, or
false answers/refusals.

## Separate check split — 30 questions, one run

Command: `make eval-check`; measured once on commit `3953de9`, before the
subsequent UI, citation-schema, and bilingual corpus corrections. It is
preserved as a historical check result and was not rerun or used for tuning.
Questions, expectations, scorer, ranking, and thresholds remain unchanged.

| Metric | Overall | Arabic (18) | English (12) |
|---|---:|---:|---:|
| Recall@5 | 0.6000 | 0.4000 | 1.0000 |
| MRR | 0.5667 | 0.4000 | 0.9000 |
| Strict citation correctness | 6/15 (0.4000) | 2/10 (0.2000) | 4/5 (0.8000) |
| Abstention accuracy | 6/6 (1.0000) | 3/3 (1.0000) | 3/3 (1.0000) |
| False answers / false refusals | 0 / 5 | 0 / 5 | 0 / 0 |
| Leakage | 0 | 0 | 0 |
| Answer p50 / p95 | 0.8844 / 2.1744 s | 0.8856 / 2.9206 s | 0.7567 / 1.7270 s |
| Search p50 / p95 | 0.0322 / 0.0704 s | 0.0322 / 0.1109 s | 0.0307 / 0.0496 s |

Failed question IDs: `JDG-008`, `JDG-009`, `JDG-010`, `JDG-018`,
`JDG-020`, `JDG-028`, `JDG-030`, `JDG-048`, `JDG-050`. Failures include
retrieval misses and wrong/missing citations; no check-set tuning followed.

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

Command: `make browser-test` (Playwright bundled Chromium)

```json
{
  "seed": {"documents": 125, "chunks": 125, "restricted_documents": 15},
  "t1_retrieval": "passed",
  "t2_grounding": "passed",
  "t3_permission": "passed",
  "t4_filing": "passed",
  "t5_reviewer_actions": "passed",
  "t6_role_scoped_search": "passed",
  "preview_statuses": {"1": "rejected", "2": "approved"},
  "partner_summary_english": true,
  "partner_summary_arabic": true,
  "partner_cited_document_ids": ["SYN-121", "SYN-122", "SYN-123"],
  "source_hash_checks": 11,
  "source_hashes_unchanged": true,
  "external_requests_blocked": 0,
  "t6_users_checked": 3,
  "t6_staff_accessible_documents": 115,
  "t6_reviewer_accessible_documents": 115,
  "t6_observer_accessible_documents": 1,
  "arabic_direction": "rtl",
  "arabic_language": "ar",
  "mobile_document_width": 390,
  "auto_language_arabic": true,
  "auto_language_english": true,
  "explicit_language_mismatch_note": true,
  "procurement_previous_version_ids": ["SYN-125"],
  "citation_date_direction": {"direction": "ltr", "unicodeBidi": "isolate"}
}
```

Latest command passed. Browser assertions also verified Auto detection for
Arabic and English, an explicit language mismatch note without translated
quotes, LTR dates inside RTL citations, the visible document ID and metadata,
readable superseded version `SYN-125`, and Arabic procurement text beyond its
title. Both Partner Delta shortcuts returned the three dated sources.

Command: `make load-test`

```json
{
  "concurrency": 3,
  "requests": 100,
  "http_200_count": 100,
  "errors": 0,
  "document_results_checked": 1373,
  "permission_violations": [],
  "p50_seconds": 0.0759,
  "p95_seconds": 0.0940,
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
- 125 synthetic documents, 125 chunks, 15 restricted; no live DIWAN or shared
  folder connector.
- Host probe: Ryzen 7 7435HS, 16 logical CPUs, 7,412,428 kB RAM, RTX 2050
  with 4,096 MiB. OCR host: Tesseract 5.5.0 with `ara`, `eng`, and `osd`.
- Current OCR measurement is detailed above; clean CER remains high and the
  eight-page synthetic corpus does not establish real-world OCR quality.
- Docker daemon startup, reboot recovery, and physical network-disconnected
  startup remain unverified. `make browser-test` blocked all non-loopback
  browser requests, and evaluation set offline model flags; these do not
  prove the host was physically disconnected.
- Root Compose environment configuration is ignored by Git, and
  `docker compose config --quiet` passed. `docker compose ps` could not reach
  the Docker daemon because access to `/var/run/docker.sock` was denied;
  `make demo` therefore could not be started or readiness-checked here.
- Phase F checks: `make -n eval` selected only
  `eval/questions_phase3.jsonl`; it was not run after the holdout. Compose
  syntax validation passed with temporary validation-only environment values.
  `docker compose ps` could not inspect the daemon because access to
  `/var/run/docker.sock` was denied. Startup and reboot commands are in the
  README; run them with Docker administrator access to complete those checks.
- The legacy 60-question manifest is not the active tuning/holdout set; its
  prior audit inconsistencies are not repaired by changing expected answers.
- `make eval` runs the 70-question tuning split; `make eval-check` ran the
  30-question check split once. The check results above were not used for
  tuning.
- No Surya test is counted as passed. No hosted provider calls were made.
