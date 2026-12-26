# Six-month roadmap proposal

**Prepared:** 2026-12-26 · based on application commit `4b131bd`

This is a proposal, not completed work or a delivery commitment. Keep the demo
synthetic until institutional approval and the stated evidence gates are met.

| Month | Focus | Exit evidence |
|---|---|---|
| 1 | Resolve current bilingual answer failures, verify Gemini configuration and quota, and separate provider latency from local pacing/retry time. Preserve all ACL and claim checks. | Passing live cases with raw evidence; measured retry/latency data; no opened holdout. |
| 2 | Confirm data ownership, access roles, retention, and deployment boundary. | Written approval and reviewed data-flow/threat model; no real records onboarded before approval. |
| 3 | Design read-only DIWAN/shared-folder connectors with identity mapping, provenance, and ACL synchronization. | Connector tests on approved fixtures, source hashes, and permissions. No connector is claimed until then. |
| 4 | Improve Arabic retrieval and OCR on reviewed representative samples using a separate tuning set. | Bilingual retrieval/citation report with failures; frozen evaluation sets remain untouched. |
| 5 | Verify encrypted backup/restore, cold start, offline start, monitoring, dependency updates, and capacity on the approved host. | Reproducible restore and recovery evidence plus measured cost assumptions. |
| 6 | Consider a limited pilot only if earlier gates pass; train users and rehearse refusal/provider failure cases. | Signed go/no-go, support plan, limitations, and audit-ready evidence. |
