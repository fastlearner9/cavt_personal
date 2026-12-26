# CAVT 42 — Judge Brief

**Status:** offline synthetic-data demo, not production-ready.

## What it does

CAVT searches synthetic records with PostgreSQL 18/pgvector, full-text and
vector retrieval combined by RRF, then applies an offline ONNX sentence
passage-window reranker. It returns extractive, source-cited answers; unauthorised evidence
is ACL-filtered and rechecked before answer generation. The bilingual UI
supports PDF/DOCX uploads, local OCR for scanned PDFs, evidence-backed
follow-up lists, and filing previews that require reviewer confirmation.
Simulated review never modifies source files. Gemini and all hosted services
are disabled.

## Evaluation — separate datasets

| Metric | Tuning (70; latest corpus) | Check (30; once, prior revision) | Holdout v2 (15, once) |
|---|---:|---:|---:|
| Recall@5 | 0.8286 (AR 0.6667, EN 0.9500) | 0.6000 (AR 0.4000, EN 1.0000) | 0.8750 (AR 0.8000, EN 1.0000) |
| MRR | 0.6810 | 0.5667 | 0.7188 |
| Strict citations | 19/43 (44.19%) | 6/15 (40.00%) | 5/10 (50%) |
| Abstention accuracy | 9/14 (64.29%) | 6/6 (100%) | 2/7 (28.57%) |
| False answers / refusals | 5 / 3 | 0 / 5 | 5 / 0 |
| Leakage | 0 | 0 | 0 |
| Answer p50 / p95 | 0.8091 / 1.4482 s | 0.8844 / 2.1744 s | 0.8643 / 2.5354 s |

Tuning command: `make eval`. The check split was run once on commit
`3953de9`, before the current UI/corpus corrections, and was not rerun.
Holdout v2 was a separate historical one-time run; it was not rerun. None of
the quality, citation, or abstention target rates are met consistently.
Holdout v2 question-level results remain in
[`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md).

An additional 20-question dev-check run used `app.run_eval --holdout` on
`backend/eval/cavt_dev_check.jsonl`: the baseline was 11/20 passed, 8/10
citations, and 2 false answers. After general passage selection, status, and
record-number grounding fixes, it measured 19/20 passed, recall@5 1.0 in both
languages, citations 10/10, false answers/refusals 0/0, leakage 0, and p95
2.18 s Arabic / 1.806 s English. Its sole remaining failure is an English
required phrase in a row whose Arabic answer and quote are otherwise grounded.
This is a dev-check result, not holdout v3.

## Security, browser, and capacity evidence

The test corpus contains 125 synthetic records, 15 restricted. The latest
`make test` passed **851**, failed **0**, skipped **1** (Surya unavailable;
not counted as passed). Latest `make browser-test` passed T1–T6, including
English and Arabic Partner Delta timeline summaries citing dated records
`SYN-121`, `SYN-122`, and `SYN-123`. It also verified Auto language detection,
the untranslated-quote mismatch notice, LTR dates, and the readable superseded
procurement version. Reviewer approve/reject both passed;
11 source-hash checkpoints were unchanged; no browser request escaped
loopback. Three distinct role accounts were checked. Latest `make load-test`
completed 100/100 requests at concurrency 3 with 0 errors and 0 permission
violations; p50 75.9 ms, p95 94.0 ms.

Measured host: Ryzen 7 7435HS, 16 logical CPUs, about 7.1 GiB RAM, RTX 2050
4 GiB. Search and reranking use CPU. OCR uses Tesseract 5.5.0 with Arabic and
English data. The 8-page synthetic OCR benchmark measured 34.88% CER on six
clean pages and 0% on two simple low-quality pages; two clean pages returned
empty output. These measurements do not establish real-world OCR quality.

## Known gaps and reproduction

The prior-revision 30-question check set measured Arabic recall 0.40 and
citation correctness 40%; it was not rerun. The 70-question tuning result
(44.19% strict citations and five false answers) predates the latest general
reranker and abstention fixes and was not rerun afterward. No live
DIWAN/shared-folder connector exists.
Docker reboot recovery and physically disconnected-network startup have not
been verified. Surya is skipped, not passed. The system has not undergone
institutional approval or production security review.

Reproduce the measured suites with `make test`, `make eval`, `make eval-check`,
`make load-test`, and `make browser-test`. The latest tuning measurement used
the current bilingual corpus before the dev-check-driven reranker and
abstention changes; the check split remains the one-time result from `3953de9`.
Start the local demo with `make demo`; the local seeded accounts use password
`1234`: `cavt-staff`, `cavt-staff-two`, `cavt-reviewer`, and
`cavt-load-observer`. Holdout v3 has not been supplied or run.
