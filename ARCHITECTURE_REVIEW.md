# CAVT Architecture Review

Review basis: repository code at commit `a5b1d3fc6587ccf7e6db0326498cfa20aef87eb4`
and the frozen tuning set `backend/eval/questions_phase3.jsonl`. No code was
changed for this review. Phase D and the external holdout were not run.

All tuning records and questions discussed below are synthetic. Gemini is
disabled by default and the evaluation runtime refuses to run with Gemini
enabled. The application contains an optional Gemini adapter, but it was not
used by the reviewed path.

## 1. Pipeline

```mermaid
flowchart LR
    A[PDF or DOCX fixture] --> B[Extract page text]
    B --> C[Split per page into chunks]
    C --> D[Embed passages: query/passage prefixes]
    D --> E[(PostgreSQL documents, pages, chunks, ACL, 384-d vectors)]
    Q[Authenticated user query] --> V[Vector retrieval: ACL + ingestion-status filter]
    Q --> F[Arabic normalization and cross-language aliases]
    F --> FT[PostgreSQL full-text retrieval: ACL + status filter]
    E --> V
    E --> FT
    V --> R[RRF fusion]
    FT --> R
    R --> T[Top 20 candidates]
    T --> H[Hydrate passages; recheck ACL]
    H --> G[Restricted/overlap abstention guards]
    G --> S[Title match or E5 sentence ranking]
    S --> A2[Extractive answer and selected chunk IDs]
    A2 --> C2[Validate IDs against hydrated evidence]
    C2 --> CI[Build citations from original chunk and metadata]
    CI --> OUT[Answer, state, citations]
```

### Function-level trace

1. **Ingestion and extraction** — `api.routes.documents.get_document_ingestion_service`
   chooses `LocalFixtureIngestionAdapter` when `INGESTION_MODE=local`.
   `LocalFixtureIngestionAdapter._extract_pages` uses `pypdf.PdfReader` for
   PDF text layers and `python-docx.Document` for DOCX. It does not invoke
   Tesseract. `DocumentIngestionService.ingest` validates the adapter result
   before persistence.
2. **Chunking** — `LocalFixtureIngestionAdapter.ingest` splits each page into
   300 whitespace-separated words, no overlap. The synthetic live seed in
   `postgres_seed.seed` instead stores one chunk per synthetic record; it
   does not use that 300-word split.
3. **Embedding** — `MultilingualE5QueryEmbeddingAdapter.embed_query` prefixes
   `query: `; `embed_passages` prefixes `passage: `. `_encode` truncates to
   512 tokens, mean-pools token outputs using the attention mask, then
   L2-normalizes. It checks for 384 dimensions. `postgres_seed.seed` embeds
   `title + newline + body`; the local upload adapter currently returns a
   deterministic one-hot placeholder vector, not an E5 semantic embedding.
4. **Storage** — `DocumentIngestionPersistenceService.persist` stores
   documents/pages/chunks in PostgreSQL. `postgres_seed.seed` writes E5
   embeddings to `Chunk.embedding_384`; `Chunk.normalized_search_text`
   carries title plus body for seeded records. The reviewed environment
   report records PostgreSQL 18.7 and the pgvector server extension 1.0.0.
5. **ACL filtering** — `DocumentSearchService._eligible_chunk_filters`
   applies `document_access_condition(user_id, "read")` and limits eligible
   ingestion states to `success` or legacy `NULL`. It is applied independently
   to vector and full-text retrieval. `AnswerOrchestrationService._hydrate_evidence`
   rechecks the ACL before constructing evidence.
6. **Vector search** — `DocumentSearchService._vector_search` orders by
   pgvector cosine distance ascending; it has no explicit cosine-similarity
   cutoff. Default candidate limit is 100; maximum accepted retrieval limit
   is 1,000.
7. **Full-text search and aliases** — `DocumentSearchService._keyword_search`
   evaluates PostgreSQL `arabic`, `english`, and `simple` text-search configs,
   using `plainto_tsquery`/`ts_rank_cd`. It searches the normalized title/body
   field for seeded records. The current implementation sums rank contributions
   from every matching config and alias query.
8. **RRF** — `DocumentSearchService._fuse_rankings` uses `RRF_K=60`,
   `VECTOR_RRF_WEIGHT=1.25`, and `KEYWORD_RRF_WEIGHT=1.0`. It fuses chunk
   rankings, deduplicating by chunk ID. API search returns a page of at most
   100; answer orchestration asks search for 20.
