# CAVT AI Documentation Officer

Offline-first, bilingual prototype for searching synthetic records, returning
extractive answers with citations, and routing filing suggestions through a
reviewer. It is a hackathon demo, not a production document-management system.

## Run with Docker

Requires Docker Compose and a cached `intfloat/multilingual-e5-small` model in
`~/.cache/huggingface`. For a **new local database**, create an ignored root
`.env` with random credentials:

```bash
printf 'POSTGRES_PASSWORD=%s\nJWT_SECRET_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env
make docker-up
```

If reusing an existing PostgreSQL volume, `POSTGRES_PASSWORD` must match that
volume's actual password. The app migrates the schema and seeds 120 synthetic
records on first startup; repeated starts preserve existing data. It binds the
API and database to loopback, uses the cached model offline, and keeps Gemini
disabled. After initial setup, start both services with `make docker-up`.

## Run tests and measurements

Create the pinned virtualenv and configure `backend/.env` with a loopback
PostgreSQL `*_test` database and a private JWT key. Then:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.lock.txt
make test
make eval
make load-test
make browser-test
```

See [TEST_REPORT.md](./TEST_REPORT.md) for measured results and open issues,
[DEMO_SCRIPT.md](./DEMO_SCRIPT.md) for T1–T6 scenarios, and
[LIMITATIONS.md](./LIMITATIONS.md) before presenting the demo.
