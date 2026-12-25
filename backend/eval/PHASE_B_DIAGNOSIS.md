# Phases B/C — Tuning regression and citation diagnosis

Phase D was not run. `questions_phase3.jsonl` remains unchanged; no holdout
file was created or read.

## Commit-by-commit Arabic recall trace

Command at each revision: `make eval-phase3`, using the frozen 30-question
set, an isolated PostgreSQL database, and offline E5 embeddings. The snapshots
below were evaluated in temporary source trees; the repository and `export/`
were not changed for those historical runs.

| Commit | Relevant change | Arabic recall@5 | English recall@5 | Overall citations | Contradictions both cited | Answer p95 |
|---|---|---:|---:|---:|---:|---:|
| `55322f4` | 10/29 baseline | 0.8846 | 0.8333 | 10/29 | 1/2 | 75.7 ms |
| `ca3478b` | Test-set freeze; no application/corpus code | 0.8846 | 0.8333 | 10/29 | 1/2 | 74.8 ms |
| `34149e6` | A2 corpus, metadata, and ACL seeding changes | 0.6923 | 1.0000 | 9/29 | 0/2 | 75.0 ms |
| `3733090` | Failure diagnostics only | 0.6923 | 1.0000 | 9/29 | 0/2 | 73.3 ms |
| `e177dd2` | E5 passage selection and abstention | 0.6923 | 1.0000 | 11/27 | 1/2 | 387.9 ms |
| `1109064` | Title indexing | 0.6923 | 1.0000 | 11/27 | 1/2 | 379.1 ms |
| `cc256b8` | Vector RRF weight 1.25 | 0.6923 | 1.0000 | 11/27 | 1/2 | 387.8 ms |
| `54ab809` | Documentation checkpoint | 0.6923 | 1.0000 | 11/27 | 1/2 | 397.9 ms |
| Current B/C changes | Arabic-English aliases and semantic superseded selection | 1.0000 | 1.0000 | 17/27 | 2/2 | 466.6 ms |

The first observed drop is at `34149e6`, where the synthetic corpus and ACL
seeding changed. Passage-selection, title-index, and RRF changes did not
change Arabic recall. This locates the regression at the A2 corpus state, not
those later ranking or answer-selection commits. The commit combines several
corpus/seed changes, so this trace does not attribute the drop to one A2
sub-hunk.

## Corpus text preservation check

The frozen questions reference six unique expected or restricted-target
records: `SYN-001`, `SYN-002`, `SYN-003`, `SYN-012`, `SYN-117`, and `SYN-119`.
The check loaded `generate()` at `55322f4` and `34149e6`, then compared each
record's title and body against the expected/target IDs in
`questions_phase3.jsonl`.

```text
expected_or_target_records 6 missing [] text_changed_count 0
```

No expected/target record lost or changed title/body text in the corpus
rewrite. Requested metadata corrections are separate from that text check.

## Citation failure classes before the latest B/C changes

At `54ab809`, evaluation reported 11/27 citations and 1/2 contradictions.
The earlier A2 diagnostic reported four retrieval misses, wrong/empty
citations, and two extra restricted citations. The current rerun is below;
the previous classification is retained only as historical context.

## Current B/C run

Command: `make eval-phase3` (isolated PostgreSQL + offline E5).

Measured output:

```text
Arabic recall@5=1.0000; MRR=0.8487; citations=9/14
English recall@5=1.0000; MRR=0.8472; citations=8/13
Overall recall@5=1.0000; MRR=0.8480; citations=17/27
abstention=2/2; leakage=0; contradictions_with_both_sources=2/2
answer p50=299.6 ms; answer p95=466.6 ms
```

Ten questions still fail citation selection. They are not retrieval misses:
all relevant expected evidence appears in the top five (recall@5 is 1.0).
Question-level failure classes:

| Class | Count |
|---|---:|
| Retrieval miss | 0 |
| Wrong or empty supporting-passage selection | 10 |
| Of those, wrong/extra cited document | 2 |
| Scorer bug | 0 |
| Wrong expectation | 0 |

The two wrong citations are included in the ten wrong/empty passage-selection
failures, not added to the total. Eight failures emit no citation; two emit a
non-expected document. Five examples from the latest run:

| ID | Question | Expected ID | Top-5 IDs | Cited IDs | Quoted passage |
|---|---|---|---|---|---|
| `CAVT-P3-004` | ما الخطوات المطلوبة قبل إحالة طلب الشراء إلى مكتب السجلات؟ | `SYN-001` | `SYN-001`, `SYN-070`, `SYN-007`, `SYN-022`, `SYN-005` | none | none |
| `CAVT-P3-011` | كم مرة يجب إرسال ملخصات الخدمة وفق الاتفاق؟ | `SYN-002` | `SYN-002`, `SYN-003`, `SYN-111`, `SYN-079`, `SYN-012` | `SYN-012` | “SYNTHETIC correspondence item requiring follow-up. Reply required. Due 2026-08-15. No reply document has been linked. مراسلة تحتاج إلى متابعة ورد مطلوب ومستحق في 2026-08-15.” |
| `CAVT-P3-014` | Which directory is the destination for completed learning reports? | `SYN-003` | `SYN-003`, `SYN-118`, `SYN-111`, `SYN-045`, `SYN-029` | none | none |
| `CAVT-P3-018` | Which label should accompany the archived training results? | `SYN-003` | `SYN-118`, `SYN-111`, `SYN-003`, `SYN-113`, `SYN-110` | `SYN-111` | “Synthetic record 111. Status is approved. Partner is Partner Gamma. This approved/unknown fixture describes filing and follow-up requirements. access marker vault-SYN-111-current.” |
| `CAVT-P3-019` | Which unanswered letter is still awaiting a response? | `SYN-012` | `SYN-012`, `SYN-032`, `SYN-080`, `SYN-008`, `SYN-110` | none | none |

## Denominator change: 29 to 27

The scorer was not changed. Its denominator remains
`max(number of emitted citations, number of relevant expected IDs)` per
question. The Phase A2 run had 27 positive expected citation slots plus two
extra citations on restricted questions (`CAVT-P3-026` and `CAVT-P3-027`),
for 29 counted items. Once the answer path abstained on restricted/private
queries, those two responses emitted no citations; the denominator returned
to the 27 positive expected slots. Restricted expected IDs remain excluded
from relevant citation IDs. The scorer formula is unchanged from `55322f4`.

## Contradiction recovery

The Arabic query aliases now retrieve the bilingual contradiction passages,
and superseded evidence is ranked by question relevance rather than simply
selecting the first superseded document. The latest run cited both expected
sources for both conflict questions: `SYN-117` (“procurement approval is
still draft”) and `SYN-119` (“procurement approval was superseded”),
measuring 2/2. The superseded-only Arabic question also now cites `SYN-119`.

## Verification

```text
make test
821 passed, 1 skipped, 0 failed
SKIPPED: Surya unavailable; licence and weights unverified

make eval-phase3
Arabic recall@5=1.0000; English recall@5=1.0000
citations=17/27; contradictions=2/2; leakage=0
answer p95=466.6 ms
```

The only skipped test remains Surya; it is not counted as passed. Remaining
work is citation selection (10 failed questions). Phase D and the external
holdout remain untouched.
