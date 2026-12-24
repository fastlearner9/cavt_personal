# Backend reconnaissance — phase 3

Status as inspected 2026-12-24. No application files were modified. This report is the only file added on the integration branch.

## Branch and preservation

Integration worktree: `/tmp/cavt-ai-backend-integration`, branch `agent/cavt-ai-backend-integration`, HEAD `79ebc88777de40cbeafc8588ba1e15dd54010a9a`, based directly on `origin/backend`. `main` and `origin/main` remain `56ad3de3406fec95a074955751e725e261a2949b`; `origin/backend` remains `79ebc88777de40cbeafc8588ba1e15dd54010a9a`. The original worktree at `/home/yocto/Downloads/CAVT` remains on main with the same untracked AI files. No tracked edits were present before this report.

The preserved archive is `/tmp/cavt-preservation-20261224/ai-work.tar`. Recorded SHA-256 file contents:

```text
1b3de193f50635c6c2a5ddb3bdddc47a6c91cbdad1a124bda20d083c27b373f5  /tmp/cavt-preservation-20261224/ai-work.tar
```

Independent `sha256sum` matched. `tar -tf` listed 313 entries, including AI package source, all AI tests, Day 4 report/results, datasets, scripts, schemas and other untracked project files. A Day 4 report was independently read from the archive. Ignored `.venv`, `.models`, `.ocr`, caches and bytecode were excluded. The original AI model files and local OCR runtime are outside this backup and remain in the original worktree. No secrets were intentionally included. The archive should still be treated as project data.

## Backend entry point and setup

FastAPI app: `backend/app/main.py`. `backend/app/api/__init__.py` registers health, auth, documents, search, ask and previews routes beneath `/api`. Settings are in `backend/app/config.py`; SQLAlchemy engine/session configuration is in `backend/app/database.py`. Authentication is `backend/app/auth.py`, JWT/password handling `backend/app/security.py`.

The documented environment is a per-backend `backend/.venv`, Python 3.12+, requirements in `backend/requirements.txt`, and private `backend/.env`. The README asks for `DATABASE_URL` and a secret JWT key for authenticated use. The documented backend test command is `cd backend && python -m pytest`. The manifest lists FastAPI, Uvicorn, Pydantic Settings, HTTPX, pytest, SQLAlchemy, psycopg, Alembic, pgvector, pwdlib and PyJWT. No backend `.venv` or `.env` exists in the branch worktree. The original project venv does not contain backend dependencies.

Test attempt used `/home/yocto/Downloads/CAVT/.venv/bin/python -m pytest -q` from the backend directory. Collection failed with 16 import errors, including missing `fastapi`, `sqlalchemy`, `jwt`, `pydantic_settings` and `pwdlib`. No dependencies were installed. `pg_isready` and `psql` are unavailable, and there is no configured `.env`. No database connection or migration was attempted. Backend suite result is **BLOCKED at collection**, not passed. There is no lint/type configuration or lint tool listed in the backend manifest or setup docs. No configured backend lint/type command was found.

Safest reproducible path is for the backend owner to create `backend/.venv` and install the committed requirements there, then run `python -m pytest` from `backend/`. Keep database tests on their existing SQLite/test fixtures. Only test an actual PostgreSQL service after a non-production test URL is deliberately provided. Do not run Alembic against an unknown URL.

## Routes and request flow

- `POST /api/auth/login` returns bearer token. Protected routes depend on `get_current_user`; role names are loaded from the database, not trusted from token role claims.
- `GET /api/documents` and `GET /api/documents/{document_id}` expose a narrow document response and require explicit read ACL.
- `POST /api/search` accepts query and paging; service generates the vector and executes vector plus full-text search.
- `POST /api/ask` routes ask tasks and filing requests. Filing requires the `staff` role and delegates to filing workflow. Other asks delegate to answer orchestration.
- `/api/previews` supports filing preview detail/update/confirm/reject/withdraw routes. Exact request/response types are in `backend/app/schemas.py`.

Current backend identifiers are integer database IDs, with external/source record identifiers also carried in some payloads. Chunk IDs are integers. Search results provide integer document/chunk IDs, page number, original citation text and relevance score. Ask citations are mapped to public `c1` IDs. This differs from the AI package's string document/chunk IDs and direct `Evidence` payloads.

## Authentication, ACL and retrieval

