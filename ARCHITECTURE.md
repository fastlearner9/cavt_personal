# CAVT architecture and data flow

**Snapshot:** 2026-12-26 · measured application commit `4b131bd` · synthetic corpus only

```mermaid
flowchart LR
  B[Browser] --> A[FastAPI · login and JWT]
  A --> R[Search orchestration]
  R --> ACL1[PostgreSQL ACL filter]
  ACL1 --> Q[PostgreSQL full text + E5 vectors]
  Q --> F[Rank fusion and abstention]
  F --> X[Local ONNX reranker]
  X --> ACL2[Hydrate evidence and check ACL again]
  ACL2 --> G[Extractive adapter in measured runtime]
  ACL2 -. optional, not live-tested .-> M[Gemini answer adapter]
  G --> C[Claim checks and citations]
  M --> C
  C --> B
  I[Local PDF/DOCX fixture ingestion] --> DB[(PostgreSQL 18 + pgvector)]
  ACL1 --> DB
  ACL2 --> DB
```

The user request is authenticated before retrieval. PostgreSQL applies read
permissions during search; the service hydrates the selected passages and
checks access again before composing an answer. The local multilingual E5
embedding, full-text search, rank fusion, and pinned CPU ONNX reranker produce
candidate evidence. The extractive adapter is the live configuration measured
for this snapshot. The Gemini adapter exists in the code, but no API key was
configured for the live run, so generated mode was not verified here.

Answer claims are checked against authorized evidence before citations are
returned. Citations include source record, quote, status, date, and version.
Agreement summaries use authorized agreement, minutes, and correspondence
records. Follow-up lists are database-backed and apply the same read ACL plus
follow-up eligibility filters. Local fixture ingestion parses PDF/DOCX into
pages and chunks; it does not connect to institutional systems.

All evaluation and live API records in this snapshot are synthetic. There are
no live DIWAN or shared-folder connectors. The 2026-12-26 three-user measurement
and full safe test results are in [`CAPACITY_AND_COST.md`](CAPACITY_AND_COST.md)
and [`TEST_REPORT.md`](TEST_REPORT.md).
