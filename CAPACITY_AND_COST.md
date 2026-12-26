# Capacity, cost, and recovery

**Snapshot:** 2026-12-26 · measured application commit `4b131bd` · synthetic data · extractive mode

## Three-user measurement

Thirty requests per route were issued with three simultaneous authenticated
users (`cavt-staff`, `cavt-reviewer`, `cavt-staff-two`). There were 30/30 HTTP
200 responses for each route and no errors. This is a local synthetic run, not
a production capacity guarantee.

| Route | Requests | p50 | p95 | Maximum |
|---|---:|---:|---:|---:|
| `/api/search` | 30 | 53.7 ms | 216.2 ms | 219.6 ms |
| `/api/ask` | 30 | 3,225.3 ms | 3,684.1 ms | 3,714.9 ms |

The separate 70-question extractive tune-split baseline measured search p50/p95
at 27.1/41.6 ms and answer p50/p95 at 952.9/1,759 ms. Its full metrics and
failures are recorded in [`TEST_REPORT.md`](TEST_REPORT.md). The workloads and
statistics differ; do not combine them into a single latency claim.

## Monthly cost

No monthly operating estimate is supported by this run. Gemini and Azure were
disabled, so provider spend during these measurements was $0. This is not a
zero-cost hosting estimate. Compute, storage, power, backups, maintenance, and
support costs were not measured; a Gemini monthly estimate also needs approved
request volume and current provider pricing.

## Backup and restore

Backup and restore have not been demonstrated. A proposed PostgreSQL dump
command for an authorized deployment is:

```bash
docker compose exec -T postgres pg_dump -U cavt -d cavt_test -Fc > cavt_test.dump
```

Treat this only as an operator procedure. Before relying on it, test an
encrypted off-host backup and a restore into a separate database, then verify
migrations, document counts, ACL behavior, and source hashes. No backup
retention or recovery-time target has been approved or measured.

## Capacity limits

The run used three local users and a synthetic 125-document corpus. It did not
measure larger corpora, sustained load, cold starts, memory peaks, hosted
Gemini latency, or a production network. The 10-RPM Gemini pacing is a provider
request limit, not a throughput target. No production capacity commitment is
made.