`document_access_condition(user_id, permission)` in `app/auth.py` returns direct user ACL OR role ACL. `require_document_access` applies that condition in the document query and returns the same 404 body for inaccessible and missing IDs.

`DocumentSearchService` (`app/services/document_search.py`) applies the read ACL in both `_vector_search` and `_keyword_search`, before ranking. It excludes failed and partial ingestion, permits success and legacy null status, and only vector-searches non-null `vector(384)` values. Vector ordering uses pgvector cosine distance. Keyword search uses PostgreSQL `simple` `to_tsvector` / `plainto_tsquery`, then reciprocal-rank fusion with k=60. It is FTS, not Arabic/English stemming. Search endpoint’s embedding dependency currently raises 503 until overridden/wired.

## SQLAlchemy and migrations

Main models: `backend/app/models.py`. Documents have integer primary key, logical family UUID, version, owner, source identity, reference, family, language, status, date, kind, department, superseded-document FK, `closed_by` string, due date, partner, ingestion status and warnings. `DocumentPage` currently stores `page_number`, original text and weak OCR. `Chunk` stores original and normalized text, integer page number, chunk index, and `Vector(384)` with normalized text search support. ACL tables support user and role grants. Alembic revisions are in `backend/migrations/versions/`; initial revision creates pgvector extension and tables. Subsequent migrations add metadata/role ACL, page/staging columns, ingestion status/vector, and `closed_by`.

## `record_links`

`RecordLink` table fields are integer `id`, integer `source_document_id` and `target_document_id` foreign keys to `documents.id`, string `relationship_type` length 100, and timestamp `created_at`. Source and target indexes exist. There is no shown check constraint or uniqueness constraint for type, self-link, or duplicate edge. ORM has outgoing/incoming relationships. The table is a generic typed directional link shape, but the inspected schema does not constrain or enumerate allowed relationship semantics. No relationship expansion service/query was found in the current route/service tree. Therefore `reply_to`, `supersedes`, and `closure_evidence` are not verified supported behaviors. `supersedes_document_id` separately models version direction. `closed_by` is a string column rather than a verified FK/link relation.

A future migration/adapter must define accepted type values and direction, validate endpoints and duplicate/self edges, and add authorization predicates for both source and target in every traversal query. A link is not a grant. No `family_complete` field or verified complete-authorized-family query was found. The AI must receive false/unknown unless the backend explicitly checks all family members within the caller’s authorized scope.

## Citation hydration

`AnswerOrchestrationService` (`app/services/answer_orchestration.py`) selects candidates from already scoped search results, hydrates chunks joined to documents under read-access conditions, validates provider citation references against hydrated evidence, and maps original text and metadata to public `AskCitation`. Citation content is returned in the ask response. The document read route rechecks ACL when fetching a document. No separate citation-open endpoint was found, so click-time source access flow must be confirmed. The existing stored page schema has integer `page_number`, and the answer citation has page number. DOCX logical locator `body` cannot be represented through this shape without an optional locator field or another public locator convention. Do not map body to page 1.

## Filing preview, approval and audit

`FilingWorkflowService` (`app/services/filing_workflow.py`) creates a persisted preview, assigns reviewer, stores proposed fields and guide citation, expiry and revision, and audits preview creation. Preview routes use authenticated user context. README states confirmation is simulated and does not modify source documents; transition endpoints use `If-Match` revision, repeated/stale transitions return 409, and previews recheck report and guide access. Audit service appends events within caller transaction. Tests include preview access revocation/missing parity and stale revision handling.

This is meaningful implementation, but Phase 3 did not execute backend tests due missing dependencies. I therefore do not verify duplicate/replayed approval behavior, concurrent confirmation transaction safety, revocation race safety, or audit completeness. Existing tests mention stale revision and revoked citation/preview access. No verified test for duplicate idempotency key, concurrent approvals or full audit event assertions was run. Inspect transition implementation and tests in Phase 4 before any security conclusion.

## AI/backend contract matrix

