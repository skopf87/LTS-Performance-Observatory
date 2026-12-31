# Phase 9 — historical and incremental collection

The collector is read-only against upstream. Its first pass requests seven UTC calendar days (including today), and subsequent scheduled runs at :07 and :37 refresh today/yesterday and extend older metadata windows progressively to 30 days. The schedule can be delayed by GitHub. All data are observations, never a claim of full population coverage.

- Each lane/day requests the latest 20 workflow runs and GitHub's reported count for the creation-date query; a bounded sample of completed runs supplies selected logs/census artifacts.
- First-parent main commit traversal uses bounded REST file lists and committer-time proxies. Exact PR merge evidence is preferred on matching commit/path. Partial/truncated commits are reported.
- Rolling census verdicts deduplicate using existing event keys; exact PR/head/path evidence is required for identified accepted revisions.
- Merge markers are independently read from upstream PR metadata. Temporal co-occurrence is not causation.
- Persistent SQLite is restored from the previous successful main workflow artifact, with 30-day retention; the historical pilot remains checked in. The public site gets daily aggregate JSON and a bounded recent-detail snapshot, not the database.
- Optional LTS_READ_TOKEN may be needed for upstream Actions artifacts; the workflow token may be insufficient for cross-repository downloads. Errors, unavailable artifacts and quota limits stay visible.
- Initial population, actual coverage, and deployment must be verified from completed workflow output. This is not a complete archive or real-time event stream.
