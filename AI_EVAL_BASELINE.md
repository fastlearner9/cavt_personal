# AI evaluation baseline

**Run date:** 2026-12-26  
**Code branch at run:** `main` at `af2239c`  
**Data:** synthetic only. Holdout cases and `HOLDOUT_RESULTS.md` were not opened or used.

## Commands

- `make test`
- `make eval` (the Make target runs the `tune` split with Gemini disabled and extractive answering)

## Results

### Unit/integration suite

- **855 passed, 1 skipped**, 4 warnings.
- The skipped test requires Surya OCR; it is not counted as passed.

### Tuning split

- Questions: **70** (38 English, 32 Arabic in this run).
- Recall@5: **0.9714**; MRR: **0.7619**.
- Citation correctness: **26/43 (0.6047)**.
- Abstention accuracy: **9/14 (0.6429)**.
- False answers: **5**; false refusals: **3**.
- Permission leakage: **0**.
- Both sources cited for conflicts: **2/2**; superseded records shown as latest: **0**.
- Search latency p50/p95: **0.026 / 0.0439 seconds**.
- Answer latency p50/p95: **0.8699 / 1.5973 seconds**.

These are the baseline run’s measured results. Later comparisons must use the same tuning split and report citation correctness, answer correctness, abstention, false answers/refusals, leakage, fallbacks, and latency. The tuning set may be used for tuning; a separate fresh blind set is still required before enabling generated mode by default.

## Phase 3 extractive guard comparison

**Run date:** 2026-12-26  
**Code branch:** `feature/grounded-bilingual-assistant`  
**Split:** the same `tune` split; no holdout cases or results were opened.

- Tests: **872 passed, 1 skipped**, 4 warnings.
- Recall@5 / MRR: **0.9714 / 0.7619** (unchanged).
- Citation correctness: **26/38 (0.6842)** (baseline: 26/43, 0.6047).
- Abstention accuracy: **14/14 (1.0)** (baseline: 9/14, 0.6429).
- False answers: **0** (baseline: 5); false refusals: **3** (unchanged).
- Permission leakage: **0**; conflict source coverage: **2/2**; superseded shown as latest: **0**.
- Answer latency p50/p95: **0.8804 / 2.0283 seconds** (baseline: 0.8699 / 1.5973 seconds).

The stricter claim checks remove unsupported generated/extractive claims and improve measured abstention and citation correctness, with a modest latency increase. False refusals remain and citation correctness is still incomplete. These are tuning-set measurements, not a generalization claim; generated mode remains disabled by default until it passes the required fresh blind evaluation.

## Current grounded-assistant branch comparison

**Run date:** 2026-12-26

**Code branch:** `feature/grounded-bilingual-assistant`

**Split:** the same 70-question `tune` split, extractive mode, Gemini disabled.

- Tests: **875 passed, 1 skipped**, 4 warnings.
- Recall@5 / MRR: **0.9714 / 0.7619** (baseline unchanged).
- Citation correctness: **25/39 (0.6410)** (baseline: 26/43, 0.6047).
- Abstention accuracy: **13/14 (0.9286)** (baseline: 9/14, 0.6429).
- False answers: **1** (baseline: 5); false refusals: **4** (baseline: 3).
- Permission leakage: **0**; conflict source coverage: **2/2**; superseded shown as latest: **0**.
- Search latency p50/p95: **0.0255 / 0.0453 seconds**; answer latency p50/p95: **0.6455 / 1.5194 seconds**.
- Provider fallbacks: **not exercised by this run** because Gemini was disabled and the extractive adapter was selected directly.

The citation fraction improved, though it has one fewer correct citation and four fewer evaluated citation cases than the original baseline. False answers declined while false refusals increased by one. These are tuning-only outcomes and do not meet the fresh blind-set release gate.
