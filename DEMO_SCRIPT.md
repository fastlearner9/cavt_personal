# CAVT demo script — under five minutes

**Snapshot:** 2026-12-26 · synthetic data only · measured application commit `4b131bd`

Use the already-running local app or start it with `make demo`. The current
verified mode is extractive. If Gemini is unavailable, keep Gemini disabled and
show the extractive answer with its source quote and citation. Do not claim the
fallback is generated-mode validation.

| Time | Action |
|---|---|
| 0:00–0:30 | State that every record is synthetic and there are no live connectors. Sign in as a demo user; do not show passwords or environment values. |
| 0:30–1:15 | Ask in English where completed training reports should be filed. Show the answer and SYN-118 citation. |
| 1:15–2:00 | Ask for the Partner Delta agreement, minutes, and correspondence summary in English. Show the three dated source citations. |
| 2:00–2:40 | Open the Arabic follow-up list. Point out localized status labels and the “original title” marker for English-only subjects. |
| 2:40–3:30 | Ask the restricted SYN-104 question as reviewer, then as staff. Show the authorized citation, then the no-answer result with no restricted details. |
| 3:30–4:10 | Ask an unanswerable insurance-number question. Show abstention and empty citations. |
| 4:10–4:40 | If Gemini is down, leave the configured extractive path active and repeat the training-report question. Close by stating that generated mode and blind evaluation were not verified. |

Do not use Arabic UC1/UC2/UC3 as successful demo claims in this snapshot; the
live extractive run did not meet those cases. Do not claim production readiness
or live connector support.
