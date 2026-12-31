# Phase 7 — Lean verification optimization

Baseline: 5ba4fba9a1fb1114bb0c3d78f2c9ddc8853343e5. Formal-conjectures pin: 9097e2f90e66d2f6244209cb1c07f7120d17ec53.

Prerequisite reuse (#344302) is already merged. Compare default disabled with enabled reuse in isolated job-local stores; never turn on production repository variables. Set OMA_PREREQ_AUDIT=100 for validation, then separately measure ordinary reuse cost without the audit overhead. Require equal definitive verdicts, axiom reports, and dependency keys; faults/timeouts are inconclusive. Record store fill, replay, mount, check and end-to-end times, cold/warm runs, disk and cache sizes.

Stage 1: original patch snapshots for #162891 selective module staging, #164271 fetch slicing, #161905 early duplicate refusal, #329372 smaller Mathlib caches. Static applicability before execution. Separate unrelated CI hunks from checker-specific tests.

Stage 2: upstream mock tests, with no secrets and no remote writes. These are correctness tests, not actual Lean timing.

Stage 3: install pinned Lean and formal-conjectures dependencies in a dedicated isolated environment; real checker workloads with accepted and rejected proofs, prerequisite chains of varying depth, repeated dependencies and duplicates. Compare at least five alternating pairs per cohort and report fault rate, P50/P95, setup costs and total time. Do not execute contributed proofs without upstream sandbox controls.

Stage 4: actual batch throughput, only after equivalent verdicts and isolation verified. No production changes. No real Lean measurements yet.
