# CAVT MVP readiness report

## Implemented

- FastAPI authentication and document ACL enforcement.
- ACL-filtered answer citation hydration.
- Filing preview, revision, reviewer, expiry, audit, and simulated confirmation workflow.
- Bilingual responsive frontend.
- Optional Gemini answer provider kept in backend-only environment configuration.
- Synthetic 120-record corpus generator.
- 60-question evaluation manifest with 45 tuning and 15 held-out questions.
- Local offline PDF/DOCX fixture parser.
- Arabic text normalization helper.
- `/api/health` and `/api/ready`.
- Docker Compose/PostgreSQL/pgvector scaffold.
- Existing 218-test backend suite, including ACL, stale preview, and citation tests.

## Demo only

- SQLite lexical search.
- Deterministic extractive answer adapter.
- Synthetic corpus and evaluation fixture.
- Local PDF/DOCX parser uses placeholder embeddings.

## Blocked until environment/institutional data is available

- Real DIWAN and shared-folder connectors.
- Production PostgreSQL/pgvector migration run.
- Downloaded and benchmarked e5-small embeddings.
- OCR benchmark between Surya and Tesseract.
- 100+ authorized institutional records.
- Measured recall, citation correctness, leakage, and p95 latency.
- Three-concurrent-user load result.
- Real Arabic cross-language retrieval.
- Local LLM and reranker benchmark.

## Security status

No Gemini key or private `.env` value is tracked. `Report.pdf` and personal data
are excluded from the demo corpus and external AI prompts.
