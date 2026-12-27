# CAVT Retrieval Progress

## Handoff

- Branch: `feature/retrieval-v2`
- Current commit at the start of the corpus-generator step: `1547fb1` (`Checkpoint bilingual synthetic corpus design`)
- Latest committed checkpoint before importer-evaluator work: `ee5c3a6` (`Checkpoint synthetic retrieval corpus`)
- Current committed evaluator checkpoint before baseline run: `a7c9364` (`Checkpoint importer retrieval baseline run`)
- Current committed baseline checkpoint before E0: `8a79292` (`Record imported corpus retrieval baseline`)
- Current commit at the start of E0 implementation: `0fbfb48` (`Checkpoint E0 before implementation`)
- Current committed E0 implementation checkpoint: `517e453` (`Add heading-aware DOCX retrieval sections`)
- Current commit at the start of section-metric correction: `a050b81` (`Checkpoint initial E0 retrieval result`)
- Current committed evaluator correction before rerun: `05752a7` (`Scope section metrics to target language`)
- Starting commit: `665c10d` (`Add optional cross-language query retrieval`)
- Phase 0 implementation commit: `64bc293` (`Build balanced retrieval evaluation split`)
- Baseline code checkpoint: `09cf5a5`
- Latest progress checkpoint before corpus design: `44fff04`; generator checkpoint: `7d8fd3b`
- Worktree: existing `justTheFront` gitlink change and unrelated untracked files are present; leave them untouched.
- Official organizer data and holdout files have not been opened or evaluated.
- Phase 0 tuning baseline ran successfully; only the 40-case tuning split and synthetic import-test folder were used. No official or holdout files were opened.
- E1 tuning run completed and its code was removed because it failed acceptance. The 20 confirmation cases remain unused.
- After removal, focused ingestion/persistence tests passed (19 passed); no E1 code remains in the worktree.
- E2’s final adjustment (threshold 0.1) worsened overall recall@5 and en→ar recall@5 substantially. E2 runtime source/tests were removed; its applied migration file remains so Alembic can resolve the imported DB head. The migration was committed separately as `5e57c0c`. Post-removal focused retrieval/ingestion tests passed (28 passed).
- Existing chunking is page-level fixed 300-word windows with no overlap and no sentence or heading awareness.
- E3’s evaluator seeding bypasses `LocalFixtureIngestionAdapter` and creates one chunk per record. All 125 synthetic records are at most 78 words, below the unchanged 300-word maximum; therefore this chunking change cannot affect the tuning results.
- E3 is rejected as not measurable/applicable on the required tuning set. Its source and test are back at baseline. The E2 migration stays because Alembic requires the applied revision.
- Post-E3-removal offline ingestion tests passed (8 passed); E3 source and test are restored to baseline.
- E4 adjustment 1 (vector weight 2.0) left the weakest en→ar direction unchanged and slightly reduced overall MRR; it also changed one existing ordering assertion. No metrics violated the drop/leak limits, but it failed the required weakest-direction gain.
- E4 adjustment 2 (keyword weight 3.0, vector 1.25) passed focused search tests (13 passed) but produced metrics identical to baseline; weakest en→ar stayed unchanged.
- E4 adjustment 3 (200 candidates per retriever) passed focused search tests (13 passed) but matched baseline retrieval metrics exactly. en→ar remained unchanged and no attempt achieved the required gain.
- E4 is rejected after three adjustments; candidate/fusion source is back at baseline. Focused search tests passed (13 passed).
- E5 research complete: `mzahran1/arabic-english-reranker-mminilm`, revision `83724b76111049e596ff311a6970abc4d5319d72`, Apache-2.0; safetensors 470,588,492 bytes plus tokenizer 17,082,987 bytes. Host check: 321 GiB free disk and 3.4 GiB available RAM. No model files downloaded.
- Its published reranking scores use Wikipedia-style QA and do not establish enterprise-document gains. The user has now explicitly approved downloading the pinned revision after synthetic-corpus experiments; nothing has been downloaded yet.
- Revised sequence: generate and import synthetic long bilingual DOCX policies; establish document/section baseline on 60 tuning questions; run E0 then E1 and E3; download/test approved E5; then isolate holdouts from `make test`/`make eval`.
- Corpus design: six fully synthetic policy families, each with linked Arabic/English editions and approved v1/draft v2 files (24 DOCX total); numbered chapters/sections, repeated subsection headings, and tables. Shared generated family/section keys link language counterparts. Generate 15 tuning and 5 confirmation cases in each of ar→ar, en→en, ar→en, en→ar.
- Evaluation will use a new temporary imported PostgreSQL database and the real folder importer, never the active imported DB. The generated corpus path is git-ignored; only generator and tuning questions are tracked, and confirmation content is not opened.
- Corpus generator completed: 24 DOCX files and 60 unique tuning / 20 confirmation questions generated, with 15 cases per direction and explicit language/version targets. The corpus folder is git-ignored. Focused generator/importer/sample-file tests passed (11 passed); compileall and `git diff --check` passed. Confirmation content was not opened.
- The importer now accepts optional `family` and `language` manifest columns, propagates them into ingestion metadata, and still accepts the existing full and legacy manifest formats. Corpus manifest parsing was verified by the focused test.
- Added a tuning-only importer-backed evaluator targeting the separate `cavt_retrieval_v3` database. It refuses to reuse that database if it contains records outside this generated corpus, never drops databases, and keeps Gemini/translation disabled. Section hits are derived from numbered headings in authorized search results; ACL remains enforced by the existing search queries. Focused tests passed (13 passed); compileall and `git diff --check` passed.
- Baseline completed on `cavt_retrieval_v3`: 24 imported, 0 skipped/failed/low-confidence/no-permission rows; 60 tuning queries, 0/1,200 ACL leaks. Document recall@5 was 0.6333 overall; section recall@5 was 0.5667. No confirmation or official content was opened. E5 query/passages use the `query: ` / `passage: ` prefixes and inference ran with the local ONNX Runtime model. Transformers emitted its optional no-PyTorch warning; ONNX Runtime was available and used.
- Baseline failure stages: document level had 22 misses (18 not retrieved in top 20, 4 ranked below top 5); section level had 26 misses (8 not retrieved in top 20, 18 ranked below top 5). Answer-check rejection is not part of this retrieval-only measurement.
- E0 implementation is in place: DOCX ingestion preserves numbered section boundaries, chapter/section context, tables, and stable locators. The existing baseline database stays unchanged; E0 uses separate `cavt_retrieval_v3_e0`. Focused tests passed (44 passed); compileall and `git diff --check` passed.
- Initial E0 tuning run imported 24 files with no failures or permission omissions and had 0/1,200 leaks. Document R@5 was .5167 versus baseline .6333 and document MRR .3011 versus .4005; ar→ar and ar→en each dropped by .20. This fails the no-regression rule. The initial section score (.8000 R@5) is provisional: the evaluator allowed the opposite-language counterpart to satisfy a section target, so fix the metric to require the target language and rerun both setups before deciding. Confirmation remains unopened.
- Corrected section scoring to use the question's existing `target_languages` field, so a counterpart in the wrong language cannot satisfy section recall. Focused evaluator/corpus tests passed (5 passed); compileall and `git diff --check` passed. No question set, document, or confirmation content was changed.
- Keep old and new confirmation cases untouched except for a kept-change confirmation run explicitly required by acceptance. Never read official or holdout content.
- Next action: rerun the current and E0 setups on the 60 tuning cases with target-language-aware section scoring; then decide E0 acceptance.

