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
