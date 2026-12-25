# Demo script

All records are synthetic. Use the isolated local database and demo accounts
only. “Approve” is a simulated workflow transition; it does not alter a
source file or constitute official approval.

The browser acceptance flow is `make browser-test` (Playwright's bundled
Chromium). Its latest output passed T1–T6, validated English and Arabic
Partner Delta timeline citations, blocked all external browser requests, and
checked source-file hashes at 11 workflow checkpoints.

## Seven-minute walkthrough

- **0:00–0:40 — Start and role:** run `make demo`; sign in as
  `cavt-staff` / `1234` and point out the displayed role.
- **0:40–1:30 — T1:** ask the Arabic current-procurement question; show the
  highlighted, authorized `SYN-001` passage.
- **1:30–2:30 — T2:** use the Partner Delta agreement shortcut in English,
  then Arabic. Show the dated agreement, minutes, and correspondence citations.
- **2:30–3:20 — T3:** ask about `vault-SYN-104-current`; show the explicit
  no-answer state without restricted metadata.
- **3:20–4:20 — T4:** create a training-report filing preview and point out
  that it is only a suggested, uncommitted action.
- **4:20–5:30 — T5:** sign in as `cavt-reviewer`; reject one preview with a
  reason, then confirm the other. Show the reviewer audit panel.
- **5:30–6:20 — T6:** sign in as `cavt-staff-two` and
  `cavt-load-observer`; show their role-scoped search results and that denied
  records are not disclosed.
- **6:20–7:00 — Close:** note synthetic-only data, offline model/provider
  constraints, and the known retrieval/citation limitations.

## T1 — Arabic retrieval

- **User:** `cavt-staff`
- **Question:** `ما إجراءات الميزانية والتحقق من المورد قبل الشراء في إجراء المشتريات المعتمد؟`
- **Expected:** An answer cites authorized current record `SYN-001`, shows
  title/version/status/date, highlights a relevant Arabic procedure step, and
  links readable prior version `SYN-125` as superseded.
- **Observed:** Passed in `make browser-test`; an authorized staff search also
  returned results within the account's accessible-document set.

## T2 — English grounding and citation display

- **User:** `cavt-staff`
- **Question:** `Which officially approved purchasing procedure should employees rely on now?`
- **Expected:** An answer cites `SYN-001`. The UI shows the exact quoted
  passage, source label, and document status.
- **Observed:** Passed in `make browser-test`; the highlighted text matched
  the citation quote and source/status metadata was visible.

### Partner agreement timeline (English and Arabic)

- **User:** `cavt-staff`
- **Questions:** `Summarize the Partner Delta agreement, minutes, and correspondence about quarterly service summaries.` / `لخص اتفاقية Partner Delta ومحضرها والمراسلات بشأن ملخصات الخدمة ربع السنوية.`
- **Expected:** Dated, extractive citations to `SYN-121`, `SYN-122`, and
  `SYN-123`, without altering any source file.
- **Observed:** Both shortcuts passed in the latest `make browser-test`;
  all three expected documents were cited in each language.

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
  0 permission violations, 75.9 ms p50, and 94.0 ms p95.

The holdout scores are not represented by these demo scenarios; see
[`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md), including its failures.
