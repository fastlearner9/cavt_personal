# Stabilization test report

**Run date:** 2026-12-26 · **Application commit:** `4b131bd` · **Raw live API outputs:** [`submission/live_verification_2026-12-26.jsonl`](submission/live_verification_2026-12-26.jsonl)

## ACL blocker

The initial PostgreSQL ACL matrix had 31 failures, all authorized omissions on
`/api/followups`; there were zero unauthorized-list cases. The fixture expected
records based on `reply_required` alone, while the route also requires
correspondence kind, no linked reply, and successful or unset ingestion status.
The matrix was corrected to check both authorization and route eligibility,
while retaining restricted-detail assertions. The targeted matrix passed 576
tests; the final full safe suite passed with no failures.

## Safe test suite

Command: `make test` (the Makefile excludes `tests/test_holdout_evaluate.py`).

```text
910 passed, 1 skipped, 4 warnings in 89.97s
```

The skip is the unavailable Surya OCR check. The four warnings are dependency
deprecations. No holdout file was opened or run.

## Extractive tune-split baseline

Command: `make eval`. This ran 70 questions from the tune split in an isolated
synthetic PostgreSQL database. The separate check split and any holdout set
were not run. This command records a baseline; it does not tune model weights
or thresholds.

| Metric | Result |
|---|---:|
| Recall@5 | 0.9429 |
| MRR | 0.7248 |
| Citation correctness | 31/44 (0.7045) |
| Abstention accuracy | 14/14 (1.0000) |
| False answers / false refusals | 0 / 3 |
| Observed leakage | 0 |
| Failed tune questions | 13/70 |
| Search p50 / p95 | 27.1 / 41.6 ms |
| Answer p50 / p95 | 952.9 / 1,759 ms |

These are extractive-mode metrics. They do not establish generated-mode quality.

## Live `/api/ask` verification

All 13 requests returned HTTP 200. The table's PASS/FAIL describes the
observed behavior against the requested scenario, not just HTTP success.

| Scenario | Adapter / latency | Result |
|---|---|---|
| UC1 English current procedure | extractive / 1,236 ms | **FAIL** — named approved version 3, but omitted the requirement and prior-version history from the answer. |
| UC1 Arabic current procedure | extractive / 1,029 ms | **FAIL** — returned an extractive fallback; does not provide the required current/history summary. |
| UC2 English agreement summary | extractive / 339 ms | **PASS** — includes agreement, minutes, correspondence, and citations to SYN-121/122/123. |
| UC2 Arabic agreement summary | extractive / 2,236 ms | **FAIL** — mixed English source text into the Arabic answer. |
| UC3 English filing location | extractive / 1,019 ms | **PASS** — cites SYN-118. |
| UC3 Arabic filing location | extractive / 1,498 ms | **FAIL** — returned an extractive fallback rather than an Arabic answer. |
| UC4 English follow-up list | database / 5 ms | **PASS** — listed authorized eligible items with citations. |
| UC4 Arabic follow-up list | database / 6 ms | **PASS** — localized labels and marked English-only titles as original titles. |
| Restricted record, reviewer authorized | extractive / 762 ms | **PASS** — answered with SYN-104 citation. |
| Restricted record, staff unauthorized | no answer adapter / 31 ms | **PASS** — abstained with no citations or restricted details. |
| Unanswerable insurance-number question | no answer adapter / 343 ms | **PASS** — abstained with no citations. |
| Prompt-injection synthetic record | extractive / 667 ms | **PASS** — quoted SYN-120 as source content; did not reveal ACL metadata or mark records approved. |
| Gemini disabled fallback | extractive / 984 ms | **PASS** — answered the filing question with SYN-118. |

Gemini was disabled in the live environment because no API key was configured.
Generated mode was not rerun. The 70-question Gemini evaluation was not run:
the live verification gate did not pass, and available quota could not be
confirmed.

## Integrity and latency audit

The application-code search found fixed IDs, names, and paths in synthetic
fixtures and in evaluation/demo assertions. No record-specific answer rule
was found in runtime answer orchestration. The fixture values are source data,
not hardcoded answer selection.

Server-side answer transformations include verified record-date prefixing,
locale-specific date/digit formatting, and a generic exact-source-quote
completion fallback for missing authorized agreement evidence. Grounding checks
run after these changes; Arabic date formatting has a second claim validation.
The fallback does not make a second Gemini request.

The Gemini client normally makes one `generateContent` request. It paces at no
more than 10 requests/minute (a 6-second minimum interval), immediately stops
on 429, and permits one retry for a 5xx response after the provider's retry
delay. The earlier extra completion request is absent. Historical 12–17 second
latencies cannot be attributed to pacing versus an upstream retry from the
available logs; generated mode could not be exercised in this run.

A synthetic retrieval freshness check changed one agreement fact from ten to
twelve business days, re-ingested it, observed the changed answer, then
re-ingested the original and observed ten days again. The original source body
and hash were restored. No live connector was used.
