# CAVT AI Documentation Officer backend

Minimal FastAPI foundation for local development. Requires Python 3.12 or newer.

## Setup

Run these commands from the repository root:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.lock.txt
cp backend/.env.example backend/.env
```

The lock file pins the complete backend environment. If your configured package
index is missing dependencies, install the same lock from PyPI instead:

```bash
backend/.venv/bin/python -m pip install --index-url https://pypi.org/simple \
  -r backend/requirements.lock.txt
```

## Database configuration

Copy `.env.example` to `.env` if you have not already, then configure
`DATABASE_URL` for local PostgreSQL. For the default local Compose password,
use `postgresql://cavt:cavt-local-only@127.0.0.1:5433/cavt_test?sslmode=disable`.
Keep `backend/.env` private and do not commit or share its contents. Local
connections disable SSL; non-local PostgreSQL connections require SSL.

Set `CORS_ALLOWED_ORIGINS` in `.env` to a JSON array containing the exact frontend
origins that should be allowed, for example:

```dotenv
CORS_ALLOWED_ORIGINS=["http://localhost:3000"]
```

The default empty list allows no cross-origin browser origins.

To verify connectivity from `backend/` without displaying connection details:

```bash
backend/.venv/bin/python - <<'PY'
import sys

from sqlalchemy import text

from app.database import get_engine

try:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()
except Exception:
    print("Database connection failed; details suppressed.", file=sys.stderr)
    sys.exit(1)

print("Database connection successful.")
PY
```

The database engine is created only when `get_engine()` is called. The app can
start and serve its health endpoint without `DATABASE_URL`; no tables or
migrations are created by this setup.

## Local synthetic demo

The browser demo can run without Neon or Gemini using a disposable local SQLite
database and clearly synthetic records. Do not set `DEMO_MODE=true` against a
PostgreSQL database: demo mode rejects non-SQLite URLs. From `backend/`:

1. Install the requirements and set a private random `JWT_SECRET_KEY` in
   `backend/.env`.
2. Set `DEMO_MODE=true` and `DATABASE_URL=sqlite:///./cavt_demo.db` in that
   private `.env` file.
3. Initialize the empty local database and capture its randomly generated
   account passwords:

   ```bash
   .venv/bin/python -m app.demo
   ```

4. Start the server on its default loopback address:

   ```bash
   .venv/bin/python -m uvicorn app.main:app --reload
   ```

5. Open <http://127.0.0.1:8000/> and sign in as `demo-staff` or
   `demo-reviewer` using the one-time passwords printed by the initializer.

The initializer refuses to seed an existing demo database with users. Remove
only `backend/cavt_demo.db` if you intentionally want to reset the local demo;
the database is ignored by Git. It creates five shared synthetic records and
one reviewer-only synthetic record. The demo search is a small Unicode lexical
matcher that enforces the existing document ACL in its database query. It is
not the production vector/semantic search implementation and does not perform
Arabic stemming or cross-language retrieval. The answer adapter returns an
extractive passage; agreement and follow-up tasks are retrieval prompts, not
timeline or workflow analysis. The demo filing adapter reads literal
category/department/path/tag fields from authorized guide evidence; it is a
deterministic mock, not a language model. Filing suggestions use the existing
persisted preview and reviewer workflow; confirmation remains simulated.

The UI is served by FastAPI from the same origin. It stores the bearer token in
tab-scoped `sessionStorage` and clears it on sign out. Never expose the local
demo server to an untrusted network, and use only the generated synthetic
records.

## Local document fixtures

The local fixture resolver supports the logical sources `diwan` and `shared`;
these labels do not connect to either external system. Set
`DOCUMENT_FIXTURE_ROOT` to the configured fixture directory. Its default is
`backend/fixtures`, and relative values are resolved from `backend/`.

Place PDF fixtures under `<fixture root>/<source>/<file_ref>.pdf`. `file_ref` is
an opaque backend-issued token, not a path. The resolver accepts PDF files only
and does not create or populate fixture files.

## Offline folder import

