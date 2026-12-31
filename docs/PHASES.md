# Phase 1–4 implementation status

| Phase | Result | Remaining gate |
|---|---|---|
| 1 — Source and measurement audit | Audited upstream proof-check and batch-check schemas, publication metadata and CI workflow/job telemetry. Identified gaps and timestamp semantics. | Map all site/remote/direct-push lanes and authoritative coverage inventory. |
| 2 — Collector and storage | Implemented SQLite event store; explicit per-run/attempt, artifact, PR and Git import status; read-only bounded REST adapters; exact head/path linking; local first-parent import. | Live API integration test in network-enabled environment, longer-window reconciliation, artifact and rate-limit monitoring. |
| 3 — Metrics and validation | Implemented distinct proof revisions, checked/accepted/publication counts, replacement detection, latency percentiles, phase sums, data quality and provenance. Local regression suite and pilot reconciliation. | Calibrate coverage, attempt counts, queue depth, true runner consumption, external checker telemetry, and platform-wide throughput. |
| 4 — Dashboard MVP | Offline responsive dashboard with genuine source-linked proof and CI observations, UTC interval filter, latency distributions, phase breakdown, event drill-through and CSV export. | Broader live data, refresh deployment and authoritative hourly denominator before platform rates can be reported. |

## Evidence boundaries

The pilot is three selected accepted-and-merged proof revisions (two added files, one modified/replacement), not a random sample. It cannot estimate a success rate. There is also one infrastructure workflow containing 13 non-skipped jobs; test fixtures never count as proof verification. No CI benchmark comparison is claimed. Phase timings in proof logs are internal checker phases, not full submission-to-publication latency. Summed observed job spans are not billable runner minutes.

## Next implementation work

1. Run the REST collector for narrow overlapping windows with a read-only token; compare imported run IDs and attempt IDs against upstream inventories.
2. Expand batch artifact ingestion and resolve missing exact proof paths from trusted `done.tsv` or verified PR metadata; audit site/remote publication lanes separately.
3. Reconcile publication history against complete first-parent main history and exact SHA/path evidence. Quantify per-hour coverage and missing sources before enabling rates.
4. Add rolling 24-hour and 7-day baselines and genuine coverage-aware queue/worker metrics. Then move to phase 5 (controlled PR benchmark design).

## v0.2 continuation: phases 4.1–4.5

| Step | Result |
|---|---|
| 4.1 Repository | Packaged source, tests, SQLite database, self-contained dashboard and manual collection workflow; remote repository creation blocked (404, no create-repo capability). |
| 4.2 Integration | Connected GitHub retrieval of real original archives/logs succeeded. Archive parser integration passed with original ZIP and reviewed excerpts. Direct REST network integration failed DNS; hosted workflow not run. |
| 4.3 Historical import | 14 rolling census archives, 1,554 distinct batch verdict records across all 24 UTC hours of December 30; 9 selected individual logs, 14 selected publications, 13 CI jobs. Coverage is not exhaustive. |
| 4.4 Reconciliation | Exact PR/head/path joins, 1,016 untyped batch records, 13 earlier-acceptance/publication matches; remote/site lane census still missing. |
| 4.5 Baseline | Observed historical counts and latency distributions published. Complete platform hourly rates remain unavailable. |

See `HISTORY.md` for evidence, definitions and test results. Phase 5 has not started; this release supplies the source-backed preliminary baseline and reproducible foundation.