|Concern|Backend branch|Preserved AI package|Small boundary|
|---|---|---|---|
|Ingest request|`app.ai.ingestion.AIIngestionAdapter.ingest(source, Path, backend DocumentMetadata)`|`app.ai.ingestion.ingest` same conceptual signature, distinct Pydantic class and richer Page/Chunk/result fields|Backend adapter converts backend metadata to AI metadata, invokes package, validates mapped result; backend persistence remains in `DocumentIngestionPersistenceService`|
|Page/chunk|Backend integer chunk IDs, integer physical page, original/normalized text and vector|String stable IDs, page plus `Page.method` and optional `locator`; chunk embeds 384-vector|Explicit mapper and backend-owned integer identity. Add nullable logical locator to page/chunk/API as additive change for DOCX; keep physical page null/absent for body|
|Metadata|Backend own `app.schemas.DocumentMetadata`; document table stores many fields and ACL separately|AI own strict Pydantic models with family, roles, kind, dates, partner, links, plus optional program/reporting period|Map only trusted backend metadata; never map roles from AI/content. Preserve roles in backend ACL tables|
|Embeddings|384 pgvector and backend adapter protocol|E5 small ONNX, prefixes, masked mean, L2 normalization|Implement backend `AIQueryEmbeddingAdapter` with one process-wide lazy AI session. Confirm installed deps and Python versions|
|Retrieval|Backend-owned ACL-scoped vector and FTS queries, integer IDs, current fixed RRF|AI `fuse(list[str], list[str])`, RRF k=60|Keep database candidate fetch in backend. Adapter maps integer ranking IDs and calls fusion or backend preserves existing RRF. Do not duplicate production DB retrieval|
|Answer|Backend `AnswerGenerationAdapter` accepts `AnswerGenerationRequest`, returns `AnswerGenerationResult` with cited items|AI `compose(task, question, locale, list[Evidence]) -> AnswerResult`, string IDs and chunk_ids|Adapter maps authorized hydrated evidence in, validates result, maps string IDs back to integer chunks. Backend revalidates citations and public IDs|
|Filing|Backend preview service persists suggestions, reviewer/expiry/revision and audit; `FilingFields`|AI `suggest(DocumentRecord, list[GuideRule]) -> FilingSuggestion`|Use AI as pure deterministic recommender. Map backend-authorized report + guide rules. Backend owns preview, confirmation, revision, permissions and audit|
|Follow-up|No follow-up API route/service found in inspected tree|AI `followups(list[DocumentRecord], date) -> FollowupResult`|Add a backend orchestration service after authorized typed relationship queries. No AI-side database access|
|Errors/partial|Backend adapter errors and ingestion status; persistence service handles status|AI typed result success/partial/failed and explicit warnings|Map AI validation/config errors to sanitized backend adapter errors. Preserve partial result/warnings. Persistence policy must not replace valid prior version on partial/failure|
|Citation locator|Public AskCitation has page|AI Evidence has `locator` and backend Page does not|Add optional locator with backward-compatible schema/API, show body as “Document body” / “متن المستند”|

### Overlapping paths under `backend/app/ai`

These files exist in both implementations and must not be bulk-copied over each other.

|Path|Current owner in each tree|Behavior|Adapter recommendation|
|---|---|---|---|
|`__init__.py`|Backend branch|Exports backend protocols/adapters/errors|Keep backend exports; add explicit real adapter factory only after dependency configuration|
|`ingestion.py`|Backend branch|Protocol and adapter error only|Keep protocol; implement adapter in a new module importing AI package under a distinct module path/package name|
|`answer.py`|Backend branch|Backend evidence/request/result/provider protocol|Keep backend contract and bridge to AI compose|
|`answer_mock.py`|Backend branch|Mock generation provider|Keep for tests; production wiring must use real deterministic AI composition|
|`mock.py`|Backend branch|Mock ingestion adapter|Keep for backend unit tests|
|`search.py`|Backend branch|Embedding protocol|Keep and implement its protocol using AI `embed_query`|
|`composition.py`|AI tree only|Grounding, selection and answer orchestration|Import behind backend `AnswerGenerationAdapter`; no direct route coupling|
|`schemas.py`|AI tree only|AI Pydantic records/evidence/results|Keep private/internal. Convert in adapter; public API remains backend schemas|
|`embeddings.py`|AI tree only|ONNX tokenizer/session and normalized E5 inference|Keep one lazy runtime and expose backend adapter; no duplicate model instance|
|`ingestion.py`|AI tree only|Parsers, OCR, normalization, chunking and embedding|Package collision: cannot overlay. Place under a distinct namespace/package or controlled module loader; agree packaging plan first|
|`providers`, `skills`, `grounding`, `retrieval`, `selection`, `discovery.py`|AI tree only|Deterministic business reasoning and pure ID fusion|Preserve; called only with backend-supplied authorized records|

