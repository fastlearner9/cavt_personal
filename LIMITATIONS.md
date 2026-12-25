# Limitations

- This is a synthetic-data hackathon prototype, not a production-ready system.
- No live DIWAN or shared-folder connector is configured.
- The committed legacy 60-question manifest fails its audit and was not edited:
  four ACL mismatches, 45 expected-record/category mismatches, 23 query
  language mismatches, four cross-language flag mismatches, and two unsupported
  scanned-page cases.
- The separate 30-question tuning baseline after Phase A2 was run once.
  Overall recall@5 was 0.84, with English 1.0 and Arabic 0.6923. After Phase C
  change 2, strict citation correctness was 11/27 (40.74%), and both
  contradictory sources were cited in 1/2 cases.
- Arabic query aliases are still needed by the current hybrid retrieval path.
  On the frozen 30-question tuning set, disabling aliases reduced overall
  recall@5 from 1.0 to 0.84, Arabic recall@5 from 1.0 to 0.6923, citations
  from 26/27 to 22/27, and complete contradiction citations from 2/2 to 1/2.
  Keep the aliases until an alternative passes the same ablation.
- Arabic OCR remains poor on synthetic pages: character error rate was 43.41%
  for clean pages and 44% for low-quality pages. Do not rely on OCR text
  without human verification.
- The 30-question baseline's individual failure causes were not retained at
  the time of its run; later instrumentation was not used to rerun or tune
  that set.
- Surya was not installed or evaluated. Its test is skipped, not passed.
- The 100-request load result covers only three local users, one query shape,
  and one machine.
- Playwright blocked all non-loopback browser requests, but a physically
  disconnected-network startup was not tested.
- Docker Compose syntax is valid, but Docker daemon access is denied in this
  environment, so container startup, restart, and reboot recovery are
  unverified. The user must run `sudo docker compose up --build` where sudo
  access is available.
- The local demo password and synthetic corpus are for isolated testing only.
  Configure private credentials and institutional approval before any real
  document use.