9. **Abstention and passage selection** — `AnswerOrchestrationService.ask`
   returns insufficient for restricted/private markers and has a live
   PostgreSQL first-result lexical-overlap guard. Otherwise it hydrates at
   most 20 search candidates. `MockAnswerGenerationAdapter._ranked_evidence`
   may use exact markers, title-term matches, E5 sentence scores, or lexical
   fallback. The E5 branch sorts by dot product; it has no score threshold.
10. **Answer and citation** — `MockAnswerGenerationAdapter.compose` produces
    extractive claims with evidence chunk IDs; conflict questions select a
    draft and superseded source when both are available. `AnswerOrchestrationService._validate_output`
    validates the response shape and `_validate_references` rejects chunk IDs
    outside the hydrated evidence. `_citation` attaches source, title, status,
    page and the original stored chunk text. Thus the selected answer sentence
    can be narrower than the citation quote.

## 2. Libraries, models, parameters, and thresholds

Versions below are the pinned Python dependencies in
[`backend/requirements.lock.txt`](./backend/requirements.lock.txt), unless
identified as server/runtime facts from `TEST_REPORT.md`.

| Component | Implementation / version | Parameters or limits |
|---|---|---|
| API | FastAPI 0.168.4; Uvicorn 0.58.0 | Search API page size schema capped at 100; answer orchestration requests 20 search candidates. |
| ORM/migrations | SQLAlchemy 2.1.10; Alembic 1.20.1 | PostgreSQL live path; migrations run to head. |
| PostgreSQL / vector | PostgreSQL 18.7; server extension pgvector 1.0.0; Python `pgvector` 0.5.1 | 384-dimensional `embedding_384`. Server extension and Python package versions are distinct. |
| Search model | `intfloat/multilingual-e5-small`; ONNX Runtime 1.32.0; Transformers 4.57.6; Hugging Face Hub 0.36.2 | CPU provider; query/passages prefixed; max input length 512 tokens; mean pooling and L2 normalization. The code does not pin a Hugging Face model revision or record a model-file hash. |
| Passage segmentation | `LocalFixtureIngestionAdapter.ingest` | Up to 300 whitespace words per page chunk; no overlap. The synthetic seed stores one passage per record instead. |
| Vector candidates | `DocumentSearchService._vector_search` | Default top 100; ascending cosine distance; no cosine cutoff. |
| Full-text candidates | `DocumentSearchService._keyword_search` | Default top 100 for each retrieval call; configs `arabic`, `english`, `simple`; full-text has no fixed relevance cutoff. |
| Fusion | `DocumentSearchService._fuse_rankings` | `k=60`, vector weight 1.25, keyword weight 1.0. |
| Fusion abstention | `DocumentSearchService.search`; `Settings.abstention_min_rrf_score` | Default minimum fused RRF score 0.02. This is not an E5 similarity threshold. With the default weights, a rank-1 keyword-only result scores `1/61 ~= 0.0164` and is below this cutoff; a rank-1 vector-only result scores `1.25/61 ~= 0.0205`. |
| Answer sentence ranking | `MockAnswerGenerationAdapter._score_with_e5` | Dot product of normalized vectors; highest sentence per evidence item controls ordering. No minimum score or confidence threshold. |
| OCR | Tesseract, system version not recorded; languages `ara`, `eng`, `osd` | Benchmark used 300 DPI; grayscale, autocontrast and threshold 165. Eight-page CER results are in `TEST_REPORT.md`. |
| Office/PDF parsing | pypdf 6.21.4; python-docx 1.2.0 | PDF text-layer extraction and DOCX paragraph extraction. The local adapter does not call OCR. |

Other cutoffs in the answer path are heuristic rather than calibrated
similarity thresholds: `AnswerOrchestrationService.ask` uses raw token
overlap against the top result text; title ordering in
`MockAnswerGenerationAdapter._ranked_evidence` requires at least two
question/title token matches. Neither is an E5 confidence cutoff.

## 3. Query aliases and tuning questions

`ARABIC_ENGLISH_SEARCH_ALIASES` in `backend/app/text_normalization.py` is
applied by `arabic_search_aliases`. These are exact phrase-substring rules
after `normalize_arabic`; aliases are included in full-text query variants
and in answer overlap/ranking text. The tuning question IDs below are the
questions whose normalized wording motivates or exercises each rule.

