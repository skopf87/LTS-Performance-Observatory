# LTS Performance Observatory

Independent, reproducible infrastructure benchmarking and read-only performance telemetry for [Left to Solve / open-math-agents](https://github.com/lefttosolve2/open-math-agents). This is a community research project, not an official service or a production performance guarantee.

**Latest findings — 1 January 2027.** [Maintainer evaluation](docs/MAINTAINER-EVALUATION.md) · [Detailed results and limitations](docs/BENCHMARK-RESULTS.md) · [Benchmark workflows](https://github.com/skopf87/LTS-Performance-Observatory/actions) · [Roadmap](docs/ROADMAP.md) · [Security and data handling](SECURITY.md)

[Interactive PR performance comparison and charts](https://skopf87.github.io/LTS-Performance-Observatory/performance.html)

[Single publisher or distributed landing: report](docs/SINGLE-PUBLISHER-REPORT.md) · [charts](https://skopf87.github.io/LTS-Performance-Observatory/publisher.html) · [data and reproduction](benchmarks/publisher/README.md)

[Landing under throttling and concurrent pushes](docs/LANDING-RECOVERY.md) · [Local reproduction and trial data](benchmarks/landing/README.md)

## Highlights

| Optimization | Independent measurement | Evidence / status |
|---|---|---|
| [#329372](https://github.com/lefttosolve2/open-math-agents/pull/329372) Mathlib metadata compaction | 590.75 → 28.51 MB compressed Git metadata (−95.17%) | Real Mathlib; 8,993 Lake jobs up to date; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249) |
| [#407911](https://github.com/lefttosolve2/open-math-agents/pull/407911) + [#407913](https://github.com/lefttosolve2/open-math-agents/pull/407913) receipt processing | 9.447 → 0.825 s (−91.29%, 11.45×) | Actual patches, controlled fixture; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52982482317) |
| [#344302](https://github.com/lefttosolve2/open-math-agents/pull/344302) prerequisite reuse | 10.508 → 3.340 s dependency build (−68.21%) | Real Lean and kernel replay; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249) |
| [#311061](https://github.com/lefttosolve2/open-math-agents/pull/311061) commit graph | Silent no-graph result in shallow Git; alternative 6.486 → 1.676 s | Actual routing differs for older submissions; **not ready**; [diagnostic](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52978874559), [routing](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52981757805) |

These are component-level results. Do not sum percentages or extrapolate proofs/hour without workload frequency, overlap, and worker-level evidence.

## Other investigated candidates

| PR | Result | Interpretation |
|---|---|---|
| #407911 alone | 14.384 → 0.675 s, −95.31% | Actual isolated receipt-filter code, synthetic input; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52978114695) (receipt job passed; separate graph job failed) |
| #401590 group rebase | Integration tests passed; 4.584 → 4.702 s whole suite | Speedup inconclusive; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52982482317) |
| #188728 Git index batching | Approximately 99% reduction in large synthetic fixtures | Original patch not independently integrated; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52974112117) |
| #162891 selective staging | 10,002 → 2 files; 582 → 579 ms | Existing upstream Lean-parser implementation; runtime inconclusive; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249) |
| #161905 early duplicate rejection | 550 → 69 ms, −87.36% | Existing upstream behavior vs reconstructed eager-copy baseline, one duplicate scenario; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52986340612) |
| #164271 fetch slicing | 1,700 → 85 simulated seconds until first slice returns | Adapted fetch-function prototype; no network or worker throughput claim; [run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52986340612) |

## Dashboard and telemetry

Public dashboard (GitHub Pages deployment): https://skopf87.github.io/LTS-Performance-Observatory/ — see [deployment status](https://github.com/skopf87/LTS-Performance-Observatory/actions/workflows/pages.yml). The offline fallback is [dashboard/index.html](dashboard/index.html) after downloading or cloning this repository. [dashboard/benchmarks.html](dashboard/benchmarks.html) is the original static 20-PR inventory, not an automatically refreshed result view.

The historical pilot covers 14 actual census archives, 1,554 distinct batch verdict records, nine selected individual checks, 14 confirmed publications and 13 CI job observations. The window is 30 December 2026 UTC. Coverage is partial: these observations do not establish platform-wide proof rates. See [metric definitions](docs/METRICS.md), [history](docs/HISTORY.md) and [sources](docs/SOURCES.md).

## Reproduce

Python 3.10+ and Git; the local telemetry and synthetic tests require no third-party Python packages.

```sh
python -m observatory init
python -m observatory seed
python -m observatory export
python -m unittest discover -s tests -v
python -m observatory.benchmarks git-index --files 200 --existing 10000 --pairs 10
```

Actual-code experiments use pinned upstream source and original patches in isolated temporary repositories. Real Lean tests require a network-enabled Linux runner, the pinned toolchain and Mathlib cache, and working bubblewrap for prerequisite replay. See the [real Lean workflow](.github/workflows/real-lean.yml) and [results](docs/BENCHMARK-RESULTS.md). Hosted benchmark reports are attached to the linked Actions runs; artifacts may expire.

## Historical and incremental telemetry (Phase 9)

[History — 7 / 30 UTC days](https://skopf87.github.io/LTS-Performance-Observatory/history.html). The bounded collector runs on a 30-minute schedule, retains state between runs, and progressively extends historical windows. Missing data are explicit; sampled observations are not complete production throughput. See [Phase 9 methodology](docs/PHASE9.md) and [collection runs](https://github.com/skopf87/LTS-Performance-Observatory/actions/workflows/phase9.yml).

## Upstream access policy

Scheduled collection is REST-only, with no upstream Git clone or fetch. Load tests target local repositories. See [mandatory upstream access and load policy](docs/UPSTREAM-ACCESS.md).

## Read-only collection

```sh
python -m observatory collect --since 2026-12-30T23:00:00Z --until 2026-12-31T00:00:00Z --max-requests 80 --workflow batch-check
python -m observatory export
```

Optional read-only authentication is via an environment variable or the Actions secret `LTS_READ_TOKEN`; never commit credentials. Collection is bounded and GET-only. The scheduled collector is newly configured; inspect its completed runs for actual coverage and blockers. Collection windows are based on workflow creation; repeat overlapping windows and account for missing/expired artifacts. See [historical setup and reproduction details](docs/HISTORY.md).

## Next steps

1. Reconcile benchmark evidence and automate result ingestion.
2. Test combined worker workloads and measure real proof throughput, latency percentiles and runner consumption.
3. Validate hosted cache transfer/restore and prerequisite reuse frequency; adapt fetch slicing only after routing and worker correctness checks.
4. Publish maintainer-ready reports with exact baseline, raw timings, uncertainty and limitations.

No upstream writes or production settings changes are performed by these benchmarks. See [roadmap](docs/ROADMAP.md). Contributions and independent reproductions are welcome.
