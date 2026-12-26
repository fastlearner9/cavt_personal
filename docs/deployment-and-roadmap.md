# Sizing, operating cost, and roadmap

## MVP sizing

The measured development host has an AMD Ryzen 7 7435HS (8 cores / 16 logical
CPUs), 7.1 GiB RAM (2.8 GiB available at capture), and an NVIDIA RTX 2050 with
4 GiB VRAM. The synthetic corpus generator creates 125 records. A 3-user load
measurement is still blocked by the unavailable PostgreSQL test service, so
these figures do not establish production capacity.

For a demo, run FastAPI and PostgreSQL on one host and keep Gemini disabled.
For institutional deployment, choose the VM and database region, availability,
retention, and network boundary before sizing. The current app container uses
local e5 embeddings and a local reranker; their memory and CPU must be measured
on the target host.

## Monthly cost model

Prices below are USD references captured 2026-12-26. Actual quotes depend on
region, subscription, currency, and usage.

| Component | Planning estimate |
|---|---|
| Existing on-prem demo host | $0 new infrastructure spend if already provisioned; electricity and support excluded |
| Azure Database for PostgreSQL | Example listed B1ms compute: $12.41/month, plus provisioned storage, backup beyond included allowance, and networking; select region in the calculator |
| App hosting | Not priced: target cloud, region, VM/container shape, and availability are undecided |
| Gemini 4 Hydrogen | Paid standard reference: $1.50 per 1M input tokens and $7.50 per 1M output tokens. At an illustrative 10,000 requests/month with 2,000 input and 500 output tokens each, about $67.50/month before caching/rounding. Actual use is unmeasured. |
| Azure Document Intelligence OCR | Synthetic benchmark used 10 pages. F0 has a 1 request/second analyze limit, 4 MB max request, and at most 2 pages per request. The project specification states a 500-page monthly allowance; verify the resource's current allowance before budgeting. Higher usage requires a regional quote. |
| Software licenses | No separate paid licenses are configured. Complete a dependency and institutional license review before deployment. |

Gemini remains disabled by default. Free Gemini API use can allow Google to use
content to improve products; CAVT must send only synthetic/anonymized records
unless the user explicitly authorizes another dataset. The pricing page says
paid-tier content is not used to improve products.

## Backup and recovery

- The current local Docker volume has no automated backup job configured.
- Before a pilot, schedule encrypted daily PostgreSQL logical backups, keep 30
  daily copies plus monthly copies for the approved retention period, and store
  copies outside the database host.
- Keep secrets in the deployment secret store; exclude `.env`, access tokens,
  and document text from logs and backups not covered by the data policy.
- Run and record a restore drill at least quarterly. Confirm PostgreSQL,
  pgvector, migrations, document pages, chunks, ACL rows, and filing audit state
  after restore.

## Limitations

- DIWAN and shared-folder production connectors are not implemented; all current
  indexed records and benchmark pages are synthetic.
- Tuning and blind-set answer-quality results have not been rerun after P1.
- The 3-user capacity result and the PostgreSQL revocation test are blocked by
  the local database service.
- Surya is absent. Azure and Tesseract were compared on synthetic scans only;
  real-document accuracy has not been evaluated.
- No write to an official repository is implemented. Filing remains a preview
  with a human review step.

## Six-month roadmap

| Month | Work | Exit check |
|---|---|---|
| 1 | Restore local PostgreSQL workflow; run full tests, tune split, and 3-user capacity test | Reproducible results with zero ACL leakage |
| 2 | Collect an approved, access-controlled sample and map source metadata | Written data-owner approval and ACL mapping |
| 3 | Build read-only DIWAN and shared-folder connectors | Source IDs, ACLs, and change tracking verified end to end |
| 4 | Improve Arabic OCR and query evaluation with approved samples | CER/WER and retrieval results reviewed by Arabic-speaking staff |
| 5 | Run blind evaluation and security review; price production hosting | No rise in false answers; leakage zero; cost and restore plan accepted |
| 6 | Pilot with a small staff group and reviewer workflow | Monitoring, incident handling, backup restore, and human approval signed off |

## Pricing references

- [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Azure Document Intelligence limits](https://learn.microsoft.com/azure/ai-services/document-intelligence/service-limits)
- [Azure Document Intelligence pricing](https://azure.microsoft.com/en-us/pricing/details/document-intelligence/)
- [Azure Database for PostgreSQL pricing](https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/)
