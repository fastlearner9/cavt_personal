# Limitations

- The holdout v2 one-time result is **5/15 questions passed**. It measured
  recall@5 0.875 overall (Arabic 0.8, English 1.0), strict citations 5/10,
  abstention 2/7, five false answers, and zero forbidden-ID leakage. See
  [`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md). The holdout was not tuned or
  rerun.
- The holdout citation misses include a superseded source cited for H2-04,
  failure to retrieve the expected source for H2-05, and neither side of the
  contradiction fully cited in H2-07/H2-08. Five expected abstentions returned
  answers. These are known functional failures.
- The prior Phase C tuning result recorded at `e0b2657` was 26/27 citations,
  recall@5 1.0, abstention 2/2, leakage 0, and contradictions 2/2. It is a
  tuning result, not a substitute for the worse independent holdout result.
- The legacy 60-question manifest fails its audit and is not the active
  evaluation dataset. It has known permission, category, language, and scan
  evidence inconsistencies; expected answers were not changed.
- There are no live DIWAN or shared-folder connectors. The current UI is
  plain HTML/CSS/JavaScript, not the React/Vite/TypeScript proposal in the
  brief.
- E5 inference is local ONNX CPU. The model repository revision is not pinned
  in code. The cross-encoder revision is pinned; both require local cached
  model files for offline startup.
- The 120-row corpus is measured with exact vector ordering and no approximate
  vector index. Larger corpora and higher concurrency have not been tested.
- The corrected eight-page Tesseract benchmark measured CER 34.88% on six
  clean pages and 0% on two low-quality pages. The low-quality result is based
  on only two simple synthetic lines; clean pages 1 and 3 produced empty OCR
  output. The old 43.41%/44.00% result used the previous shaping and output
  reversal, so it is not directly comparable.
- Surya is not installed; its test is skipped, not passed.
- Docker startup, service restart, and reboot recovery have not been verified
  in an environment with Docker daemon permissions. A physically disconnected
  network startup has also not been demonstrated. Playwright blocked external
  browser requests in the test run.
- No organizer approval for the fictional guide or use of demo data, final
  slide deck, submission receipt, or judge-access check is recorded.

This is not production-ready. Keep synthetic data only until institutional
approval and the unresolved security, quality, and operations checks are
closed.
