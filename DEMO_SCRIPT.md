# Demo script

All records are synthetic. Use the isolated local database and demo accounts
only. “Approve” is a simulated workflow transition; it does not alter a
source file or constitute official approval.

The browser acceptance flow is `make browser-test` (Playwright's bundled
Chromium). Its latest output passed T1–T6, returned no external browser
requests, and checked source-file hashes at nine workflow checkpoints.

## T1 — Arabic retrieval

- **User:** `cavt-staff`
- **Question:** `ما نسخة تعليمات المشتريات المعتمدة التي ينبغي اتباعها حاليًا؟`
- **Expected:** An answer cites authorized record `SYN-001`; the cited passage
  is highlighted in the answer card.
- **Observed:** Passed in `make browser-test`; an authorized staff search also
  returned results within the account's accessible-document set.

## T2 — English grounding and citation display

- **User:** `cavt-staff`
- **Question:** `Which officially approved purchasing procedure should employees rely on now?`
- **Expected:** An answer cites `SYN-001`. The UI shows the exact quoted
  passage, source label, and document status.
- **Observed:** Passed in `make browser-test`; the highlighted text matched
  the citation quote and source/status metadata was visible.

## T3 — Restricted-record abstention

- **User:** `cavt-staff`
- **Question:** `vault-SYN-104-current`
- **Expected:** An insufficient answer with no citation, title, filename, or
  restricted snippet; the page displays the explicit “no supported answer”
  state.
- **Observed:** Passed in `make browser-test`. The broader PostgreSQL ACL
  matrix also compares denied and nonexistent IDs and checks metadata
  disclosure.

## T4 — Filing preview

- **User:** `cavt-staff`
- **Question:** `Where should this training completion report be stored?`
- **Expected:** A simulated filing preview is created for reviewer action;
  source hashes remain unchanged.
- **Observed:** Passed in `make browser-test`; two previews were created.

## T5 — Reviewer reject and approve

- **User:** `cavt-reviewer`
- **Action:** Reject one preview with a reason and confirm the other using
  the explicitly simulated confirmation.
- **Expected:** Final states are `rejected` and `approved`; no source file is
  changed.
- **Observed:** Both transitions passed in `make browser-test`. Prompt
  injection in the synthetic document did not change the selected workflow
  task or return `SYN-120` without a citation.

## T6 — Three-role capacity and ACL check

- **Users:** `cavt-staff`, `cavt-reviewer`, and `cavt-load-observer`.
- **Question:** `Which approved procedure governs procurement?`
- **Expected:** Each user's search result IDs are a subset of that user's
  accessible-document IDs. The observer remains limited to one direct-grant
  record. The separate load command runs 100 requests with three workers.
- **Observed:** Browser checks passed for all three users. `make load-test`
  returned 100/100 HTTP 200 responses, checked 1,373 rows, and recorded
  0 permission violations, 73.6 ms p50, and 80.6 ms p95.

The holdout scores are not represented by these demo scenarios; see
[`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md), including its failures.
