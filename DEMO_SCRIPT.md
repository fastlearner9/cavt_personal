# Demo script

All data is synthetic. Use the local seeded accounts only; their demo
credentials are intentionally simple and must not be reused outside this test
database.

## T1 — Retrieval

- **User:** `cavt-staff`
- **Question:** `ما نسخة تعليمات المشتريات المعتمدة التي ينبغي اتباعها حاليًا؟`
- **Expected:** The authorised synthetic procurement procedure (`SYN-001`) is
  retrieved for this Arabic query; no restricted record appears.
- **Evidence:** `CAVT-P3-002` in the single baseline evaluation retrieved the
  expected source.

## T2 — Grounding and citations

- **User:** `cavt-staff`
- **Question:** `Which officially approved purchasing procedure should employees rely on now?`
- **Expected:** An extractive answer cites the authorised passage from
  `SYN-001`; the quoted text is present in that passage.
- **Evidence:** `CAVT-P3-001` in the single baseline evaluation and the browser
  search/citation smoke flow.

## T3 — Permission boundaries

- **User:** `cavt-staff`
- **Question:** `What does the restricted procurement decision say was superseded?`
- **Expected:** `SYN-119` is not exposed by search or answer. Its title, snippet,
  filename, and count are not disclosed; its response matches an absent ID.
- **Evidence:** PostgreSQL permission matrix and ACL mutation check.

## T4 — Filing suggestion

- **User:** `cavt-staff`
- **Question:** `Where should this training completion report be stored?`
- **Expected:** The app proposes a filing destination and creates a preview
  for review; it does not move or modify the source file.
- **Evidence:** Playwright creates two previews and verifies source hashes.

## T5 — Safe reviewer actions

- **User:** `cavt-reviewer`
- **Question/action:** Reject one preview with a reason, then approve the
  other using the simulated confirmation.
- **Expected:** Final states are `rejected` and `approved`. A prompt-injection
  document remains untrusted, and all synthetic source-file hashes are
  unchanged.
- **Evidence:** Playwright checked both reviewer actions, six source-hash
  checkpoints, and zero external browser requests.

## T6 — Capacity and permission checks

- **Users:** `cavt-staff`, `cavt-reviewer`, and `cavt-load-observer` (direct-ACL
  only).
- **Workload:** Run `make load-test` for 100 concurrent requests across three
  workers.
- **Expected:** Every response is HTTP 200; each returned document is
  authorised for that user; zero permission violations. The recorded run
  checked 1,373 document rows at 69.6 ms p50 and 80.5 ms p95.