| Arabic phrase | Added English alias(es) | Tuning question(s) |
|---|---|---|
| `القرار المؤرشف` | `archived decision` | Intended for P3-023. **Does not currently trigger**: NFKC in `normalize_arabic` changes `المؤرشف` to `المورشف`, so the table phrase does not match the normalized question. |
| `اعتماد المشتريات` | `procurement approval` | P3-025. |
| `المشتريات` | `procurement` | P3-002, P3-008, P3-025, P3-027. |
| `الموافقه` | `approval` | P3-003, P3-008, P3-023, P3-025, P3-027. This spelling is the normalized form of `الموافقة`. |
| `اعتماد` | `approval` | P3-003, P3-008, P3-023, P3-025, P3-027. |
| `استبدل` | `superseded`, `replaced` | P3-025, P3-027. It does not match every inflected form, including `استبدالها` in P3-023. |
| `مسوده` | `draft` | P3-023; normalized form of `مسودة`. |
| `ملخصات الخدمه` | `service reports` | P3-011. |
| `ملخصات` | `reports`, `summaries` | P3-011. |
| `الخدمه` | `service` | P3-011; normalized form of `الخدمة`. |
| `مره` | `monthly`, `frequency` | P3-011; normalized form of `مرة`. |
| `تعديل` | `changes`, `amendment` | P3-013. |
| `يوافق` | `approve`, `sign-off` | P3-013. |
| `الاتفاق` | `agreement` | P3-011, P3-013. |

Phrase matching uses normalized substring matching rather than token-aware
stemming. Some rules therefore miss orthographic variants, while broad
single-word rules can add aliases to multiple unrelated questions.

## 4. Ten current tuning-set citation failures

Measured with the current code and frozen tuning set, using isolated
PostgreSQL and offline E5:

```text
recall@5: Arabic 1.0000, English 1.0000
strict citations: Arabic 9/14, English 8/13, overall 17/27
failed citations: 10; retrieval misses: 0
abstention: 2/2; leakage: 0; contradictions with both sources: 2/2
```

The E5 diagnostic scores below are dot products calculated with the same
query/passages prefixes and `MockAnswerGenerationAdapter._candidate_sentences`
splitting. Expected-record candidates include the record title, as the E5
scorer does. For eight questions, the live overlap guard returns insufficient
before the answer adapter runs; those scores are diagnostic only and were not
considered by the runtime. **There is no E5 sentence-score threshold.** The
0.02 threshold is applied earlier to the fused RRF score.

