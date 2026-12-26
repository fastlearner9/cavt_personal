# Limitations and claim boundaries

**Snapshot:** 2026-12-26 · measured application commit `4b131bd`

- The corpus and all live verification documents are synthetic. No live DIWAN
  or shared-folder connector is implemented or used.
- The live environment was extractive. No Gemini API key was configured;
  generated mode was not rerun and has not been blind-tested.
- In the live use cases, English UC1, Arabic UC1, Arabic UC2, and Arabic UC3
  did not meet their answer requirements. Do not present the eight-case set as
  passing. The Arabic follow-up list did pass with localized labels and
  original-title markers.
- The 70-question extractive tune-split baseline had 13 failures, citation
  correctness 31/44, and three false refusals. It observed zero leakage. These
  results do not support a general accuracy or zero-risk claim.
- The live three-user run covers 30 requests per route on one local instance;
  it is not a production capacity guarantee. Generated-mode latency was not
  measured.
- The cause of historical 12–17 second Gemini responses is not established.
  The code has a six-second 10-RPM pacing interval and one possible retry on a
  5xx response. The extra completion request is absent; there is no current
  generated run to distinguish provider latency from retry delay.
- Monthly operating cost is unknown. Provider spend was zero during this
  extractive run; hosting, power, storage, support, and backup costs were not
  measured.
- Backup and restore, sustained load, recovery targets, and production network
  behavior have not been tested.
- One OCR test is skipped because Surya OCR is unavailable. Skipped is not
  passed.
- No institutional approval or live-data authorization is recorded.

Do not claim production readiness, live connector integration, generated-mode
quality, blind-set performance, zero hallucinations, complete Arabic coverage,
or measured monthly operating cost.
