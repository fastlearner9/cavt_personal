# CAVT Retrieval Progress

## Handoff

- Branch: `feature/retrieval-v2`
- Starting commit: `665c10d` (`Add optional cross-language query retrieval`)
- Phase 0 implementation commit: `64bc293` (`Build balanced retrieval evaluation split`)
- Latest handoff commit before resuming: `72360ba`
- Worktree: existing `justTheFront` gitlink change and unrelated untracked files are present; leave them untouched.
- Official organizer data and holdout files have not been opened or evaluated.
- Phase 0 evaluator and case files are committed. Focused safe tests passed (18 passed); no DB-backed evaluation has run.
- PostgreSQL connectivity check now passes (`SELECT 1` only); no sudo credentials were used.
- Next action: run `make retrieval-eval` on tuning only and record the fresh baseline. Do not read or evaluate the confirmation split during tuning.

## Experiment status

| Experiment / task | Status | Notes |
|---|---|---|
| Phase 0 evaluator and synthetic dataset | running | Added recall@1, recall@5, MRR, all four direction groups, leak checks, p95, peak RSS, 40 tuning cases, and 20 separate confirmation cases. PostgreSQL connectivity is available; baseline has not yet been measured. Confirmation split remains unused. |
| Official-data question template | kept | Added an empty CSV header template; no official files were read. |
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

These are historical measurements from the previous work session. The fresh Phase 0 tuning baseline is now in progress.

## Tried and blocked

- Translation improved the earlier ten-case cross-language measurement, but that sample did not meet the 95% target and was not a held-aside confirmation set.
- A repeat translation evaluation in the previous session stopped before evaluation because PostgreSQL port 5433 refused a connection. In this turn, a read-only `SELECT 1` connectivity check passed.
- The existing full `make test` suite includes tests that read held-out examples from combined evaluation manifests. To honor the no-holdout rule, it was not run; focused tests that do not access those manifests passed.
- No model weights were downloaded. Model work requires renewed license, artifact-size, and disk-space checks and user approval before any download.

## Resume commands

- Restore local evaluation database: `sudo env HOME=/home/yocto docker compose up -d postgres`
- Current tuning retrieval baseline: `make retrieval-eval`
- Explicit confirmation run, only after a change is kept on tuning: `make retrieval-eval RETRIEVAL_SPLIT=confirmation`
- Translation measurement (synthetic tuning cases only): `make retrieval-eval RETRIEVAL_SETUP=translation`
- Tuning answer-quality check: `make eval`
- Full non-holdout test suite: `make test`

## Waiting on

- Explicit approval before downloading any third-party model weights.
- User-authored official-data questions and expected IDs, if official-data evaluation is later authorized. This agent must not read the official files.
