# CAVT architecture

Local-only, extractive bilingual demo; corpus data is synthetic.

```mermaid
flowchart TD
  F["Local PDF/DOCX"] --> P["pypdf / python-docx"]
  P --> C["Pages · weak-text flag · 300-word chunks"]
  C --> E["E5 passage vectors · 384-D"]
  E --> DB["PostgreSQL 18 + pgvector · pages/chunks/ACL"]
  U["Browser"] --> JWT["FastAPI login · JWT"]
  JWT --> Q["Query E5 + PostgreSQL full text"]
  Q --> A["ACL-filtered vector + keyword candidates"]
  A --> R["Weighted RRF · abstention cutoff"]
  R --> H["Hydrate evidence · recheck ACL"]
  DB --> A
  DB --> H
  H --> X["Pinned ONNX CPU passage-window reranker"]
  X --> G["Extractive answer · validate evidence IDs"]
  G --> V["ACL-filtered prior-version chain"]
  G --> T["Agreement task · group authorized same-partner evidence by date"]
  V --> C["Citations include exact quote, document ID, source, status, date, version"]
  T --> C
  C --> UI["Answer · highlighted quote · source/status"]
  UI --> W["Filing preview"]
  W --> V["Assigned reviewer · simulated approve/reject"]
```

## Runtime facts

- [`LocalFixtureIngestionAdapter`](./backend/app/ai/local_ingestion.py) parses
  local PDF/DOCX and creates 300-word chunks.
  [`MultilingualE5QueryEmbeddingAdapter`](./backend/app/ai/search_e5.py) uses
  `intfloat/multilingual-e5-small`, `query: `/`passage: ` prefixes, max length
  512, masked-mean pooling, normalization, and 384 dimensions on ONNX CPU. Its
  model revision is not pinned in code.
- [`DocumentSearchService`](./backend/app/services/document_search.py)
  applies ACL predicates before vector and full-text ranking, considers 100
  candidates per path, then fuses with RRF `k=60`, vector weight `1.25`, and
  keyword weight `1.0`. PostgreSQL configs are Arabic/English/simple; Arabic
  aliases are applied. The search abstention cutoff is `0.016`.
- [`AnswerOrchestrationService.ask`](./backend/app/services/answer_orchestration.py)
  searches the top 10, rehydrates and rechecks access, then uses the pinned
  [`cross-encoder`](./backend/app/ai/answer_reranker.py) revision
  `71cee4be46041e0d204350b57189e5903fe735e1`. The CPU reranker uses max length
  384, batch size 32, and the answer orchestration abstains below score `0.2`
  except for the separately guarded paired-conflict path. It scores adjacent
  two-sentence passages with title, document type, and status context. Near-tied
  candidates prefer active/approved status unless the question asks for a
  superseded version. Explicit record numbers must match an authorized
  candidate's document ID or the answer abstains. Evidence IDs are validated
  before citations are returned. The cited document's supersedes chain is
  followed only while each prior version passes the same read ACL predicate.
- In PostgreSQL mode, application startup loads the local reranker before
  readiness so the first user request does not pay the model initialization
  cost. SQLite demo mode does not load it.
- The UI defaults answer language to Auto and estimates the question language
  from Arabic versus Latin letter counts. If the chosen answer language differs
  from the citation's language, the exact extractive quote is preserved and a
  fixed note explicitly says no machine translation was performed. Citation
  dates render in an isolated LTR span, including on RTL pages.
- For the `agreements` task, the extractive adapter can return up to three
  retrieved, ACL-hydrated passages for the single partner named in the
  question, ordered by document date. It does not retrieve outside the
  authorized top 10. Citations expose source, status, date, version, and the
  exact quoted passage.
- [`FilingWorkflowService`](./backend/app/services/filing_workflow.py) keeps
  filing suggestions as reviewable previews; source files are not changed.
  The web client is plain HTML/CSS/JavaScript served by FastAPI, not the
  React/Vite/TypeScript proposal in the briefs.

Runtime versions are pinned in
[`requirements.lock.txt`](./backend/requirements.lock.txt); measured versions
include Python 3.14.4, FastAPI 0.168.4, ONNX Runtime 1.32.0, and Transformers
4.57.6. The environment used PostgreSQL 18 with pgvector extension 1.0.0.
No live DIWAN/shared-folder connector or hosted provider is configured.
Detailed holdout results and limitations are in
[`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md) and [`LIMITATIONS.md`](./LIMITATIONS.md).