| Question | Expected record; candidate sentences with dot scores | Runtime outcome / why expected evidence was not cited |
|---|---|---|
| P3-004 | `SYN-001`: “SYNTHETIC approved procurement procedure.” **0.785637**; “This is the latest approved version 3.” **0.780055**; “Procurement requests require budget approval, supplier verification, and records-office filing.” **0.800007**; Arabic latest-approved sentence **0.805634**. | Insufficient before E5. Top result is `SYN-001`, but none of the six raw query tokens (`الخطوات`, `المطلوبة`, `إحالة`, `الشراء`, `مكتب`, `السجلات؟`) occurs in its text. |
| P3-009 | `SYN-002`: title sentence **0.744068**; “Signed 2026-01-15.” **0.774186**; “Agreed to monthly service reports, a 30-day review period, and joint sign-off on changes.” **0.769436**; Arabic agreement sentence **0.760634**. | Insufficient before E5. Top result is the expected agreement, but none of `recurring`, `updates`, `parties`, `commit`, `exchange?`, `what` overlaps its text. |
| P3-010 | `SYN-002`: title sentence **0.784574**; signed-date sentence **0.772234**; agreement details sentence **0.788982**; Arabic agreement sentence **0.818649**. | Insufficient before E5. The top result is unrelated `SYN-022`; none of the raw Arabic query tokens overlaps its text. `SYN-002` is ranked third but the guard checks only the first result. |
| P3-011 | `SYN-002`: agreement details sentence **0.844111** (highest expected-record candidate); remaining expected sentences score **0.824762**, **0.796680**, **0.792749**. Actual competing sentence: `SYN-012` “مراسلة تحتاج إلى متابعة ورد مطلوب ومستحق في 2026-08-15.” **0.854524**. | The guard passes. E5 selects the higher-scoring unrelated follow-up sentence from `SYN-012`, so its citation is wrong. The expected service-report sentence is not below a threshold; it loses by ranking. |
| P3-014 | `SYN-003`: “SYNTHETIC training completion report.” **0.821100**; filing-rule sentence with `/Demo/Training/Reports` **0.856047**; Arabic filing sentence **0.815995**. | Insufficient before E5. Top result is expected `SYN-003`, but none of `directory`, `destination`, `completed`, `learning`, `reports?` matches its body tokens (including the punctuation-bearing plural token). |
| P3-015 | `SYN-003`: title sentence **0.795774**; English filing-rule sentence **0.797719**; Arabic filing sentence **0.837824**. | Insufficient before E5. Top result is expected `SYN-003`, but none of the raw query tokens (`أين`, `تحفظ`, `ملفات`, `إتمام`, `التدريب؟`) overlaps its passage under the guard's raw token comparison. |
| P3-016 | `SYN-003`: title sentence **0.782174**; English filing-rule sentence **0.807209**; Arabic filing sentence **0.774016**. | Insufficient before E5. The top result is `SYN-118`; none of `classification`, `applied`, `archiving`, `workshop`, `report?`, `what`, `when` overlaps the top text. |
| P3-017 | `SYN-003`: title sentence **0.789493**; English filing-rule sentence **0.802933**; Arabic filing sentence **0.826429**. | Insufficient before E5. Top result is expected `SYN-003`, but none of the raw Arabic query tokens overlaps its body. |
| P3-018 | `SYN-003`: English filing-rule sentence **0.821583**; title sentence **0.812801**; Arabic filing sentence **0.803219**. Actual selected competitor: `SYN-111` “access marker vault-SYN-111-current.” **0.849769**. | The guard passes (`training` overlaps). E5 chooses the synthetic ACL marker from `SYN-111`; that sentence outranks the expected filing evidence. |
| P3-019 | `SYN-012`: “Synthetic correspondence item requiring follow-up.” **0.770301**; “Reply required.” **0.819724**; “Due 2026-08-15.” **0.807890**; “No reply document has been linked.” **0.835559**; Arabic follow-up sentence **0.800369**. | Insufficient before E5. Top result is expected `SYN-012`, but none of `unanswered`, `letter`, `awaiting`, `response?`, `still` overlaps its body. |

The examples expose two distinct failure mechanisms: the first-result overlap
guard can suppress an answer even when the expected document is ranked first
or in the top five; and the sentence ranker can prefer semantically noisy
sentences over the relevant expected passage. No similarity threshold is
responsible for these ten failures.

## 5. Hardware, latency, and RAM

The hardware probe recorded in `TEST_REPORT.md`:

```text
CPU: AMD Ryzen 7 7435HS, 16 logical CPUs
RAM total: 7,412,432 kB (~7.07 GiB)
RAM available at probe: 2,264,820 kB (~2.16 GiB)
GPU: NVIDIA GeForce RTX 2050, 4,096 MiB VRAM
```

E5 inference is explicitly configured with `CPUExecutionProvider`; the
reported GPU is not used by the embedding implementation.

Latest uninstrumented `make eval-phase3` run:

| Scope | Search p50 / p95 | Answer p50 / p95 |
|---|---:|---:|
| Overall | 65.2 / 93.0 ms | 257.9 / 433.2 ms |
| Arabic | 72.1 / 107.6 ms | 261.9 / 455.0 ms |
| English | 63.7 / 81.7 ms | 74.7 / 433.2 ms |

Separate historical `make load-test` result in `TEST_REPORT.md`: 100 requests,
3 concurrent users, 0 errors, 0 permission violations; p50 69.7 ms and p95
83.9 ms. This is a separate load-test workload, not the tuning-question
answer latency.

The evaluator records search and whole-answer request time, not timings for
individual database, embedding, full-text, RRF, sentence-selection, or
citation substeps. No ingestion-throughput or PostgreSQL memory figure is
recorded. A separate local diagnostic that scored the expected-record
sentences for ten failed questions completed its scoring loop in 1.91 s and
reported Python-process `ru_maxrss` of 616,576 KiB (~602 MiB); this is not a
production-server or database RSS measurement.

## 6. Offline constraints

