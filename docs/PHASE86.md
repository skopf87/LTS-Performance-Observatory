# Phase 8.5.2 and 8.6

Corrected matrix: https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53002179068. Two alternating pairs, 96 checks, 72 valid accepted, 24 invalid rejected, zero missing-source fallbacks. Total baseline/reuse seconds: unrelated 192.363/194.997, mixed 233.173/244.253, shared 261.229/228.187. Shared 12.65% reduction; mixed 4.75% slower; unrelated 1.37% slower. No production claim.

Phase 8.6: four arms (baseline, receipt patches only, reuse only, both), two reversed order repetitions, three scenarios, eight Lean checks per arm. Each arm starts with one actual receipt-history/filter fixture batch (2,500 commits, 52,500 receipts, 200 claims) and identical local Git operations, then performs controlled real Lean checks. External claim operations mocked. The two components are composed serially, not the full production pipeline; the receipt-to-proof ratio is arbitrary and must not be extrapolated. Separate timings, store creation included, equivalent receipt hashes, decisions, tree, proof verdicts and axiom audits required. P50/P95 refer only to individual Lean check latency; throughput denominator includes receipt batch. No upstream writes. Automatic dashboard ingestion only for successful trusted runs.

## Completed Phase 8.6

Run https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53022901471: 192 checks, 24 receipt batches, identical decisions and axioms. Baseline / receipt / reuse / both total seconds: unrelated 238.65 / 212.23 / 227.96 / 214.32; mixed 233.10 / 219.08 / 245.15 / 226.49; shared 204.78 / 186.39 / 165.83 / 151.92. Combined reductions 10.20%, 2.83%, 25.82%. Two repetitions, not production.

## Phase 8.7

Fixed four lanes (unrelated, mixed, shared, shared), each 8 checks and one receipt batch, compare baseline and both at max-parallel 1, 2, 4. Each lane uses an independent hosted runner and cache to avoid sharing mutable Lean build trees. Actual overlap, aggregate makespan, harness runner seconds, P50/P95 and accepted fixture throughput measured. 24 lane jobs / 192 checks total. Scheduler gaps and host variance are included in observed makespan; provisioning before first harness start excluded. Not a same-host contention benchmark. No billed-minute claim. Cross-lane correctness fingerprints are compared by matching lane identity across all configurations.
