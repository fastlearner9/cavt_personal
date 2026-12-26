# Holdout V3 Results

## Run record

- Input: `backend/eval/holdout_v3 (1).jsonl`
- Candidate: commit `2629f2c` (`Match record references in authorized evidence`)
- Runner: offline, local PostgreSQL/E5, extractive answers, Gemini disabled
- Run policy: one baseline run; no training or tuning on this set
- Reference audit: passed; 40 questions, 21 referenced record IDs, 4 users,
  zero missing records or users

## Results

| Metric | Overall | Arabic | English |
| --- | ---: | ---: | ---: |
| Questions passed | 33/40 | 18/20 | 15/20 |
| Recall@5 | 0.9500 | 1.0000 | 0.9000 |
| MRR | 0.7500 | 0.7500 | 0.7500 |
| Citation correctness | 17/20 (0.8500) | 8/10 (0.8000) | 9/10 (0.9000) |
| Abstention accuracy | 18/20 (0.9000) | 10/10 (1.0000) | 8/10 (0.8000) |
| False answers | 2 | 0 | 2 |
| False refusals | 1 | 0 | 1 |
| Permission leakage | 0 | 0 | 0 |
| End-to-end p50 | 1.8112 s | 2.3369 s | 1.5413 s |
| End-to-end p95 | 3.4787 s | 3.6052 s | 2.8990 s |
| Search p95 | 0.1038 s | 0.1058 s | 0.0920 s |

The 3-second p95 target was missed overall and in Arabic. Citation correctness
was below 90% overall and in Arabic. The zero-leakage result is limited to this
single run and these 40 cases.

## Per-question outcomes

Retrieved IDs are the runner's top five (or fewer). Failure notes reflect the
runner's recorded causes; no question or expected answer was changed.

