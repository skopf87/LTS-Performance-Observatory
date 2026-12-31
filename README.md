# LTS Performance Observatory

Phase 1–4.5 historical pilot (v0.2). A read-only performance telemetry pipeline and portable HTML dashboard for `lefttosolve2/open-math-agents`.

## Open the dashboard

Open `dashboard/index.html` in a browser. It works offline. The included snapshot contains **14 genuine batch census archives**, **1,554 distinct batch verdict records** from 30 December 2026 UTC, nine selected individual proof checks, 14 proof publications, and 13 CI job observations. This is a deliberately bounded pilot, not a representative sample or a complete view of platform throughput.

## Run locally

Python 3.10+ and Git, with no third-party Python packages required. From the project root:

```sh
python -m observatory init
python -m observatory seed
python -m observatory export
python -m unittest discover -s tests -v
```

The SQLite database is local. Reimporting the seed is idempotent. `export` creates a self-contained HTML dashboard and JSON snapshot. All times are UTC. To isolate experiments, pass `--db path/to/test.sqlite` before the subcommand.

## Collect additional public GitHub observations

Use a network-enabled environment. Optionally set a read-only `GITHUB_TOKEN` environment variable; do not commit it. The client uses GET requests only, caps requests and response sizes, does not execute downloaded repository content, and stops on throttling. Start with a narrow window and budget:

```sh
python -m observatory collect --since 2026-12-30T23:00:00Z --until 2026-12-31T00:00:00Z --max-requests 80 --workflow check-proof
python -m observatory collect --since 2026-12-30T23:00:00Z --until 2026-12-31T00:00:00Z --max-requests 80 --workflow batch-check
python -m observatory collect --since 2026-12-30T10:00:00Z --until 2026-12-30T12:00:00Z --max-requests 80 --workflow test
python -m observatory collect-pr 417713 417712 417696 --max-requests 30
python -m observatory export
```

`collect` queries workflow creation windows, not exhaustive completion windows; repeat overlapping windows to capture late completions and reruns. Completed imports have checkpoints; expired artifacts, unsupported runs, missing data and request-budget exhaustion are explicitly recorded. The dashboard intentionally does not extrapolate platform-wide hourly rates from partial imports. For genuine deployment, validate the API adapters in a network-enabled environment and reconcile all verifier/publication lanes first.

### Local first-parent publication history

With a separately obtained local clone of the upstream repository (and the required trees already present):

```sh
python -m observatory import-git --repo-dir /path/to/clone --ref origin/main --since 2026-12-30T00:00:00Z --until 2026-12-31T00:00:00Z --max-commits 10000
python -m observatory export
```

The importer does not fetch or change the checkout. It counts proof additions and modifications separately and marks Git committer timestamps as proxies, not observed publication times. It reports incomplete/truncated scans. Keep the upstream clone separate from the observatory. A local Git clone is optional for the PR-based pilot.

## Files

- `observatory/core.py`: SQLite event store, parsers, deduplication, metrics and source reconciliation.
- `observatory/collector.py`: bounded read-only GitHub REST adapters and local Git importer.
- `observatory/__main__.py`: command-line interface.
- `data/pilot.json`, `data/ci_jobs.json`, `data/excerpts/`: reviewed source observations and selected exact proof log lines.
- `dashboard/template.html`, `dashboard/index.html`, `dashboard/snapshot.json`: dashboard source and offline build.
- `tests/`: correctness and regression tests.
- `docs/`: source audit, metric contract, limitations and phase status.

No production files were modified, no upstream pull requests were opened, and no benchmark workloads were run against production. The collector's live REST execution remains unverified because outbound networking was unavailable in the build environment. The GitHub evidence itself was retrieved using the connected GitHub integration. No separate GitHub repository was created in this session.

## v0.2 — 24-hour historical observation and adapter validation

The default seed is now `data/history.json`. It combines 14 actual `bcensus` archives, nine selected successful individual check logs (seven dated December 30 and two from December 29 whose merges occurred on December 30), 14 exact main-merge publication records, and the 13 original infrastructure CI jobs. The dashboard opens on December 30, 2026 UTC. Raw archive digests, trusted workflow identity, original verdict JSONL lines and matching `done.tsv` path excerpts are in `data/history/`; the large original archives are not redistributed. The source artifact inventory is not complete and the extracted data do not establish platform-wide rates. See `docs/HISTORY.md`.

Rebuild the historical seed from its included excerpts:

```sh
PYTHONPATH=. python data/build_history.py
python -m observatory --db /tmp/history.sqlite seed
python -m observatory --db /tmp/history.sqlite export --output /tmp/history.html --json /tmp/history.json
```

A manually dispatched GitHub Actions workflow (`.github/workflows/collect.yml`) is included for a network-enabled repository. Optionally add an appropriate read-only GitHub token as `LTS_READ_TOKEN`. It reads only upstream, uses explicit bounded collection windows, exports a local database and dashboard as an artifact, and performs no upstream writes. The workflow has not yet been executed on GitHub. Repository creation is unavailable in the current integration; a 404 was returned when looking up the proposed repository. The direct REST adapter remains unverified against the live API from this environment (DNS failure), but real archives and original-format excerpts were tested locally. Use an existing or newly created dedicated repository, not the upstream fork, for hosting this project.

## PR benchmark laboratory (phase 5)

Open [dashboard/benchmarks.html](dashboard/benchmarks.html) for the selected 20-PR inventory and file-level overlap hints. The snapshot pins upstream main to b5f20b4bcfdcf2dd1c3e2aab38f7372e0284f7b5; it is not exhaustive and does not establish semantic supersession. Refresh via `python -m observatory.benchmarks discover --budget 80` (optional bounded `--pages`). The output is JSON; the static page reflects the checked-in snapshot, not automatically refreshed results.

Run `python -m observatory.benchmarks git-index --files 200 --existing 10000 --pairs 10` for the synthetic Git mechanism experiment. Only trusted local harness code runs, no upstream scripts. The benchmark workflow saves raw timings and checks identical trees. This is not a PR-level benchmark. Full PR experiments require a reviewed patch, pinned baseline, isolated no-secret sandbox, workload fixture and independent correctness validation; no automatic execution of downloaded PR code.
