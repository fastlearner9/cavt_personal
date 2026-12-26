# CAVT MVP capacity sheet

Hardware was recorded on 2026-12-26. The three-user service measurement is
blocked because PostgreSQL is not listening on the configured port 5433.

| Item | Observed |
|---|---|
| OS | Linux 7.0.0, x86_64 |
| CPU | AMD Ryzen 7 7435HS, 16 logical CPUs, 8 cores |
| RAM | 7.1 GiB total; 2.8 GiB available at capture |
| GPU | NVIDIA GeForce RTX 2050, 4 GiB |
| Disk | 468 GB NVMe-class volume, 338 GB available |

## Current dataset and load result

| Item | Result |
|---|---|
| Synthetic record generator | 125 records |
| API load requests | Not run; `make load-test` exited before serving because `127.0.0.1:5433` refused the connection |
| Three-user p50 / p95 | Not measured |
| HTTP errors / CPU / peak RAM during load | Not measured |

The repo's existing capacity runner is `backend/app/live_load_test.py`. Run it
only after the test PostgreSQL database and app are ready; do not treat this
sheet's hardware snapshot as a capacity result.

## MVP assumptions

- Extractive answer mode.
- PostgreSQL with exact pgvector search at hackathon scale.
- 384-dimensional multilingual-e5-small embeddings.
- Three concurrent users.
- 100+ synthetic records; 120-record generator is implemented.
- Gemini is optional and external; it is not used for the offline default.

## Run load measurement

```bash
cd backend
python -m app.load_test \
  --username demo-staff \
  --password <generated-demo-password> \
  --users 3 \
  --requests 30
```

Do not report a result unless the command ran and output was captured.
