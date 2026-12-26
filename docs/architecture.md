# CAVT architecture and data flow

```text
DIWAN exports / shared-folder sample (read only; synthetic MVP corpus)
                             |
                             v
          parser -> optional OCR at ingestion -> Arabic normalization
                             |
                             v
              chunks + multilingual-e5-small embeddings
                             |
                             v
            PostgreSQL + pgvector + full-text index
                             |
          user JWT -> ACL predicate in retrieval query
                             |
                             v
       fusion/rerank -> ACL recheck -> evidence hydration
                             |
               +-------------+-------------+
               |                           |
         extractive (offline)    Gemini (optional, synthetic only)
               +-------------+-------------+
                             |
       claim verification -> server-built citations and metadata
                             |
                             v
       answer UI / source panel / reviewer-approved filing preview
```

The backend owns authentication, ACL, retrieval, evidence hydration, citation
validation, preview state, and audit. Models only receive authorized evidence
and return claim evidence IDs. The backend creates citation IDs and rechecks
access when a citation is hydrated. The frontend never receives ACL rules or
provider secrets. Gemini is disabled by default; extractive mode works offline.

The sample data includes records assigned to DIWAN and shared-folder sources;
connectors to a real DIWAN or institutional folder are not implemented. Azure
Document Intelligence is an optional ingestion-time OCR provider. Tesseract is
the local OCR path. Neither OCR provider runs during a question.
