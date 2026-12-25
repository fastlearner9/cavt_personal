# Capacity and cost

## Measured load

Command: `make load-test` (fresh isolated PostgreSQL database; 125 synthetic
records; 3 workers; 100 requests; Gemini disabled; local E5).

```json
{
  "requests": 100,
  "http_200_count": 100,
  "errors": 0,
  "document_results_checked": 1373,
  "permission_violations": [],
  "p50_seconds": 0.0759,
  "p95_seconds": 0.094,
  "target_p95_seconds": 3.0
}
```

The runner overlaps three users but does not perform a separate warm-up phase;
cold-start latency and peak process RAM were not measured. This small,
single-machine synthetic workload is not a capacity guarantee.

## Measured host and data footprint

| Item | Observed |
|---|---|
| OS | Linux x86_64 |
| CPU | AMD Ryzen 7 7435HS, 16 logical CPUs |
| RAM | 7,412,428 kB total; 2,913,200 kB available at the probe |
| GPU | NVIDIA GeForce RTX 2050, 4,096 MiB; E5 and reranker use CPU |
| Python | 3.14.4 in `backend/.venv` |
| PostgreSQL | 18; pgvector extension 1.0.0 |
| OCR | Tesseract 5.5.0; `ara`, `eng`, and `osd` installed |
| Seeded corpus | 125 documents, 125 chunks, 125 pages, 15 restricted |
| `cavt_test` database | 10,163,903 bytes (earlier 120-document seeded database) |
| Documents table + indexes | 204,800 bytes |
| Chunks table + indexes | 671,744 bytes |
| Pages table + indexes | 114,688 bytes |

These are measurements of the current local test database, not growth
projections. No approximate vector index was present in the inspected chunk
indexes; search uses exact vector ordering at this corpus size.

## Cost and operating estimates

- **Measured hosted-model/API spend:** $0 for the reported runs; Gemini and
  other hosted providers were disabled.
- **Not measured:** electricity, disk growth, backups, maintenance, network
  operations, or Docker host charges.
- **Estimate:** none. A monthly estimate needs an approved deployment host,
  retention policy, request volume, backup target, and support model. Do not
  interpret the $0 hosted spend as total operating cost.

## Backup and scale limits

Backup/restore has not been demonstrated. For an authorized test deployment,
the operator can create a PostgreSQL dump with:

```bash
docker compose exec -T postgres pg_dump -U cavt -d cavt_test -Fc > cavt_test.dump
```

Restore into a separately created test database and validate migrations,
document counts, ACL checks, and source hashes before treating a backup as
usable. This command is a procedure, not evidence that restore was tested.
Measure growth and re-evaluate indexing before increasing corpus size or
concurrency.