Folder imports are stored in a separate local PostgreSQL database. The importer
derives its name by appending `_imported` to `DATABASE_URL`'s database name, or
uses `IMPORTED_DATABASE_URL` when explicitly configured. The base and imported
databases must be on the same local PostgreSQL server; importing to a remote
database is rejected. The importer copies account and role records from the
base database so users can sign in, but does not copy its documents.

Use the existing local Docker PostgreSQL service and configure
`backend/.env` with its loopback `DATABASE_URL`. Then:

```bash
make import DIR=incoming ARGS=--dry-run
make import DIR=incoming
```

The dry run reads and locally extracts the files but does not create a database,
write a manifest, or persist records. If `manifest.csv` is absent, a normal run
creates `manifest.draft.csv` with blank permissions and imports nothing; review
it, fill in the metadata and permissions, then save it as `manifest.csv`.
Permissions are never inferred. A row with both permission columns blank is
imported with no read ACL. The report includes counts for imported, skipped,
failed, low-confidence OCR pages, and rows without permissions.

`manifest.csv` must contain these columns:

```text
id,source,path,title,kind,department,status,version,supersedes,date,due_date,reply_id,reply_required,allowed_users,allowed_roles
```

`source` is `diwan` or `shared`; `path` is relative to the input directory and
must stay inside it. Supported files are PDF, DOCX, and UTF-8 TXT. IDs must be
unique within a source; use a distinct ID for each version and set
`supersedes` to the prior ID. `reply_id`, when present, must identify a record
in the same source. `kind` is the business document kind (for example,
`correspondence`); when blank, the file extension is used. Set
`reply_required=true` for correspondence that needs a response and has no
`reply_id`. Dates use `YYYY-MM-DD`. Separate multiple usernames or role names
in the ACL fields with semicolons. The names must already exist in the base
database. Scanned PDFs use local Poppler and Tesseract with Arabic and English
language data. Set up those local tools before importing scanned files.
Imported file content is not sent to Gemini, Azure, or another external
service; query text is sent to Gemini only when cross-language search is
enabled and imported-data external processing has been explicitly approved.
E5 embeddings also run locally in offline mode.

To serve the imported database, set `CAVT_DATASET=imported` in the root `.env`
and restart Compose. Imported data uses extractive answers and local Tesseract
unless `IMPORTED_DATA_EXTERNAL_PROCESSING_APPROVED=true` is deliberately set.
Remove imported records without affecting the synthetic database with:

```bash
make import-remove
```

The removal command deletes documents and their dependent records from the
separate imported database, while retaining the copied login accounts and
roles. The root `incoming/` directory is Git-ignored and is outside the
`backend/` Docker build context.

## Password hashing

`app/security.py` provides `hash_password` and `verify_password` using Argon2id
through `pwdlib`. Store only the hash returned by `hash_password` in
`users.password_hash`; never store plaintext passwords. Verification returns
`False` for incorrect passwords and malformed or unrecognized hashes.

The login endpoint is `POST /api/auth/login` and accepts a JSON `username` and
`password`. Configure `JWT_SECRET_KEY` in the private `.env` file with a unique,
random secret before using authentication. `ACCESS_TOKEN_EXPIRE_MINUTES`
controls token lifetime and defaults to 30 minutes. Successful login returns a
bearer access token; send it in the `Authorization: Bearer <token>` header to
routes that use the `get_current_user` dependency. That dependency is available
for protected routes. Use `Depends(require_roles("staff"))` or
`Depends(require_roles("reviewer"))` to enforce a documented role; passing
multiple roles allows a user with any one of them. Role checks use the user's
database relationship, not token claims. Document read routes use user- or
role-based ACL checks.
`require_document_access("read")` and `require_document_access("write")` check a
matching document ACL and return the same 404 for missing grants and missing
documents. A document
endpoint should name its path parameter `document_id` and depend on the
appropriate ACL check before reading or modifying the document. No write
endpoint is implemented yet.

## Document API

The read-only document endpoints require `Authorization: Bearer <token>`:

- `GET /api/documents` lists documents with an explicit `read` ACL for the
  authenticated user.
- `GET /api/documents/{document_id}` returns a document only when that user has
  a user- or role-based `read` ACL. Missing and inaccessible documents return
  the same `404 Not Found` response.
