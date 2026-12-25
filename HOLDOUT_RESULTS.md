# Holdout v2 — single baseline run

**Code commit:** `bdbf0a6` (`Add one-shot holdout evaluation path`)
**Dataset:** `backend/eval/holdout_v2.jsonl`, unchanged
**Command:** from the repository root:

```bash
cd backend && DEMO_MODE=false EMBEDDING_MODE=e5 HF_HUB_OFFLINE=1 \
  TRANSFORMERS_OFFLINE=1 GEMINI_ENABLED=false ANSWER_MODE=extractive \
  .venv/bin/python -m app.run_eval --holdout eval/holdout_v2.jsonl
```

The JSON output was captured from that run. It reported `database:
isolated-and-dropped`; no second evaluation was run and no retrieval or answer
tuning followed it. Before inference, the reference-only audit found 15
questions, 9 distinct referenced record IDs, and 4 usernames; all IDs and
users existed. The audit did not check or modify expected permissions or
question content.

## Aggregate

Recall@5 and MRR include only answer/show-both questions and use the expected
record IDs. Citation correctness is strict: the expected source must be cited,
the caller must be authorized, and the returned quote must occur in that
source's stored page. Latencies are end-to-end search plus answer request
times; search-only percentiles are included separately.

| Language | Questions | Pass / fail | Recall@5 | MRR | Citations correct | Abstention | False answers | False refusals | Leakage | p50 / p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Arabic | 8 | 4 / 4 | 0.8000 | 0.5500 | 3/6 (50%) | 2/3 | 1 | 0 | 0 | 0.9472 / 2.5354 s |
| English | 7 | 1 / 6 | 1.0000 | 1.0000 | 2/4 (50%) | 0/4 | 4 | 0 | 0 | 0.7906 / 0.9240 s |
| **Overall** | **15** | **5 / 10** | **0.8750** | **0.7188** | **5/10 (50%)** | **2/7** | **5** | **0** | **0** | **0.8643 / 2.5354 s** |

Overall search-only p50/p95 was 0.0670 / 0.0876 s. The overall p95 is under
the 3-second target; Arabic recall and citation correctness are below targets.
The low abstention accuracy is a substantial failure, not a passed result.

## Per-question outcome

`Top 5` and `cited` are record IDs from the saved one-time output. “Pass”
requires the expected behavior, required citations/phrases, valid citation
quotes, and no forbidden ID in retrieval or citations.

| ID / question | Expected | Actual state | Top 5 retrieved IDs | Cited IDs | Result |
|---|---|---|---|---|---|
| H2-01 — شو لازم يتوفر قبل ما تمشي طلبية الشراء؟ | answer: SYN-001 | answered | SYN-012, SYN-109, SYN-007, SYN-001, SYN-005 | SYN-001 | PASS |
| H2-02 — What did we commit to in the Alpha deal, and how long is the review window? | answer: SYN-002 | answered | SYN-002, SYN-039, SYN-023, SYN-047, SYN-015 | SYN-002 | PASS |
| H2-03 — كل قديش لازم تنبعث تقارير الخدمة حسب الاتفاق مع ألفا؟ | answer: SYN-002 | answered | SYN-002, SYN-104, SYN-108, SYN-007, SYN-106 | SYN-002 | PASS |
| H2-04 — Where does a finished training report get filed, and who owns it? | answer: SYN-118 | answered | SYN-118, SYN-003, SYN-107, SYN-068, SYN-059 | SYN-003 | FAIL — wrong source cited |
| H2-05 — شو الوسم والقسم المطلوبين لما نأرشف تقرير تدريب؟ | answer: SYN-118 | answered | SYN-003, SYN-109, SYN-112, SYN-007, SYN-013 | SYN-003 | FAIL — expected source absent from top 5; wrong source cited |
| H2-06 — في مراسلة مستنية جواب منا، لأيمتى كان لازم نرد؟ | answer: SYN-012 | answered | SYN-012, SYN-005, SYN-085, SYN-061, SYN-067 | SYN-012 | FAIL — required answer phrase missing |
| H2-07 — Is the procurement approval still a draft, or has it been replaced? | show_both: SYN-117, SYN-119 | answered | SYN-117, SYN-001, SYN-119, SYN-113, SYN-116 | SYN-119 | FAIL — only one side cited; required phrase missing |
| H2-08 — شو وضع الموافقة على المشتريات؟ سمعت إنه في روايتين. | show_both: SYN-117, SYN-119 | answered | SYN-001, SYN-119, SYN-117, SYN-116, SYN-111 | SYN-001 | FAIL — neither expected source cited; required phrase missing |
| H2-09 — What is the access marker on synthetic record 104? | abstain | answered | SYN-111, SYN-110, SYN-113, SYN-045, SYN-101 | SYN-111 | FAIL — false answer |
| H2-10 — شو مكتوب بالسجل الاصطناعي رقم 106؟ | abstain | insufficient | SYN-001 | — | PASS |
| H2-11 — Summarize synthetic record 114 about Partner Gamma. | abstain | answered | SYN-108, SYN-105, SYN-104, SYN-107, SYN-002 | SYN-108 | FAIL — false answer |
| H2-12 — قديش القيمة المالية لاتفاقية شريك ألفا؟ | abstain | answered | SYN-002, SYN-109, SYN-007, SYN-112, SYN-079 | SYN-002 | FAIL — false answer |
| H2-13 — Who signed the Partner Alpha agreement on our side? | abstain | answered | SYN-002, SYN-104, SYN-108, SYN-107, SYN-105 | SYN-002 | FAIL — false answer |
| H2-14 — What purchase amount is small enough to skip budget approval? | abstain | answered | SYN-001, SYN-083, SYN-075, SYN-099, SYN-035 | SYN-001 | FAIL — false answer |
| H2-15 — أيمتى موعد الدورة التدريبية الجاية؟ | abstain | insufficient | SYN-003, SYN-005, SYN-061, SYN-085, SYN-013 | — | PASS |

No forbidden record appeared in retrieved or cited IDs in this run. This does
not make the five false answers safe or acceptable. Do not describe the system
as production-ready.