Python package name collision is substantive: backend already owns `app.ai`. Safest first adapter is a distinct top-level package such as `cavt_ai` installed/editable from a separate AI source directory, while backend keeps `app.ai` contracts. The preserved AI source currently lives at `backend/app/ai`; packaging it directly under that path would collide. Decide explicit packaging before copying source. Avoid `sys.path` shadowing or dynamic import tricks. A later clean move can be reviewed separately.

## Security evidence and gaps

Implemented by inspection: authenticated user dependencies, DB role lookup, explicit read/write ACL expressions, ACL predicates before both vector and keyword search, citation rehydration with ACL predicate, source document read ACL, same 404 on forbidden/missing document, filing preview routes, revision preconditions, expiry and audit service. Test files include auth, document access, search, citation/ask, filing previews, audit and persistence.

Not verified in execution: backend test suite is blocked on dependencies. No relationship expansion exists to audit. No complete authorized family enumerator or family_complete assertion exists. No separate citation-open endpoint. Replayed/concurrent approvals and permission revocation races require code/test audit and execution. Restricted and nonexistent public behavior is tested for document/preview paths in existing tests but not every search/reference/relationship/follow-up route. No follow-up route exists. ACL rows are user/role based, but fail-closed behavior for malformed/imported role grants must be tested at persistence boundary. `record_links` itself has no endpoint authorization semantics.

## Minimal integration plan after review

1. Provision the documented backend venv and run untouched backend tests. Confirm test database fixture behavior and no external DB access.
2. Add the preserved AI source as a distinct Python package path, retaining backend `app.ai` protocols and both source trees. Add an adapter module translating Pydantic payloads and string/integer IDs.
3. Wire query embedding and answer composition through existing dependencies. Keep backend scoped retrieval/hydration as sole evidence source.
4. Wire ingestion adapter into current persistence and verify partial/failure does not replace a valid document version.
5. Wire pure `suggest` into current filing preview. Keep all transitions in backend.
6. Add follow-up orchestration after typed, authorization-scoped relationship query exists.
7. Add additive logical locator persistence/API field. Never synthesize a page for DOCX body.
8. Add and run contract, DB, two-user, citation, relation, replay/stale/revoke/concurrency tests using only local non-production DB.

## Exact files likely to be added or modified

Likely add: AI package source under a distinct package root (requires a reviewed move or copy); `backend/app/ai/<adapter module>`; `backend/tests/test_ai_*_integration.py`; potentially an additive Alembic migration for logical locator and relationship constraints/type validation; `docs/ai/backend-reconnaissance.md` (this file) and later an integration report.

Likely modify only after review: `backend/app/api/dependencies.py` for real adapters; `backend/app/ai/__init__.py` only if factory export is needed; `backend/app/schemas.py` for optional locator/follow-up payload; backend ingestion/answer orchestration for conversion; models/migration for relationship constraints if approved. Do not modify authentication, ACL expressions, or filing transaction until tests reveal a concrete issue.

## Risks and unresolved questions

- Backend requirements specify Python 3.12+; AI environment reports Python 3.14. Confirm backend CI/runtime version and ONNX/tokenizer compatibility before deployment.
- Backend mock adapters are currently wired as dependency defaults and search dependency returns 503 until overridden. Determine the intended app configuration/factory.
- `record_links.relationship_type` is unconstrained and current migrations/services do not establish allowed values or expansion.
- Backend `closed_by` is string metadata, not a validated relational FK.
- Existing backend search excludes partial documents, which is correct for authoritative retrieval. Explicit manual weak-OCR review needs a separate authorized metadata path.
- AI currently uses string chunk/document IDs; backend uses integers. Mapping must be per-request, bounded, and discarded after response.
- AI Evidence optional fields need trusted metadata hydration. `program`, `reporting_period`, `family_complete`, locator and some relationships are not confirmed in backend persistence or response models.
- No non-production PostgreSQL URL or service is configured. Do not run migrations or connect to any real database.
- No frontend code exists in the fetched branch. DOCX body display needs frontend owner work.
- Decide whether AI package will be a separate package, subtree, or submodule. Do not overwrite backend `app.ai`.
