# Six-month roadmap proposal

This is a proposal, not completed work or a delivery commitment. Progression
requires institutional approval and a successful gate at each stage. The demo
must not be used with real records before privacy, security, and operational
reviews are signed off.

| Month | Proposed focus | Exit evidence |
|---|---|---|
| 1 | Confirm data ownership, institutional approval, retention, access roles, and the allowed deployment boundary. Keep the synthetic-only demo isolated. | Written approval and a threat/data-flow review; no real records onboarded before approval. |
| 2 | Design and implement read-only DIWAN and shared-folder connectors with explicit identity mapping, source provenance, and ACL synchronization. | Connector tests against approved fixtures; source hashes and permission tests pass. |
| 3 | Improve Arabic retrieval and OCR through reviewed, representative samples; preserve the frozen evaluation sets and evaluate any changes on a separate tuning set. | Independent bilingual retrieval/citation/OCR report with failures and ground truth preserved. |
| 4 | Harden filing previews, reviewer assignment, revision checks, audit trails, and source-file immutability. | Browser flows for approve/reject, stale/repeated actions, role changes, and unchanged source hashes. |
| 5 | Verify backup/restore, cold start, offline start, monitoring, dependency updates, and capacity limits on the approved host. | Reproducible restore and recovery evidence; measured capacity and cost assumptions. |
| 6 | Run a limited, approved pilot only if prior gates pass; train users, rehearse failure/refusal cases, and prepare a review package. | Signed pilot go/no-go, documented limitations, support plan, and audit-ready evidence. |
