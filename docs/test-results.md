# Test and evaluation record

Date: 2026-12-26. Branch: `feature/grounded-bilingual-assistant`.

## Reported baseline

The starting results below were supplied with the task and were not rerun in
this environment: extractive tuning strict pass 59/70, citation correctness
26/38, false answers 0, false refusals 3, leakage 0. They are not a result for
the commits in this branch.

## Changes verified in this workspace

| Commit | Scope | Command | Result |
|---|---|---|---|
| `8a94007` | Version lineage, guide retrieval, locale/source labeling, Arabic dates | `pytest tests/test_ai_answer_adapter.py tests/test_ask_api.py` | 69 passed |
| `a4eb337` | Optional Azure OCR provider, page provenance, OCR benchmark | OCR and ingestion-focused pytest selection | 34 passed, 1 skipped |
| `a4eb337` | Ten synthetic scanned pages | `python -m app.ocr_benchmark` and Azure benchmark module | Tesseract CER 0.0085 / WER 0.0213; Azure CER 0.0085 / WER 0.0426; no empty pages |
| `2ff3124` | Immediate Gemini 429 fallback and cooldown | `pytest tests/test_ai_answer_gemini.py tests/test_ai_answer_adapter.py` | 39 passed |
| Current tree | Security and API regression subset | `pytest tests/test_security.py tests/test_closing_gap.py tests/test_document_access.py tests/test_ask_api.py tests/test_filing_previews_api.py tests/test_ai_answer_gemini.py tests/test_ai_answer_adapter.py` | 127 passed |

Surya is not installed. Azure OCR was called with only the generated synthetic
pages. The Azure benchmark used one page per request; per-page confidence and
page type were recorded. Its lowest confidence was 0.793 on the skewed page,
which is below the application's 0.8 low-confidence threshold.

## Blocked measurements and failures

- Full `make test` could not complete because PostgreSQL at `127.0.0.1:5433`
  refused connections. That attempt reported 294 passed, 6 failed, 1 skipped,
  and 585 PostgreSQL fixture setup errors. The adapter failures found in that
  run were fixed and the focused suite above passed afterward; the full suite
  has not been rerun because the database is still unavailable.
- `make eval` currently rejects the extractive tune invocation: the evaluator
  marks the official tune file as generated-tune mode and requires Gemini.
  No current tuning delta is claimed.
- `make load-test` failed before starting the app because port 5433 refused the
  PostgreSQL connection. Three-user latency, errors, CPU, and peak RAM were
  not measured.
- PostgreSQL-only tests for permission revocation between indexing and access,
  plus the PostgreSQL ACL matrix, remain unrun in this environment.

No holdout cases or holdout result files were opened or used.