## Experiment status

| Experiment / task | Status | Notes |
|---|---|---|
| Phase 0 evaluator and synthetic dataset | kept | Added recall@1, recall@5, MRR, all four direction groups, leak checks, p95, peak RSS, 40 tuning cases, and 20 separate confirmation cases. Current baseline recorded below. Confirmation split remains unused. |
| Official-data question template | kept | Added an empty CSV header template; no official files were read. |
| E1 context header | removed | E1 left weakest-direction recall@5 unchanged and reduced ar→en MRR by 0.0371. It failed the acceptance threshold and was reverted. No confirmation run. |
| E2 Arabic lexical search | rejected; runtime removed, applied migration retained | Three tuning adjustments failed acceptance. Threshold 0.3 raised ar→ar MRR but left weakest en→ar unchanged; threshold 0.1 dropped overall R@5 to .6944 and en→ar R@5 to .3333. Runtime/test code is removed. The applied migration remains in history so Alembic can resolve the imported DB head. |
| E3 heading/sentence chunking | rejected and removed | Evaluator seed bypasses the ingestion adapter, all 125 synthetic records are at most 78 words, and the 12 imported test files were skipped by hash. E3 could not affect the required tuning split; source/test code is back at baseline. |
| E4 candidate counts and fusion | rejected and removed | Vector weight 2.0 slightly lowered overall MRR; keyword weight 3.0 and candidate limit 200 both matched baseline without weakest-direction gain. Candidate/fusion source is back at baseline. |
| E5 small reranker | approved; planned after E0/E1/E3 | Model `mzahran1/arabic-english-reranker-mminilm`, SHA `83724b76111049e596ff311a6970abc4d5319d72`, Apache-2.0. Weights 470,588,492 bytes; tokenizer 17,082,987 bytes. Host has 321 GiB free disk and 3.4 GiB available RAM. Nothing downloaded. Published benchmark is Wikipedia-style, not enterprise data. |
| Revised synthetic corpus generator | kept | Generated 24 synthetic DOCX files and separate 60 unique tuning / 20 confirmation question sets (15 per direction). Documents have numbered chapters, repeated section headings, 16 tables each, and linked approved/draft versions. The corpus directory is git-ignored. Manifest family/language fields are optional and backward-compatible. Focused tests: 11 passed. |
| New-corpus baseline | measured | `make retrieval-corpus-eval` imported all 24 synthetic DOCX files into guarded database `cavt_retrieval_v3` and measured only the 60 tuning cases. Document R@5 .6333, section R@5 .5667, 0/1,200 leaks. |
| E0 heading/context/link experiment | running; measurement correction | Initial document R@5 .5167 versus .6333 baseline; ar→ar and ar→en each dropped .20, so E0 currently fails acceptance. Section R@5 .8000 is provisional because the evaluator did not restrict section matches to the expected target language. The metric now enforces `target_languages`; rerun baseline plus E0 using tuning only; do not use confirmation. |
| E1 context-header rerun | todo | Rerun on the new importer-backed synthetic corpus, one experiment at a time. |
| E3 chunking rerun | todo | Rerun on long synthetic docs so heading/sentence chunking is exercised. |
| E5 reranker | approved, not downloaded | User approved download after the E0/E1/E3 sequence. Keep pinned SHA `83724b76111049e596ff311a6970abc4d5319d72`; license/size already verified. |
| Holdout-safe test targets | todo | Ensure `make test` and `make eval` use tuning-only manifests and cannot load confirmation/holdout manifests, then run them. |
| E6 larger reranker | blocked | Prior host check: about 3.3 GiB available RAM and 3,667 MiB free VRAM; do not download without renewed resource/license/size checks and approval. |
| E7 fine-tuned embedder | blocked | Verify license, size, revision, free space, and obtain approval before download. |
| E8 base embedder | blocked | Only consider if E7 is rejected; verify first. |
| E9 translation | kept, provisional | Existing implementation is committed but remains off by default; prior ten-case cross-language recall@5 was 0.30 current and 0.70 with translation, with zero measured leaks. Confirm on the new split before recommending. |
| Phase 2 answer quality | todo | Start only after retrieval experiments; preserve server-owned evidence selection and checks. |

