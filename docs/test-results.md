# Test and evaluation record

Date: 2026-12-26. Branch: `feature/grounded-bilingual-assistant`.

## Reported baseline

The starting results below were supplied with the task and were not rerun in
this environment: extractive tuning strict pass 59/70, citation correctness
26/38, false answers 0, false refusals 3, leakage 0. They are not a result for
the commits in this branch.

## P1 regression investigation

The recorded pre-fix tuning examples were: current-procedure cases JDG003 and
JDG005 cited superseded `SYN-125`; Arabic comparison JDG006 cited unrelated
`SYN-043` and `SYN-091`; filing cases JDG021 and JDG022 cited `SYN-003`; and an
Arabic request could display the English source sentence “No reply document has
been linked.” These are tuning examples from the prior run, not new measurements.

| Symptom | Cause in history | General fix |
|---|---|---|
| Old procedure outranked current | `a5b1d3f` added an E5 ordering path that returned before any lineage-aware latest-version choice; `b25e414` only prefers status for near-tied cross-encoder scores | Carry the DB `supersedes` link into authorized evidence and select its current approved successor for current-version intent |
| Comparison paired unrelated records | `1c809ee` changed conflict pairing to draft/superseded candidates using shared-topic tokens; it did not require a stored version relationship or include the current approved version | Compare only linked current/previous versions and cite both |
| Filing guide lost to a report | `334226f` added the guide and also retained a synthetic training report with overlapping filing text; retrieval had no general approved-guide intent priority | Rank authorized guide evidence for filing intent; include the required reviewer step in the guide |
| Arabic output looked English | `344bdb9` passed the raw locale selection (`auto`) to the display mismatch check even after detecting the question locale; extractive claims remain source excerpts | Pass resolved locale and render a localized fallback notice plus an explicit source-text label |
| Mixed-digit Arabic dates | `34149e6` generated Arabic dates with mixed digit alphabets | Normalize whole date tokens to one digit style in Arabic answers and fixtures |

The `aa708ae` commit was not the source of these regressions; it changed
follow-up detection and evaluation pacing. The fixes are in `8a94007`.
End-to-end after outputs and a question-by-question new tuning comparison are
still blocked by the unavailable PostgreSQL service and evaluator guard, so no
post-fix output is asserted here.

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
- The extractive/Gemini tune-mode guard was fixed in a later commit and its
  three configuration tests pass. `make eval` now passes the mode check but
  stops because PostgreSQL at `127.0.0.1:5433` refuses the connection. No
  current tuning delta is claimed.
- `make load-test` failed before starting the app because port 5433 refused the
  PostgreSQL connection. Three-user latency, errors, CPU, and peak RAM were
  not measured.
- PostgreSQL-only tests for permission revocation between indexing and access,
  plus the PostgreSQL ACL matrix, remain unrun in this environment.

## Holdout handling incident

The earlier full `make test` invocation included
`tests/test_holdout_evaluate.py`, which reads the holdout file as part of a
loader-preservation test. I did not inspect or use any holdout rows for tuning,
but the file was opened by that test. The full-suite result is therefore not
valid under the no-holdout rule. No later command opened the holdout file, and
the holdout was not used for tuning or evaluation.
