# CAVT MVP capacity sheet

Measured on 2026-12-26 with the extractive answer mode, the synthetic PostgreSQL
corpus, and the repository's `make load-test` runner.

## Host snapshot

| Item | Observed |
|---|---|
| OS / architecture | Linux, x86_64 |
| CPU | AMD Ryzen 7 7435HS, 8 cores / 16 logical CPUs |
| RAM | 7.1 GiB total; 2.2 GiB available at the time of inspection |
| CPU and RAM under load | Not sampled by the runner |

## Dataset and three-user run

| Item | Result |
|---|---|
| Synthetic documents / chunks | 125 / 125 |
| Restricted documents | 15 |
| Concurrent users | 3 (`cavt-staff`, `cavt-reviewer`, `cavt-load-observer`) |
| Requests | 100 |
| HTTP 200 / errors | 100 / 0 |
| Search results checked | 1,373 |
| Permission violations | 0 |
| API latency p50 / p95 | 0.0682 s / 0.0717 s |
| p95 target | 3.0 s |

## Reproduce

Start the PostgreSQL service and make sure the configured `DATABASE_URL` points
to the local `*_test` database. Then run:

```bash
make load-test
```

This target creates and drops an isolated test database, seeds synthetic
records, starts the local API, and calls the existing three-worker load runner.
It does not measure CPU or peak memory during the request run. It does not
establish capacity beyond this host, this 125-record corpus, or this request
mix.

## MVP assumptions

- Extractive answer mode; Gemini is disabled.
- PostgreSQL with pgvector and 384-dimensional multilingual-e5-small embeddings.
- Synthetic data only.
