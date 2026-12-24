# CAVT AI Documentation Officer backend

Minimal FastAPI foundation for local development. Requires Python 3.12 or newer.

## Setup

Run these commands from the repository root:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

If your configured package index is missing dependencies, install from PyPI instead:

```bash
python -m pip install --index-url https://pypi.org/simple -r requirements.txt
```

## Database configuration

Copy `.env.example` to `.env` if you have not already, then replace the
`DATABASE_URL` placeholder with the Neon connection string from the Neon Console.
Keep `backend/.env` private and do not commit or share its contents. Pydantic
Settings reads the URL as a secret value, and the SQLAlchemy engine requires
`sslmode=require` and uses the `psycopg` driver.

Set `CORS_ALLOWED_ORIGINS` in `.env` to a JSON array containing the exact frontend
origins that should be allowed, for example:

```dotenv
CORS_ALLOWED_ORIGINS=["http://localhost:3000"]
```

The default empty list allows no cross-origin browser origins.

To verify connectivity from `backend/` without displaying connection details:

```bash
python - <<'PY'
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

## Local document fixtures

The local fixture resolver supports the logical sources `diwan` and `shared`;
these labels do not connect to either external system. Set
`DOCUMENT_FIXTURE_ROOT` to the configured fixture directory. Its default is
`backend/fixtures`, and relative values are resolved from `backend/`.

Place PDF fixtures under `<fixture root>/<source>/<file_ref>.pdf`. `file_ref` is
an opaque backend-issued token, not a path. The resolver accepts PDF files only
and does not create or populate fixture files.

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
database relationship, not token claims. The document read routes use explicit
ACL checks; no current route uses role checks.
`require_document_access("read")` and `require_document_access("write")` check a
matching user-specific document ACL and return the same 404 for missing grants
and missing documents. A document
endpoint should name its path parameter `document_id` and depend on the
appropriate ACL check before reading or modifying the document. No write
endpoint is implemented yet.

## Document API

The read-only document endpoints require `Authorization: Bearer <token>`:

- `GET /api/documents` lists documents with an explicit `read` ACL for the
  authenticated user.
- `GET /api/documents/{document_id}` returns a document only when that user has
  an explicit `read` ACL. Missing and inaccessible documents return the same
  `404 Not Found` response.

Responses currently expose only `id` and `title`. The shared project contract
also names a `reference` field, but the current `Document` model has no such
column; it is omitted rather than inferred from another field.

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

## AI answer adapter

`app/ai/answer.py` defines the `compose(task, question, locale, evidence)`
contract, validated answer result, and handoff evidence structure. The
deterministic `MockAnswerGenerationAdapter` in `app/ai/answer_mock.py` returns
the first supplied quotation as an extractive answer, reports `insufficient`
for empty evidence, and never calls an AI model. Evidence metadata is limited
to known handoff record fields; callers remain responsible for supplying only
permitted metadata and authorized evidence.

`POST /api/ask` authenticates the caller, uses the hybrid search service, then
rechecks read access while hydrating evidence for the answer adapter. Citations
are assembled from backend records and claim references are mapped to response
IDs such as `c1`. Filing requests use the filing-preview workflow described
below. The query-embedding adapter remains an explicit dependency and is
unavailable until configured.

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
python -m alembic upgrade head
```

Create future revisions with:

```bash
python -m alembic revision --autogenerate -m "describe schema change"
```

## Run

From `backend/`, with the virtual environment activated:

```bash
python -m uvicorn app.main:app --reload
```

The health endpoint is available at <http://127.0.0.1:8000/api/health>.

## Test

From `backend/`, with the virtual environment activated:

```bash
python -m pytest
```
