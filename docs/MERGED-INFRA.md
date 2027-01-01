# Merged infrastructure before/after

15 selected verified merged infrastructure PRs. This is not exhaustive discovery. For the first three, exact merge commit and first parent verified via GitHub commit metadata. Use identical input and paired alternating runs. PR 334482 real local partial Git clone and actual helper, compare fetched bytes and lazy-fetch calls; PR 404741 actual catalogue loop with controlled eligibility, page equivalence; PR 328742 exact query contract, no latency claim. No credentials or upstream writes; no historical submissions executed. Remaining candidates explicitly pending. The 188696 publication PR could not be retrieved via PR endpoint (422 too many files); excluded until verified through another source. Historical operational effects need separate matched coverage.

Next: actual CI test-suite comparisons for 331403 and 405176, then mock API replay and clone/startup experiments. Do not equate synthetic call counts with production elapsed time. All new measurements pending workflow completion.

## First completed results (run 53164763804)

- 334482: 5 → 1 lazy fetches in all five pairs, bytes equal. Paired runtime reduction 17.10%, bootstrap interval −11.01% to 32.36% (inconclusive).
- 404741: 4,000 → 64 first-page eligibility calls, same page results, paired loop runtime reduction 77.50% (controlled fixture).
- 328742: exact removal of changedFiles; no latency measurement.

All 15 first-parent pins now recorded. 224814 has a very large merge file inventory including unrelated changes; exact component attribution requires additional diff validation, not full-tree timing. Group A begins with original 331403 and 405176 suites, two alternating pairs, isolated network namespace and local HTTP mocks. If sandbox or dependencies fail, report blocked rather than run unsandboxed. CI rebalance and discovery relocation require hosted job timing/critical path analysis, not a local microbenchmark.

Phase 11 component expansion: actual physics folder methods with deterministic mocked GraphQL/REST; actual proposal catalogue cache with 60k synthetic records; exact telemetry shell functions with mocked curl; actual fetch command with a local tracking ref lock. Five alternating pairs for timing tests, single controlled call-count/lock contract tests. Narrow components only. Results pending.