- `GET /api/chunks/{chunk_id}` returns a chunk only when its document is
  readable by the authenticated user; missing and inaccessible chunks share
  the same `404 Not Found` response.
- `GET /api/documents/{document_id}/versions` lists only readable versions
  from the document's logical family. An inaccessible requested document
  returns the same `404 Not Found` response as a missing one.
- `GET /api/followups` lists follow-up items only from readable documents.

The document detail response exposes only `id` and `title`. The versions and
follow-up responses include their explicit schema fields; none expose source
filenames.

## Document search foundation

The route-independent `app/services/document_search.py` service combines
384-dimensional vector candidates with PostgreSQL full-text candidates using
Reciprocal Rank Fusion (`k=60`). Both retrieval queries apply the existing
document `read` ACL and exclude failed and partial ingestion records before
ranking. Successful records and legacy records with a null ingestion status are
eligible; vector retrieval still requires a 384-dimensional embedding.

Keyword matching uses PostgreSQL's built-in `simple` text-search configuration
over `chunks.normalized_text`. It does not provide English or Arabic stemming;
token recognition depends on the database's text-search parser.
`POST /api/search` returns authorized ranked results to authenticated callers.
Set `CROSS_LANGUAGE_SEARCH_ENABLED=true` to optionally translate each query to
the other language with Gemini, search both versions using the same ACL-filtered
retrieval queries, and merge the rankings before answer reranking. Translation
does not generate answers; it preserves IDs, names, dates, and numbers, is
cached per question, and falls back to the original query on timeout or an
unavailable request slot. It requires `GEMINI_ENABLED=true` and a configured
key. For imported data it is disabled unless
`IMPORTED_DATA_EXTERNAL_PROCESSING_APPROVED=true`; imported files are never
included in translation requests. Keep the flag false to use one-language
retrieval.
When `DEMO_MODE=true`, this route uses the local Unicode lexical matcher instead
of the production embedding adapter. The local matcher is for synthetic demo
data only and is not a semantic search substitute.

## AI answer adapter

`app/ai/answer.py` defines the `compose(task, question, locale, evidence)`
contract, validated answer result, and handoff evidence structure. The
deterministic `MockAnswerGenerationAdapter` in `app/ai/answer_mock.py` returns
the first supplied quotation as an extractive answer, reports `insufficient`
for empty evidence, and never calls an AI model. Evidence metadata is limited
to known handoff record fields; callers remain responsible for supplying only
permitted metadata and authorized evidence.

`POST /api/ask` authenticates the caller, uses the configured search service, then
rechecks read access while hydrating evidence for the answer adapter. Citations
are assembled from backend records and claim references are mapped to response
IDs such as `c1`. Filing requests use the filing-preview workflow described below. Outside demo
mode, the query-embedding adapter remains an explicit dependency and is
unavailable until configured.

## Model/provider recommendation

The current MVP architecture is best kept local until an institutional
authorization and privacy review is complete. `intfloat/multilingual-e5-small`
has 384-dimensional embeddings and documents 100 supported languages; its model
card requires `query:`/`passage:` prefixes for retrieval. The current backend
already expects 384-dimensional vectors. The PostgreSQL evaluation path uses
the locally cached ONNX model with query/passage prefixes and offline mode;
the browser demo remains a separate lexical-only path.

Gemini's current terms distinguish unpaid and paid services: unpaid prompts may
be used to improve Google's products and reviewed by humans, while the paid
service states submitted content is not used for product improvement. Do not
send confidential, personal, or institutional records to an unpaid service.
Never put an API key in browser code or source control. The Gemini key pasted
into the project conversation should be revoked and replaced. Official sources:

