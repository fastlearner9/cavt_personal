# Capacity and cost

## Measured local capacity

Command: `make load-test` (isolated PostgreSQL database, local API, offline
E5, three workers; 100 requests).

| Measure | Observed |
|---|---:|
| HTTP 200 responses | 100 / 100 |
| Errors | 0 |
| Permission violations | 0 |
| Result rows checked against each user's ACL | 1,373 |
| p50 latency | 69.6 ms |
| p95 latency | 80.5 ms |
| Configured p95 target | 3 s |

This is a single-machine synthetic test, not a production capacity guarantee.
Hardware during measurement: AMD Ryzen 7 7435HS, 16 logical CPUs, 7.4 GB RAM
(2,264,820 kB available at the probe), NVIDIA GeForce RTX 2050 with 4 GB VRAM.
E5 inference uses CPU.

## Cost

- **Measured hosted-model/API spend:** $0 for these tests; Gemini and other
  hosted providers were disabled and no hosted calls were made.
- **Unmeasured:** electricity, storage, maintenance, Docker hosting, and any
  institutional infrastructure costs.
- **Estimate:** none supplied. A cost estimate requires an agreed deployment
  size, workload, and infrastructure pricing.
