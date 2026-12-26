# CAVT final stabilization progress

Updated: 2026-12-26 (Asia/Amman)
Application revision measured: `4b131bd`

## Step status

1. **ACL failures — PASS.** The 31 initial failures were authorized records the follow-up route was not eligible to list. The test now checks route eligibility as well as ACLs, retaining restricted-detail checks. Targeted matrix: 576 passed. Final safe suite: 910 passed, 1 skipped, 0 failed.
2. **Integrity audit — PASS.** Fixed IDs, names, and paths found in code are synthetic fixtures or evaluation/demo assertions. No record-specific answer rule was found in runtime answer orchestration. Server date formatting and exact-quote completion are followed by grounded claim validation. Synthetic re-ingestion changed a fact from ten to twelve business days and back; the original source body and hash were restored.
3. **Small answer fixes — BLOCKED for generated mode.** The Gemini prompt now requires a current-procedure requirement and supplied version history. Arabic follow-up labels localize status and mark English-only titles as original titles. Focused tests passed 18/18. Gemini was disabled in the live environment, so the 12–17 second generated response cause and generated answer changes could not be freshly verified. Code has 6-second pacing at 10 RPM, one possible 5xx retry, and no second completion request.
4. **Live verification — FAIL.** All 13 `/api/ask` checks returned HTTP 200. UC2 English, UC3 English, both follow-up lists, ACL cases, unanswerable, prompt-injection, and extractive fallback passed. UC1 English lacked the requirement/history; UC1 Arabic, UC2 Arabic, and UC3 Arabic failed the requested answer behavior. Gemini mode was unavailable. Raw responses are in `submission/live_verification_2026-12-26.jsonl`.
5. **Measurements — PASS, with quality failures recorded.** Safe suite: 910 passed, 1 skipped, 4 warnings. Extractive tune split: 70 questions, 13 failures, 0 observed leakage. Three concurrent users made 30 calls to each route: `/api/search` p95 216.2 ms; `/api/ask` p95 3,684.1 ms; zero errors. Gemini evaluation was not run because step 4 failed, no API key was configured, and quota was unconfirmed.
6. **Submission files — in this commit.** Architecture, capacity/cost, test results, limitations, roadmap, demo script, slide outline, raw output, and measurement JSON are dated and state the observed results only.

## Current evidence

- ACL fix: `393145d`.
- Procedure and Arabic follow-up instruction/output changes: `4b131bd`.
- Raw live verification capture: `431b595`.
- Test and performance measurements: `ea929cf`.
- The live container was in extractive mode. All data was synthetic. No live connectors were used. No holdout file or holdout-reading test was opened or run.

## What remains by hand

Configure the Gemini key privately in the root `.env`; never print or commit it. Confirm at least 50 requests remain for the demo. Rebuild the app in Gemini mode and rerun the live checks, stopping on any 429. First confirm the eight-case behavior and latency fix; only then run the optional 70-question Gemini evaluation. Keep all data synthetic. Do not run any holdout evaluation.

## Judge claims to avoid

Do not claim production readiness, live connectors, successful generated mode, blind-set performance, complete Arabic coverage, zero hallucinations, or a measured monthly operating cost. State that synthetic records were used and that the measured live adapter was extractive.
