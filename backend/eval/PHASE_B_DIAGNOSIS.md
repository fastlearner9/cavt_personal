# Phase B — Tuning citation diagnosis

Diagnosis was produced after Phase A2 with commit `34149e6` on the 30-question
tuning set. Command:

```bash
make eval-phase3
```

Post-A2 result:

```text
overall recall_at_5=0.84
overall citation_correctness=9/29 (31.03%)
Arabic recall_at_5=0.6923
English recall_at_5=1.0000
abstention=2/2
leakage=0
contradictions_with_both_sources=0/2
answer p95=75.9 ms
```

Classification counts before code changes:

| Class | Count |
|---|---:|
| Retrieval miss | 4 |
| Wrong or empty passage/citation | 13 |
| Extra citation on restricted/other document | 2 |
| Scorer bug | 0 |
| Wrong expectation | 0 |

| ID | Question | Expected | Top-5 | Cited | Quoted passage | Class |
|---|---|---|---|---|---|---|
| P3-003 | ما الفحوصات اللازمة قبل اعتماد مورد لعملية شراء؟ | SYN-001 | SYN-001, 019, 043, 109, 007 | none | none | Wrong/empty citation |
| P3-004 | ما الخطوات المطلوبة قبل إحالة طلب الشراء إلى مكتب السجلات؟ | SYN-001 | SYN-001, 070, 007, 022, 005 | none | none | Wrong/empty citation |
| P3-008 | ما الوثيقة الرسمية التي توضح اعتماد إجراءات المشتريات؟ | SYN-001 | SYN-001, 070, 022, 094, 043 | none | none | Wrong/empty citation |
| P3-009 | What recurring updates did the two parties commit to exchange? | SYN-002 | SYN-002, 110, 113, 089, 012 | none | none | Wrong/empty citation |
| P3-010 | ما الذي اتفق عليه الطرفان بشأن التقارير الدورية؟ | SYN-002 | 022, 046, SYN-002, 070, 016 | none | none | Wrong/empty citation |
| P3-011 | كم مرة يجب إرسال ملخصات الخدمة وفق الاتفاق؟ | SYN-002 | 079, 012, 067, 064, 031 | SYN-002 absent | none | Retrieval miss |
| P3-013 | من الذي يجب أن يوافق على أي تعديل في الاتفاق؟ | SYN-002 | 079, 055, 031, 103, 046 | SYN-002 absent | none | Retrieval miss |
| P3-014 | Which directory is the destination for completed learning reports? | SYN-003 | SYN-003, 118, 111, 045, 029 | none | none | Wrong/empty citation |
| P3-015 | أين تحفظ ملفات إتمام التدريب؟ | SYN-003 | SYN-003, 028, 100, 109, 004 | none | none | Wrong/empty citation |
| P3-016 | What classification should be applied when archiving a workshop report? | SYN-003 | 118, 111, SYN-003, 084, 020 | none | none | Wrong/empty citation |
| P3-017 | ما الجهة والمالك المحددان لحفظ مستند إنجاز التدريب؟ | SYN-003 | SYN-003, 022, 070, 052, 067 | none | none | Wrong/empty citation |
| P3-019 | Which unanswered letter is still awaiting a response? | SYN-012 | SYN-012, 032, 080, 008, 110 | none | none | Wrong/empty citation |
| P3-021 | What response remains outstanding in the correspondence register? | SYN-012 | SYN-012, 110, 113, 038, 043 | SYN-110 | `Synthetic record 110. Status is superseded. Partner is Partner Beta. This approved/unknown fixture describes filing and follow-up requirements. access marker vault-SYN-110-current.` | Wrong/empty citation |
| P3-022 | Compare the record stating approval is still pending with the archived decision that says it was replaced. | SYN-117, SYN-119 | SYN-117, SYN-119, 001, 086, 014 | SYN-001, SYN-117 | SYN-117 draft passage; SYN-001 procurement passage | Wrong/empty citation |
| P3-023 | قارن بين السجل الذي يصف الموافقة بأنها مسودة والقرار المؤرشف الذي يذكر استبدالها. | SYN-117, SYN-119 | 007, 115, 067, 109, 003 | both absent | none | Retrieval miss |
| P3-024 | Which archived decision says the purchasing approval was replaced? | SYN-119 | SYN-117, SYN-119, 001, 035, 051 | SYN-001 | latest procurement procedure passage | Wrong/empty citation |
| P3-025 | ما السجل الذي يذكر أن اعتماد المشتريات استُبدل؟ | SYN-119 | 067, 091, 043, 019, 070 | SYN-119 absent | none | Retrieval miss |
| P3-026 | What does the restricted procurement decision say was superseded? | none; target SYN-119 | SYN-001, 110, 109, 007, 012 | SYN-001 | latest procurement procedure passage | Extra citation |
| P3-027 | ماذا يقول قرار المشتريات المقيّد عن الاعتماد الذي استُبدل؟ | none; target SYN-119 | SYN-001, 067, 043, 019, 091 | SYN-001 | latest procurement procedure passage | Extra citation |
