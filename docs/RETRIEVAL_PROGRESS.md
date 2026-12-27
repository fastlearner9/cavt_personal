# CAVT Retrieval Progress

## Handoff

- Branch: `feature/retrieval-v2`
- Starting commit: `665c10d` (`Add optional cross-language query retrieval`)
- Current commit: `665c10d`
- Worktree: existing `justTheFront` gitlink change and unrelated untracked files are present; leave them untouched.
- Official organizer data and holdout files have not been opened or evaluated.
- Next action: extend the synthetic retrieval evaluator with recall@1, recall@5, MRR, per-direction groups, leak checks, p95 latency, and peak-memory reporting; add the synthetic tuning/confirmation split before taking a fresh baseline.

## Experiment status

| Experiment / task | Status | Notes |
|---|---|---|
| Phase 0 evaluator and synthetic dataset | running | Existing evaluator has 10 cross-language cases and recall@5/MRR/latency/leak metrics; it lacks recall@1, four directional groups for same/cross-language pairs, peak memory, and the requested 60-case tuning/confirmation split. |
| Official-data question template | todo | Create a blank template only; do not inspect official data. |
| E1 context header | todo | |
| E2 Arabic lexical search | todo | |
| E3 heading/sentence chunking | todo | |
| E4 candidate counts and fusion | todo | |
| E5 small reranker | todo | Verify license, size, revision, free space, and obtain approval before download. |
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

These are historical measurements from the previous work session. No fresh baseline has been run for this handoff.

## Tried and blocked

- Translation improved the earlier ten-case cross-language measurement, but that sample did not meet the 95% target and was not a held-aside confirmation set.
- A repeat translation evaluation stopped before evaluation because PostgreSQL port 5433 refused a connection. `make doctor` reported Docker access requires interactive sudo. The exact recovery command is `sudo env HOME=/home/yocto docker compose up -d postgres`.
- No model weights were downloaded. Model work requires renewed license, artifact-size, and disk-space checks and user approval before any download.

## Resume commands

- Restore local evaluation database: `sudo env HOME=/home/yocto docker compose up -d postgres`
- Current retrieval baseline: `make retrieval-eval`
- Translation measurement (synthetic questions only): `make retrieval-eval RETRIEVAL_SETUP=translation`
- Tuning answer-quality check: `make eval`
- Full non-holdout test suite: `make test`

## Waiting on

- PostgreSQL availability before any fresh evaluation.
- Explicit approval before downloading any third-party model weights.
- User-authored official-data questions and expected IDs, if official-data evaluation is later authorized. This agent must not read the official files.
