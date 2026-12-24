# CAVT architecture

```text
DIWAN export / shared folder
            |
            v
Read-only connector -> parser/OCR -> normalize -> 300-400 token chunks
            |
            v
PostgreSQL + pgvector(384) + normalized PostgreSQL full text
            |
User + JWT -> SQL ACL predicate -> vector + keyword retrieval -> RRF
            |
            v
ACL recheck -> evidence hydration -> extractive/Gemini answer
            |
            v
Backend citation validation -> public citations
            |
            v
Filing preview -> reviewer edit/approve/reject -> audit
```

The backend owns authentication, ACL, retrieval, evidence hydration, citation
validation, preview state, and audit. Models only receive authorized evidence
and must return evidence IDs. The frontend never receives or stores document
ACL rules or API secrets.
