# Hackathon submission checklist

Source reviewed: the available `CAVT_AI_v1.1.pdf`,
`CAVT_Backend_v1.1.pdf`, and `CAVT_Frontend_v1.1.pdf` briefs. No `.pptx`
presentation deck was present in the repository. The briefs say their dates
are illustrative and require confirming the official deadline.

| Required item | Status | Evidence / remaining work |
|---|---|---|
| Runnable source package | **Partial** | Repository contains the source and pinned backend dependencies. There is no tagged/exported release bundle, and Docker startup is not verified here. |
| Presentation slides | **Missing** | No presentation `.pptx` or slide export was available; the PDFs are implementation briefs. |
| Live script with one T1–T6 scenario | **Done** | [`DEMO_SCRIPT.md`](./DEMO_SCRIPT.md) lists passing browser scenarios; `make browser-test` passed all six scenario assertions. |
| Backup demo video using approved data | **Missing** | No recording was produced: the integrated browser remained hidden and the user could not reveal it. Organizer approval for the fictional guide/data is also not recorded. |
| Browser evidence and test log | **Done** | Latest `make browser-test` exercised login, retrieval, citation display, restricted abstention, filing preview, reviewer decisions, three-user ACL-scoped search, RTL/mobile, and source hashes. Output is recorded in [`TEST_REPORT.md`](./TEST_REPORT.md). |
| Setup instructions under 10 commands | **Done** | [`README.md`](./README.md); the documented `make docker-up` command starts the Compose database and app together. |
| One-page architecture and flow | **Done** | [`ARCHITECTURE.md`](./ARCHITECTURE.md). |
| Capacity and cost sheet | **Partial** | [`CAPACITY_AND_COST.md`](./CAPACITY_AND_COST.md) has measured local hardware, corpus size, DB footprint, load percentiles, and backup steps. Monthly infrastructure cost and growth estimates are not available. |
| T1–T6 and evaluation results | **Partial** | Browser scenarios passed; the independent holdout result is 5/15 with 5 false answers and 50% strict citation correctness. Full per-question results are in [`HOLDOUT_RESULTS.md`](./HOLDOUT_RESULTS.md). |
| Sizing, growth, backup, restore, and scale-up limits | **Partial** | Current 120-record footprint and a dump procedure are documented. Growth projections and a successful restore have not been measured. |
| Monthly cost assumptions | **Partial** | Measured hosted API spend was $0 because hosted providers were disabled. Electricity, storage, hosting, support, and licensing costs are unmeasured; no monthly estimate is claimed. |
| Limitations | **Done** | [`LIMITATIONS.md`](./LIMITATIONS.md) records the current holdout, OCR, connector, model pinning, and operations gaps. |
| Six-month roadmap | **Done** | [`ROADMAP.md`](./ROADMAP.md), clearly marked as a proposal. |
| Data and fictional-guide approval | **Missing** | Obtain written institutional/organizer approval before using anything other than synthetic data. |
| Clean deployment, Docker startup, restore, reboot recovery | **Partial** | Isolated migrations and Compose configuration have been tested; daemon startup, reboot recovery, and restore require an authorized Docker host. |
| Offline startup proof | **Partial** | Offline flags, cached model files, and zero external browser requests were checked. A physically disconnected-network startup has not been demonstrated. |
| Submission receipt and judge access | **Missing** | Must be verified by the submission lead after the official deadline and access instructions are confirmed. |
