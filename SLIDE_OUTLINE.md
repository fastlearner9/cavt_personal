# Slide outline

**Prepared:** 2026-12-26 · application commit `4b131bd`

1. **Problem** — bilingual staff need to find and cite records; this demo uses synthetic records only.
2. **Solution** — CAVT retrieves authorized evidence and presents answers with citations; the measured run used the extractive adapter.
3. **Architecture** — FastAPI/JWT, PostgreSQL 18 + pgvector/full-text, local E5 and ONNX reranker, ACL checks before and after hydration, claim validation.
4. **Security** — synthetic-only corpus, restricted authorized/unauthorized live check, unanswerable abstention, and prompt-injection text treated as source content. No live connectors.
5. **Evidence and limits** — safe suite 910 passed / 1 skipped; 70-question tune baseline with 13 failed questions; three-user p95: search 216.2 ms and `/api/ask` 3,684.1 ms; several Arabic/current-procedure live cases failed. Generated mode not live-verified or blind-tested.
6. **Roadmap** — correct answer gaps and measure provider latency; approve data boundary; then consider connectors, Arabic/OCR improvements, recovery/capacity proof, and a gated pilot.
