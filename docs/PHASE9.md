# Phase 9 — historical and incremental collection

The collector is read-only against upstream. Its first pass requests seven UTC calendar days (including today), and subsequent scheduled runs at :07 and :37 refresh today/yesterday and extend older metadata windows progressively to 30 days. The schedule can be delayed by GitHub. All data are observations, never a claim of full population coverage.

- Each lane/day requests the latest 20 workflow runs and GitHub's reported count for the creation-date query; a bounded sample of completed runs supplies selected logs/census artifacts.
- First-parent main commit traversal uses bounded REST file lists and committer-time proxies. Exact PR merge evidence is preferred on matching commit/path. Partial/truncated commits are reported.
- Rolling census verdicts deduplicate using existing event keys; exact PR/head/path evidence is required for identified accepted revisions.
- Merge markers are independently read from upstream PR metadata. Temporal co-occurrence is not causation.
- Persistent SQLite is restored from the previous successful main workflow artifact, with 30-day expiry as a recovery ceiling and automatic pruning after successful collection; the historical pilot remains checked in. The public site gets daily aggregate JSON and a bounded recent-detail snapshot, not the database.
- Optional LTS_READ_TOKEN may be needed for upstream Actions artifacts; the workflow token may be insufficient for cross-repository downloads. Errors, unavailable artifacts and quota limits stay visible.
- Initial population, actual coverage, and deployment must be verified from completed workflow output. This is not a complete archive or real-time event stream.

## Artifact storage policy

Keep the newest three complete state/public pairs and one latest SQLite state per UTC day for the most recent seven calendar days (overlap deduplicated). The current successful upload pair is mandatory before deletion. Only exact telemetry-state and telemetry-public names belonging to verified main Phase 9 runs are eligible. Phase 8.8's pinned public input (53128407832) is exempt until natural expiry. Benchmark and Pages artifacts are untouched. Cleanup has actions:write only in a separate job; a cleanup failure does not invalidate fresh collected data. Old runs beyond the bounded listing expire naturally. No change to the 30-day observation window or half-hour schedule. At current sizes, conservative bound about 25 MB plus pinned replay input, subject to database growth and successful cleanup.

## Mandatory upstream load policy

See [upstream access policy](UPSTREAM-ACCESS.md). The scheduled collector is REST-only, with an 80/40 request cap, persistent throttle cooldown and in-run listing reuse. No periodic Git transport to upstream.
