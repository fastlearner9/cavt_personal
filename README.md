# CAVT AI Documentation Officer

Offline-first bilingual demo for searching synthetic records, returning
extractive answers with source citations, and routing filing suggestions
through human review. This is not a production document-management system.

## Run the demo

Requirements: Docker Compose, a local Hugging Face cache containing
`intfloat/multilingual-e5-small` and the pinned reranker model, and enough disk
for the model files and PostgreSQL volume.

For a new local database, create an ignored root `.env` with random credentials
and start both services:

```bash
printf 'POSTGRES_PASSWORD=%s\nJWT_SECRET_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env
make docker-up
```

The app and database bind to loopback (`127.0.0.1:8000` and `127.0.0.1:5433`).
First startup migrates the database and seeds 120 synthetic records; later
starts reuse the data. Gemini stays disabled and model loading is offline.
For an existing database volume, the `POSTGRES_PASSWORD` value must match that
volume. Stop with `make docker-down`.

For local-only demo login, use `cavt-staff` and the synthetic test password
`1234`. The other seeded accounts are `cavt-reviewer`,
`cavt-staff-two`, and `cavt-load-observer`. These credentials must never be
reused elsewhere. Do not put real documents or real credentials in the demo.

## Development and verification

Install the pinned environment and run the test/demo checks:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.lock.txt
make test
make eval-phase3
make load-test
make browser-test
```

The current evaluation datasets are deliberately separate: the 30-question
frozen tuning set is `backend/eval/questions_phase3.jsonl`; the immutable
one-time holdout is `backend/eval/holdout_v2.jsonl`. Do not rerun or tune on the
holdout. The legacy 60-question manifest is retained for audit/provenance and
is not the active evaluation dataset.

## Project documents

- [Architecture and data flow](./ARCHITECTURE.md)
- [Demo script T1–T6](./DEMO_SCRIPT.md)
- [Submission checklist](./SUBMISSION_CHECKLIST.md)
- [Capacity and cost](./CAPACITY_AND_COST.md)
- [Test report](./TEST_REPORT.md)
- [Holdout results](./HOLDOUT_RESULTS.md)
- [Limitations](./LIMITATIONS.md)
- [Six-month roadmap proposal](./ROADMAP.md)