- [Multilingual E5 small model card](https://huggingface.co/intfloat/multilingual-e5-small)
- [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms)
- [Gemini API key guidance](https://ai.google.dev/gemini-api/docs/api-key)
- [Gemini API pricing and service tiers](https://ai.google.dev/gemini-api/docs/pricing)

## Gemini answer provider

The backend can use Gemini as an optional answer/suggestion provider. Set
`ANSWER_MODE=gemini`, provide `GEMINI_API_KEY` in the private `backend/.env`,
and optionally set `GEMINI_MODEL` (default `gemini-2.5-flash`). The key is
never read by the frontend and is sent only to the Gemini API by the backend.

When Gemini is unavailable or malformed, the backend raises a sanitized
service error rather than accepting unsupported citations or AI-generated
metadata. The existing backend citation hydration still validates every claim
ID against authorized evidence before building the public response.

## Filing previews and human review

`POST /api/ask` with `task="filing"` accepts an existing report's
`document_id`. The backend checks the proposer's read access, selects an
approved accessible guide, and passes only authorized report and guide evidence
to the suggestion adapter. The reviewer is selected by backend policy: the
lowest-ID active user with the reviewer role (excluding the proposer) who can
read both documents. If no guide rule or eligible reviewer is available, no
preview is created.

Created previews start as `pending`, revision 1, and expire after 24 hours.
Reviewers can list their assigned pending previews with
`GET /api/previews?state=pending`; the proposer and assigned reviewer can read
an individual preview with `GET /api/previews/{id}`. The assigned reviewer can
edit destination fields with `PATCH /api/previews/{id}`, then confirm or reject
with `POST /api/previews/{id}/confirm` or `/reject`. Each edit increments the
revision; edits and decisions require the current revision. Proposers can
withdraw pending previews with `DELETE /api/previews/{id}` and the current
revision in `If-Match`. Stale revisions and repeated transitions return 409.
Confirmation is simulated and does not change the source report or file it
externally.

These endpoints use the application's HTTP bearer-token authentication; the
application does not use cookie authentication for API writes. Preview reads
recheck access to both the report and guide, and transitions are audited.

## Models and migrations

SQLAlchemy models are defined in `app/models.py`. Each document version has its
own row ID and ACL, while `logical_document_id` groups versions and the database
requires each version value to be unique within its group. Add a new document
row for each version rather than overwriting an existing one. PostgreSQL triggers
maintain `updated_at` on documents and filing previews. The initial Alembic
revision creates the pgvector extension if needed and defines the schema.

From `backend/`, review migrations and apply them to the configured database with:

```bash
.venv/bin/python -m alembic upgrade head
```

Create future revisions with:

```bash
.venv/bin/python -m alembic revision --autogenerate -m "describe schema change"
```

## Run

From the repository root:

```bash
backend/.venv/bin/python -m uvicorn app.main:app --reload
```

The demo frontend is available at <http://127.0.0.1:8000/>.
`/api/health` reports API process liveness. `/api/ready` separately reports
database, embedding, retrieval, and answer-provider readiness.

## Synthetic corpus and evaluation

Generate the 120-record synthetic corpus:

```bash
make synthetic
```

The legacy checked-in evaluation file contains 45 tuning questions and 15
held-out questions. `make eval-audit` audits that file and returns nonzero when
it finds incorrect expected records, ACL mismatches, or invalid language tags.
The current audit reports known problems; the file is left unchanged pending
review of its expected answers.

`make eval` runs the separate programmatically built 60-question legacy set.
`make eval-phase3` runs the curated 30-question paraphrase baseline once, with
no tuning or held-out questions. Both commands create an isolated PostgreSQL
database from the loopback `*_test` connection, migrate and seed it, start the
API on loopback, then drop only that generated database. Gemini remains
disabled and model loading is offline. `make load-test` exercises three
permission-distinct users over 100 requests; `make bootstrap-test` verifies
opt-in startup seeding and restart idempotency.

## Docker and PostgreSQL

```bash
make docker-up
```

This starts loopback-only PostgreSQL/pgvector and the FastAPI app. On first
start, the app migrates the schema and seeds the synthetic corpus into the
`*_test` database; restarts preserve existing records and previews. The app
uses the cached host model under `~/.cache/huggingface` in offline mode and
keeps Gemini disabled. Set `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` in the
ignored root `.env` file; for an existing database volume, the database
password must match that volume. Never commit credentials. Docker is for
isolated local/test use, not production deployment.

## Test

From the repository root:

```bash
make test
```