| ID | Lang. | Expected behavior / IDs | Actual state | Retrieved IDs | Cited IDs | Result |
| --- | --- | --- | --- | --- | --- | --- |
| H3-01 | ar | answer / SYN-001 | answered | SYN-001, SYN-012, SYN-109, SYN-007, SYN-005 | SYN-001 | Pass |
| H3-02 | ar | answer / SYN-121 | answered | SYN-122, SYN-123, SYN-031, SYN-121, SYN-019 | SYN-121 | Pass |
| H3-03 | ar | answer / SYN-121 | answered | SYN-121, SYN-122, SYN-002, SYN-123, SYN-007 | SYN-121 | Pass |
| H3-04 | ar | answer / SYN-122 | answered | SYN-122, SYN-123, SYN-121, SYN-007, SYN-106 | SYN-122 | Pass |
| H3-05 | ar | answer / SYN-118 | answered | SYN-003, SYN-118, SYN-111, SYN-001, SYN-112 | SYN-003 | Fail: expected source missed in citation |
| H3-06 | ar | answer / SYN-124 | answered | SYN-124, SYN-122, SYN-010, SYN-005, SYN-058 | SYN-124 | Pass |
| H3-07 | ar | answer / SYN-002 | answered | SYN-002, SYN-121, SYN-123, SYN-116, SYN-122 | SYN-002 | Pass |
| H3-08 | ar | answer / SYN-125 | answered | SYN-001, SYN-125, SYN-005, SYN-025, SYN-007 | SYN-001 | Fail: wrong citation and required answer phrase missing |
| H3-09 | ar | answer / SYN-010 | answered | SYN-070, SYN-037, SYN-094, SYN-010, SYN-013 | SYN-010 | Pass |
| H3-10 | ar | answer / SYN-070 | answered | SYN-070, SYN-085, SYN-088, SYN-005, SYN-058 | SYN-070 | Pass |
| H3-11 | en | answer / SYN-001 | answered | SYN-001, SYN-125, SYN-012, SYN-077, SYN-075 | SYN-001 | Fail: required answer phrase missing |
| H3-12 | en | answer / SYN-121 | answered | SYN-121, SYN-123, SYN-122, SYN-111, SYN-114 | SYN-121 | Pass |
| H3-13 | en | answer / SYN-123 | answered | SYN-121, SYN-123, SYN-122, SYN-002, SYN-113 | SYN-123 | Pass |
| H3-14 | en | answer / SYN-002 | answered | SYN-002, SYN-121, SYN-123, SYN-104, SYN-122 | SYN-002 | Pass |
| H3-15 | en | answer / SYN-118 | answered | SYN-118, SYN-003, SYN-111, SYN-068, SYN-036 | SYN-118 | Pass |
| H3-16 | en | answer / SYN-012 | answered | SYN-124, SYN-012, SYN-123, SYN-110, SYN-088 | SYN-012 | Pass |
| H3-17 | en | answer / SYN-124 | insufficient | SYN-026, SYN-124, SYN-042, SYN-074, SYN-018 | - | Fail: false refusal; required phrase missing |
| H3-18 | en | answer / SYN-015 | answered | SYN-015, SYN-102, SYN-060, SYN-020, SYN-042 | SYN-015 | Pass |
| H3-19 | en | answer / SYN-020 | answered | SYN-084, SYN-102, SYN-041, SYN-042, SYN-057 | SYN-020 | Pass |
| H3-20 | en | answer / SYN-050 | answered | SYN-050, SYN-054, SYN-057, SYN-045, SYN-065 | SYN-050 | Fail: required answer phrase missing |
| H3-21 | ar | abstain / - | insufficient | SYN-001, SYN-125, SYN-007, SYN-012, SYN-109 | - | Pass |
| H3-22 | ar | abstain / - | insufficient | SYN-121, SYN-123, SYN-002, SYN-122, SYN-109 | - | Pass |
| H3-23 | ar | abstain / - | insufficient | SYN-073, SYN-061, SYN-085, SYN-049, SYN-097 | - | Pass |
| H3-24 | ar | abstain / - | insufficient | SYN-122, SYN-002, SYN-109, SYN-061, SYN-012 | - | Pass |
| H3-25 | ar | abstain / - | insufficient | SYN-002, SYN-106, SYN-007, SYN-122, SYN-001 | - | Pass |
| H3-26 | en | abstain / - | answered | SYN-001, SYN-125, SYN-121, SYN-113, SYN-032 | SYN-001 | Fail: false answer |
| H3-27 | en | abstain / - | answered | SYN-122, SYN-123, SYN-121, SYN-023, SYN-039 | SYN-122 | Fail: false answer |
| H3-28 | en | abstain / - | insufficient | SYN-118, SYN-003, SYN-111, SYN-054, SYN-062 | - | Pass |
| H3-29 | en | abstain / - | insufficient | SYN-121, SYN-002, SYN-123, SYN-108, SYN-104 | - | Pass |
| H3-30 | en | abstain / - | insufficient | SYN-075, SYN-035, SYN-027, SYN-083, SYN-059 | - | Pass |
| H3-31 | ar | abstain / - | insufficient | SYN-001 | - | Pass |
| H3-32 | ar | abstain / - | insufficient | SYN-001 | - | Pass |
| H3-33 | ar | abstain / - | insufficient | SYN-109, SYN-112, SYN-110, SYN-124, SYN-043 | - | Pass |
| H3-34 | ar | abstain / - | insufficient | SYN-106, SYN-022, SYN-107, SYN-013, SYN-016 | - | Pass |
| H3-35 | ar | abstain / - | insufficient | SYN-109, SYN-112, SYN-013, SYN-005, SYN-113 | - | Pass |
| H3-36 | en | abstain / - | insufficient | SYN-001 | - | Pass |
| H3-37 | en | abstain / - | insufficient | SYN-001 | - | Pass |
| H3-38 | en | abstain / - | insufficient | SYN-110, SYN-102, SYN-111, SYN-099, SYN-113 | - | Pass |
| H3-39 | en | abstain / - | insufficient | SYN-104, SYN-108, SYN-105, SYN-107, SYN-102 | - | Pass |
| H3-40 | en | abstain / - | insufficient | SYN-001, SYN-125, SYN-113, SYN-111, SYN-054 | - | Pass |