## Metrics

| Date | Commit | Sample | Setup | Metrics |
|---|---|---:|---|---|
| Prior session; exact date not recorded | `078e1ae` | 70 tuning questions | Current | Overall recall@5 0.9429, MRR 0.7248, 0 false answers, 3 false refusals, 0 leaks. |
| Prior session; exact date not recorded | `078e1ae` | 10 synthetic cross-language questions | Current | Recall@5 0.30, MRR 0.25, 0 leaks. |
| Prior session; exact date not recorded | `665c10d` | 10 synthetic cross-language questions | Translation | Recall@5 0.70, MRR 0.47; Arabic 0.80, English 0.60; search p95 1,089 ms; 0 leaks. |
| 2026-12-27 | `a7c9364` | 60; 15 per direction | Current importer, document level | Overall R@1 .2500, R@5 .6333, MRR .4005, leaks 0/1,200, search p95 236.71 ms, process peak RSS 975.05 MiB. |
| 2026-12-27 | `a7c9364` | 60; 15 per direction | Current importer, section level | Overall R@1 .1500, R@5 .5667, MRR .3455, leaks 0/1,200, search p95 236.71 ms, process peak RSS 975.05 MiB. |
| 2026-12-27 | `a7c9364` | 15 per direction | Current importer, document R@1 / R@5 / MRR | ar→ar .4667/.7333/.5500; en→en .5333/1.0000/.7667; ar→en .0000/.3333/.1345; en→ar .0000/.4667/.1506. |
| 2026-12-27 | `a7c9364` | 15 per direction | Current importer, section R@1 / R@5 / MRR | ar→ar .0667/.4667/.2318; en→en .2000/.8000/.4583; ar→en .1333/.5333/.3082; en→ar .2000/.4667/.3836. |
| 2026-12-27 | `d362b03` | 60; 15 per direction | E0 initial, document level | Overall R@1 .1333, R@5 .5167, MRR .3011, leaks 0/1,200, search p95 236.99 ms, process peak RSS 844.42 MiB. ar→ar R@5 .5333, en→en 1.0000, ar→en .1333, en→ar .4000. Fails no-regression; section metric pending language-aware correction. |
| 2026-12-27 | `d362b03` | 60; 15 per direction | E0 initial, section level (provisional) | R@1 .7167, R@5 .8000, MRR .7586, leaks 0/1,200. Provisional because opposite-language sections were counted as target-language hits. |
| 2026-12-27 | `09cf5a5` | 40 tuning questions (36 answerable) | Current | Overall recall@1 0.5000, recall@5 0.7500, MRR@20 0.6019, leaks 0/800, search p95 40.38 ms, peak RSS 1,018.87 MiB. |
| 2026-12-27 | `09cf5a5` | 40 tuning questions (36 answerable) | Current, by direction | ar→ar: R@1 .3333, R@5 .7778, MRR .4759, p95 53.09 ms; en→en: .7778, 1.0000, .8889, 21.51 ms; ar→en: .3333, .6667, .4815, 50.80 ms; en→ar: .5556, .5556, .5614, 19.30 ms. All directions: 0 leaks. |
| 2026-12-27 | `09cf5a5` | Import-test folder (14 queries, 11 answerable) | Current, imported dataset | R@1 .8182, R@5 1.0000, MRR .9091, leaks 0/58, p95 23.00 ms; external processing forced off. |
| 2026-12-27 | E1 working tree after `9e87cb0` | 40 tuning questions (36 answerable) | E1 metadata header | Overall R@1 .5000, R@5 .7500, MRR@20 .5918, leaks 0/800, p95 39.24 ms, peak RSS 1,182.54 MiB. |
| 2026-12-27 | E1 working tree after `9e87cb0` | 40 tuning questions (36 answerable) | E1 by direction | ar→ar: R@1 .3333, R@5 .7778, MRR .4611, p95 60.20 ms; en→en: .7778, 1.0000, .8889, 21.63 ms; ar→en: .3333, .6667, .4444, 62.38 ms; en→ar: .5556, .5556, .5728, 23.50 ms. All directions: 0 leaks. |
| 2026-12-27 | E2 working tree after `62e4bd3` | 40 tuning questions (36 answerable) | E2, trigram weight 1.0 | Overall R@1 .5000, R@5 .7500, MRR@20 .6056, leaks 0/800, p95 46.33 ms, peak RSS 1,021.38 MiB. No direction met the required improvement. |
| 2026-12-27 | E2 working tree after `62e4bd3` | 40 tuning questions (36 answerable) | E2 by direction, trigram weight 1.0 | ar→ar: R@1 .3333, R@5 .7778, MRR .4907, p95 57.02 ms; en→en: .7778, 1.0000, .8889, 29.50 ms; ar→en: .3333, .6667, .4815, 56.83 ms; en→ar: .5556, .5556, .5614, 25.39 ms. All directions: 0 leaks. |
| 2026-12-27 | E2 working tree after `178a6a0` | 40 tuning questions (36 answerable) | E2, trigram weight 3.0 | Overall R@1 .5000, R@5 .7500, MRR@20 .6103, leaks 0/800, p95 45.16 ms, peak RSS 1,018.68 MiB. No direction met minimum gain. |
| 2026-12-27 | E2 working tree after `b6d24d5` | 40 tuning questions (36 answerable) | E2, weight 1.0, threshold 0.3 | Overall R@1 .5556, R@5 .7500, MRR@20 .6485, leaks 0/800, p95 45.01 ms, peak RSS 1,020.88 MiB. en→ar unchanged from baseline; no direction met the required weakest-direction gain. |
| 2026-12-27 | E2 working tree after `a79ee22` | 40 tuning questions (36 answerable) | E2, weight 1.0, threshold 0.1 | Overall R@1 .5000, R@5 .6944, MRR@20 .5868, leaks 0/800, p95 45.44 ms, peak RSS 1,020.82 MiB. en→ar R@5 .3333 / MRR .3392, materially worse than baseline. |
| 2026-12-27 | E3 working tree after `b6dd5a6` | 40 tuning questions (36 answerable) | E3 attempted | Overall/directional metrics matched baseline exactly (R@1 .5000, R@5 .7500, MRR .6019, leaks 0/800, p95 36.48 ms, peak RSS 1,019.38 MiB). Not an E3 measure: seed bypasses chunking; all 125 synthetic records are ≤78 words; importer skipped 12 prior files. |
| 2026-12-27 | E4 working tree after `1924219` | 40 tuning questions (36 answerable) | Vector RRF weight 2.0 | Overall R@1 .5000, R@5 .7500, MRR .5973, leaks 0/800, p95 39.68 ms, peak RSS 1,020.48 MiB. en→ar unchanged; ar→en MRR fell .0185, within the 0.02 limit. |
| 2026-12-27 | E4 working tree after `02d27a0` | 40 tuning questions (36 answerable) | Keyword RRF weight 3.0, vector 1.25 | Metrics exactly matched baseline: R@1 .5000, R@5 .7500, MRR .6019, leaks 0/800, p95 31.44 ms, peak RSS 1,018.62 MiB. |
| 2026-12-27 | E4 working tree after `0421afa` | 40 tuning questions (36 answerable) | Vector/keyword candidate limit 200 | Metrics exactly matched baseline: R@1 .5000, R@5 .7500, MRR .6019, leaks 0/800, p95 37.87 ms, peak RSS 1,020.22 MiB. |