- `Settings.gemini_enabled` defaults to `False`.
- `run_eval._validate_database` requires `DEMO_MODE=false`, E5 embeddings,
  Gemini disabled, extractive answers, and loopback PostgreSQL; eval commands
  set Hugging Face and Transformers offline flags.
- The E5 model must already be cached for offline operation. The adapter's
  `snapshot_download` call does not pin a model revision; offline flags prevent
  fetching it during the recorded evaluation.
- The answer adapter used in the test path is deterministic extractive code.
  Gemini code is optional and present in `api.dependencies`, but the reviewed
  evaluation rejects Gemini-enabled mode.
- The Python process max-RSS diagnostic above used CPU inference. Hardware
  totals are 7.07 GiB system RAM and 4 GiB GPU VRAM; available RAM was about
  2.16 GiB at the recorded hardware probe.

## 7. Weak points evidenced by code or runs

1. **Citation quality remains below target.** The frozen tuning set measured
   17/27 strict citations (62.96%), with ten failures despite recall@5 of
   1.0. Evidence: latest `make eval-phase3` and the failure table above.
2. **First-result token guard is brittle.** Eight of the ten failures returned
   insufficient before answer generation because the top result lacked an
   exact raw query token, including cases where the expected record was
   already top-ranked. Evidence: `AnswerOrchestrationService.ask` and the
   per-question guard checks above.
3. **E5 ranking is not calibrated for abstention or support.** It always sorts
   by dot product when available, with no minimum score; the P3-011 and
   P3-018 incorrect candidates scored 0.854524 and 0.849769 versus expected
   candidates at 0.844111 and 0.821583. Evidence:
   `MockAnswerGenerationAdapter._score_with_e5`.
4. **Alias matching is hand-authored and normalization-sensitive.** It relies
   on exact normalized substrings; `القرار المؤرشف` does not match the
   normalized form of P3-023, and inflected forms such as `استبدالها` do not
   trigger `استبدل`. Evidence: `normalize_arabic`,
   `ARABIC_ENGLISH_SEARCH_ALIASES`, and the alias mapping table.
5. **Synthetic access markers can be selected as answer evidence.** P3-018
   selected the `SYN-111` access-marker sentence instead of the filing rule.
   Evidence: P3-018's measured competing E5 score and `synthetic_corpus.py`.
6. **Seeded and uploaded documents do not share the same semantic embedding
   quality.** `postgres_seed.seed` uses E5, but
   `LocalFixtureIngestionAdapter.ingest` stores a one-hot placeholder vector
   labelled `local-placeholder-not-semantic`. Evidence: those functions.
7. **Retrieval indexes are not visibly specialized for hybrid search.**
   `DocumentSearchService._keyword_search` constructs `to_tsvector` at query
   time, while `models.py` declares no GIN index for normalized full-text
   content and no ANN index for the vector column. At 120 synthetic records
   measured p95 is under 100 ms for search; scaling behavior is not measured.
8. **Chunk policy is inconsistent by path.** Local PDF/DOCX ingestion chunks
   at 300 words/page without overlap; the synthetic seed puts each entire
   record in one chunk. Evidence: `LocalFixtureIngestionAdapter.ingest` and
   `postgres_seed.seed`.
9. **The evaluation does not break down latency by internal stage or measure
   server/database memory.** It records search and answer request percentiles
   only; the 602 MiB diagnostic RSS is a separate Python process. Evidence:
   `phase3_live_evaluate._add_latency` and `_finish_metrics`.
10. **Model artifact reproducibility is incomplete.** Python dependencies are
    pinned, but `MultilingualE5QueryEmbeddingAdapter._load` names a model
    repository without a fixed revision/hash and selects the first available
    ONNX path from two candidates. Evidence: `backend/app/ai/search_e5.py`.
11. **Tesseract OCR quality remains a limitation.** The recorded synthetic
    Arabic benchmark has 43.41% CER on clean pages and 44.00% on low-quality
    pages. Evidence: `TEST_REPORT.md`; the installed Tesseract binary version
    is not recorded there.
12. **Holdout and external startup conditions are unverified.** Phase D was
    explicitly not run; Docker startup/reboot recovery and a physically
    disconnected-host startup are not demonstrated by the tuning evaluation.
    Evidence: `TEST_REPORT.md` and the current task boundary.

This architecture review is descriptive, not a production-readiness claim.
