# Roadmap

| Stage | Status | Exit criteria |
|---|---|---|
| 1–3 source audit, event ingestion, metric contract | Historical pilot | Reconcile all lanes, completeness and deduplication |
| 4 dashboard MVP | Public dark dashboard with PR charts and history | Live collection verified, coverage displayed |
| 5 PR inventory and mechanism scaling | Initial selected set complete | Refresh discovery, record overlap and evidence |
| 6 actual PR code | Selected benchmarks complete | Remaining integration and conflict resolution |
| 7 Lean validation | Selected real-toolchain and mock experiments complete | Larger realistic staging, full checker, cache transfer, worker slicing |
| 8 combined worker benchmarking | 8.3 validated; 8.4–8.5 initial matrix complete; 8.5.1 fixture defect identified; corrected repeat validated; 8.6 four-arm serial pipeline validated; 8.7 isolated runner scaling validated; 8.8 completed; receipt-only fastest in all three selected blocks | Same revisions, equivalent verdicts, representative workload, paired resource measurements |
| 9 continuous monitoring | Implemented; first 7-day collection and deployment successful, partial coverage | Bounded read-only collection, incremental updates, published coverage |
| 10 maintainer reports | Maintainer evaluation published; descriptive operational comparison implemented; causal impact unestablished | Reproducible evidence, uncertainty, measured operational impact |

Priorities: ingest existing benchmark reports, evaluate combined receipt improvements in worker context, quantify reuse frequency, measure real cache restoration, adapt fetch slicing without changing routing, and assess throughput by accepted proof revision and publication. Avoid treating historical observations as comprehensive or summing isolated savings.

Next: complete merged infrastructure comparison; monitor operational coverage; Phase 12 discovery and Phase 13 benchmark automation. See [maintainer evaluation](MAINTAINER-EVALUATION.md). See [fixture diagnosis](PHASE8-FIXTURE-DIAGNOSIS.md) and [telemetry scope](PHASE9.md).

## Merged infrastructure extension

Fifteen verified merged candidates in benchmarks/merged-infra.json. First three exact parent/merge component tests configured; remaining twelve require dedicated fixtures and verified first-parent pins. Separate local measurements from hosted operational trends. See docs/MERGED-INFRA.md.

Group A: original CI suites 331403 and 405176 configured; remaining CI critical path analysis pending. All 15 merge first-parent pins recorded. First three merged-component tests completed.

Phase 11 expansion: exact component fixtures for 331051, 336571, 299200 and 342327 configured. CI suite jobs ongoing. Remaining six candidates need dedicated tests (411750, 332531, 338047, 411314, 224814, 344302).

## Maintainer priorities

Phase 12 local landing resilience; Phase 13 checked-state recovery; Phase 14 batch scheduling replay (configured, results pending). See [batch scheduling](BATCH-SCHEDULING.md). Next: Git reads per merged PR and dashboard contextualization.

## Phase 15: single publisher

Done: recovery tests with real process kills (15.7), calibration on two historical runs, local multi-client Git benchmark, load and saturation tests (15.8), independent review (15.9), [maintainer report](SINGLE-PUBLISHER-REPORT.md) and [dashboard page](https://skopf87.github.io/LTS-Performance-Observatory/publisher.html) (15.10). Open: how long upstream needs to plan groups of more than 9 batches, and a pilot, which only the maintainer can run.
