# CAVT AI Documentation Officer

Offline-first bilingual demo for searching synthetic records, returning
extractive answers with source citations, and routing filing suggestions
through human review. This is not a production document-management system.

## Run the demo

Requirements: Docker Compose, a local Hugging Face cache containing
`intfloat/multilingual-e5-small` and the pinned reranker model, and enough disk
for the model files and PostgreSQL volume.

Create the ignored root `.env` once, then start both services. For an existing
PostgreSQL volume, preserve its current `POSTGRES_PASSWORD`:

```bash
umask 077
printf 'POSTGRES_PASSWORD=%s\nJWT_SECRET_KEY=%s\nDEMO_PASSWORD=%s\n' \
  "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" \
  "$(openssl rand -hex 18)" > .env
chmod 600 .env
make demo
```

`make demo` waits for `/api/ready` and prints the URL and demo usernames. The
app and database bind to loopback (`127.0.0.1:8000` and `127.0.0.1:5433`).
First startup migrates the database and seeds 125 synthetic records; later
starts reuse the data. Gemini stays disabled and model loading is offline.
For any existing database volume, `POSTGRES_PASSWORD` must match that volume.
Stop with `make docker-down`.

Demo login uses `DEMO_PASSWORD` from the ignored root `.env`. `make demo`
prints the seeded usernames but not the password. The accounts are
`cavt-staff`, `cavt-reviewer`, `cavt-staff-two`, and `cavt-load-observer`.
These credentials must never be reused elsewhere. Do not put real documents
or real credentials in the demo.
Answer language defaults to Auto (question language). A manually selected
answer language changes fixed labels only; evidence remains quoted as stored,
with a note instead of machine translation when source language differs.

The root page remains the compact sign-in and workspace view. After sign-in,
the multi-page workspace is available at `/dashboard.html`; it includes the
assistant, authorized document search and upload, document viewer, agreement
timeline, follow-ups, filing previews, reviewer inbox, audit log, and account
language preference. These pages use the existing authenticated FastAPI API;
the teammate prototype's localStorage mock data and simulated actions are not
part of the served app. The UI uses local HTML, CSS, JavaScript modules, and
HTMX with system-font fallbacks. There is no frontend build step or external
runtime asset request.

## Development and verification

Install the pinned environment and run the test/demo checks:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.lock.txt
make test
make eval
make load-test
make browser-test
```

`make eval` runs the 70-question tuning split from
`backend/eval/questions_judging_v1.jsonl`; `make eval-check` runs its separate
30-question check split. Do not tune on the check split. `make eval-legacy`
and its `make eval-phase3` alias run the retired 60-question manifest for
diagnostics only. `make eval-audit` audits that legacy manifest. The immutable
one-time holdout is `backend/eval/holdout_v2.jsonl`; do not rerun or tune on it.

## Startup and offline verification

The one-command service start is `make demo`. When Docker requires
administrator access, run from the repository root:

```bash
sudo systemctl enable --now docker
sudo --preserve-env=HOME make demo
sudo docker compose ps
curl --fail http://127.0.0.1:8000/api/health
curl --fail http://127.0.0.1:8000/api/ready
```

After a reboot, check Docker and start the same services with:

```bash
sudo systemctl status docker --no-pager
sudo docker compose up -d
sudo docker compose ps
curl --fail http://127.0.0.1:8000/api/ready
```

For an offline check, first build and cache the app image and both model
snapshots while connected. Then, from a local console, disconnect the host
network (`sudo nmcli networking off`, or disable the network in the desktop),
run `sudo docker compose up -d`, and check the health/readiness URLs above.
Run `make browser-test` for a local search workflow. Restore networking with
`sudo nmcli networking on`. Do not disable networking through a remote shell;
the test host must retain access to loopback and Docker's local bridge.

These are verification instructions, not proof of Docker reboot recovery or
physically disconnected-network startup; those checks remain unverified in
this environment.

## Project documents

- [Final judge report](./FINAL_REPORT.md)
- [Architecture and data flow](./ARCHITECTURE.md)
- [Demo script T1–T6](./DEMO_SCRIPT.md)
- [Submission checklist](./SUBMISSION_CHECKLIST.md)
- [Capacity and cost](./CAPACITY_AND_COST.md)
- [Test report](./TEST_REPORT.md)
- [Holdout results](./HOLDOUT_RESULTS.md)
- [Limitations](./LIMITATIONS.md)
- [Six-month roadmap proposal](./ROADMAP.md)