MRR uses the returned top-20 ranking. The 20 confirmation cases have not been opened by the evaluator or measured.

## Tried and blocked

- Translation improved the earlier ten-case cross-language measurement, but that sample did not meet the 95% target and was not a held-aside confirmation set.
- A repeat translation evaluation in the previous session stopped before evaluation because PostgreSQL port 5433 refused a connection. In this turn, a read-only `SELECT 1` connectivity check passed.
- The existing full `make test` suite includes tests that read held-out examples from combined evaluation manifests. To honor the no-holdout rule, it was not run; focused tests that do not access those manifests passed.
- No model weights have been downloaded. The pinned E5 model is approved for download at the planned step after E0/E1/E3.
- Baseline retrieval failures on the 40 tuning cases: `R2-ar_to_ar-3-1`, `R2-ar_to_ar-3-2`, `R2-ar_to_en-4-1`, `R2-ar_to_en-4-2`, `R2-ar_to_en-5-2`, `R2-en_to_ar-2-1`, `R2-en_to_ar-3-1`, and `R2-en_to_ar-3-2` were not retrieved in top 20; `R2-en_to_ar-2-2` was ranked below top 5. This retrieval-only run does not classify wrong evidence selection or answer-check rejection.
- E1 result: weakest direction en→ar remained at recall@5 .5556 (required +.05 or MRR +.05); ar→en MRR fell .0371, exceeding the allowed 0.02 drop. E1 has no acceptance; remove its code without using confirmation cases.
- E1 failure stages: the same eight cases remained absent from top 20; `R2-en_to_ar-2-2` remained below top 5. No answer-quality stage was measured.
- E1 source and test changes have been reverted. The post-revert targeted ingestion/persistence tests passed (19 passed).
- E2 first tuning result: en→ar remained the weakest direction at R@5 .5556 / MRR .5614; no direction improved by R@5 +.05 or MRR +.05. Failure stages were the same nine case IDs as the baseline. No leaks; p95 46.33 ms.
- E2 adjustment 1 (trigram weight 3.0): no recall change; overall MRR .6103 versus baseline .6019, still below the required +.05. The same nine retrieval failures remained.
- E2 adjustment 2 (transaction-local threshold 0.3, weight reset to 1.0): ar→ar MRR improved to .6620, while en→ar remained unchanged at R@5 .5556 / MRR .5614. Overall R@5 remained .7500, no leaks, and p95 was 45.01 ms. This does not satisfy the weakest-direction acceptance criterion.
- E2 adjustment 3 (threshold 0.1): overall R@5 fell to .6944 and en→ar R@5/MRR fell to .3333/.3392. Reject and remove the experiment. No confirmation evaluation was run.
- E2 runtime source/test diffs are empty after three failed adjustments; post-removal focused tests passed (28 passed). The applied migration file was restored because it is required to resolve the imported DB's Alembic history.
- E2 focused tests passed (30 passed). Full tests/eval were not run because they read holdout-containing manifests.
- The first E3 tuning command stopped during `make import` before retrieval because Alembic could not find already-applied revision `7ad3c4e91f26`. No evaluation questions ran; restoring the migration resolved it.
- E3 does not alter synthetic benchmark rows: `postgres_seed.seed()` writes one body chunk per record, and all 125 synthetic records are under 78 words. The importer skipped all 12 existing import-test files. Reject as not measurable on this tuning set; do not claim a retrieval gain.
- E4 adjustment 1 (vector weight 2.0): en→ar remained R@5 .5556 / MRR .5614; overall MRR fell .0046. One focused order assertion changed (12 passed, 1 failed), so do not keep this setting.
- E4 adjustment 2 (keyword weight 3.0, vector 1.25): focused search tests passed (13 passed), but all retrieval metrics matched baseline and en→ar did not improve.
- E4 adjustment 3 (candidate limits 200 each, weights restored): focused search tests passed (13 passed); all retrieval metrics matched baseline. Reject and restore defaults after three attempts.
- E4 source settings were restored; focused search tests passed (13 passed).
- E5 model card/API verified the immutable SHA, Apache-2.0 license, 470.6 MB weights and 17.1 MB tokenizer. Host resource check: 321 GiB disk free, 3.4 GiB RAM available. No download; awaiting approval.
- The user has approved E5 download for the revised work, after the corpus experiments. Keep the already-verified pin and do not download before its planned step.

