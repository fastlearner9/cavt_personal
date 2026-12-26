# Live demo script (4 minutes 30 seconds)

Tested against the Docker app on 2026-12-26 with the synthetic corpus,
extractive mode, and Gemini disabled. English use cases 1–3 returned useful
answers. The follow-up question returned one item but omitted the due date and
uncertainty flag, so that use case is partial. Arabic responses contained
English source text and failed the answer-language requirement; do not present
them as successful bilingual answers.

| Time | Action | Observed result |
|---|---|---|
| 0:00–0:25 | Introduce CAVT as a read-only assistant over DIWAN and shared-folder samples. | The app reported ready in extractive mode. The corpus has 125 synthetic documents across both sources. |
| 0:25–1:15 | Ask in English: “Find the latest approved procurement procedure.” | Answer cited `SYN-001` as the latest approved version 3 and included superseded `SYN-125` as prior history. |
| 1:15–2:05 | Ask in English: “What was agreed with Partner Delta?” | Answer cited the agreement `SYN-121`, meeting minutes `SYN-122`, and correspondence `SYN-123`. |
| 2:05–2:45 | Ask in English: “Where should this training report be filed?” | Answer cited guide `SYN-118` and gave `/Demo/Training/Reports`, category Training, Programs department, Records lead owner, and `training-report` tag. This was a search answer; no filing action was made. |
| 2:45–3:30 | Ask in English: “Which correspondence items need follow-up?” | One result (`SYN-012`) said a reply was required. The answer omitted its due date and uncertainty flag, so describe this as partial. |
| 3:30–4:30 | State bilingual and OCR limitations. | The four Arabic requests were tested and failed language matching: three returned English or mixed English/Arabic, and the follow-up response included “No reply document has been linked.” in English. Do not claim the Arabic answer flow passed. |

The eight live response answer strings are included in the run report. Keep all
demonstrations on the synthetic corpus and do not imply that English success
establishes Arabic parity.