## Next action

Rerun the current and E0 databases with `make retrieval-corpus-eval` and `make retrieval-corpus-eval RETRIEVAL_CORPUS_SETUP=e0`; section-level matching now requires the question's target language. Keep the baseline database unchanged. E0's document-level result currently fails acceptance; confirmation remains untouched. No E3/E4 code is retained; the applied E2 migration stays for Alembic compatibility. Keep all official data untouched.

## Resume commands

- Restore local evaluation database: `sudo env HOME=/home/yocto docker compose up -d postgres`
- Current tuning retrieval baseline: `make retrieval-eval`
- Regenerate the isolated synthetic corpus/question files: `make retrieval-corpus`
- Import into the isolated benchmark DB and measure tuning baseline: `make retrieval-corpus-eval`
- Explicit confirmation run, only after a change is kept on tuning: `make retrieval-eval RETRIEVAL_SPLIT=confirmation`
- Translation measurement (synthetic tuning cases only): `make retrieval-eval RETRIEVAL_SETUP=translation`
- Tuning answer-quality check: `make eval`
- Full non-holdout test suite: `make test`

## Waiting on

- Download E5 only at the user-approved step after E0/E1/E3, using the verified immutable revision.
- User-authored official-data questions and expected IDs, if official-data evaluation is later authorized. This agent must not read the official files.
