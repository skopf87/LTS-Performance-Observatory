# Independent maintainer evaluation — 1 January 2027

This is a community benchmark report, not an official production measurement. Baseline 5ba4fba9a1fb1114bb0c3d78f2c9ddc8853343e5, Lean v4.33.1, pinned Formal Conjectures and Mathlib as in [benchmark results](BENCHMARK-RESULTS.md). No upstream changes.

## Decision priorities

| Priority | Candidate | Evidence | Recommendation / unresolved risk |
|---|---|---|---|
| A | [#407911](https://github.com/lefttosolve2/open-math-agents/pull/407911) + [#407913](https://github.com/lefttosolve2/open-math-agents/pull/407913) | Actual patches; 9.4475 → 0.8249 s, 91.29% paired reduction, five pairs; identical receipt bytes and decisions | Check latest upstream integration and real claim semantics; prioritize if still applicable. External claim checks mocked. |
| A | [#329372](https://github.com/lefttosolve2/open-math-agents/pull/329372) | Real Mathlib compressed Git metadata 590.75 → 28.51 MB, 95.17%; 8,993 Lake jobs up to date | Measure hosted full-cache transfer, restore, cold cost and revision safety; not a full cache measurement. |
| B | [#344302](https://github.com/lefttosolve2/open-math-agents/pull/344302) | Actual opt-in store and kernel replay; warm build 68.21% faster; corrected shared serial workload 12.65% faster including fill | Keep conditional; calibrate reuse threshold, monitor P95 and cache fill. Mixed 4.75% slower, unrelated 1.37% slower. |
| B | [#188728](https://github.com/lefttosolve2/open-math-agents/pull/188728) | ~99% synthetic index mechanism reduction | Integrate actual patch on compatible base before promotion. |
| B | [#164271](https://github.com/lefttosolve2/open-math-agents/pull/164271) | Simulated first slice 1700 → 85 s, 7,600 refs remaining | Real network and worker-loop replay; preserve routing and census behavior. |
| C | [#161905](https://github.com/lefttosolve2/open-math-agents/pull/161905) | Existing early duplicate rejection 87.36% fixture reduction | Retain existing upstream behavior, not an incremental gain. |
| C | [#162891](https://github.com/lefttosolve2/open-math-agents/pull/162891) | Existing parser staging 10,002 → 2 files; runtime inconclusive | Retain fallback; measure larger representative staging. |
| C | [#401590](https://github.com/lefttosolve2/open-math-agents/pull/401590) | Actual integration suite passed, 4.584 → 4.702 s medians | No established speed gain; larger isolated workload needed. |
| Hold | [#311061](https://github.com/lefttosolve2/open-math-agents/pull/311061) | Shallow graph absent; complete history alternative 73.87% faster but changes older routing decisions | Do not promote unchanged; require routing equivalence. |

Priorities are qualitative recommendations based on scope, correctness, evidence and risk, not a numerical estimate of platform gains or a statement that PRs remain open.

## Combined evidence

[Phase 8.5.2](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53002179068): 96 checks, zero missing-source fallbacks. [Phase 8.6](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53022901471): 192 checks, 24 receipt batches; identical expected verdicts, axiom reports and receipt fingerprints. Combined runtime reductions unrelated 10.20%, mixed 2.83%, shared 25.82%. Receipt-only faster than both in mixed and unrelated scenarios. Shared fixture throughput +34.80%. Arbitrary synthetic receipt-to-proof ratio, not production throughput.

[Phase 8.7](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53033522384): 192 checks, independent runners, all correctness gates passed. Harness work time fell 17.57%, 12.36%, 8.09% at caps 1, 2, 4. Observed makespan fell 14.87%, 3.01%, and rose 12.95% respectively. One matrix per configuration, provisioning gaps and runner variance confound scaling. P95 increases with cache fill. No billed-minute savings claim.

[Phase 8.8](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53161569330): pinned public snapshot SHA256 4c4521693fb13334b90937af7a53b06be145116af55c585cbba02665de338b1d; 795 eligible revisions, 99 disjoint blocks, low/median/high repeated immediate reduction counts 0/0/4 of 8. All selected historical verdicts accepted. This does not measure deep shared ancestors; selected blocks are not population weighted. Real-toolchain execution completed successfully: 192 checks, all expected verdicts and matching axiom reports and receipts. Baseline/receipt/reuse/both seconds: low 251.94/233.65/253.58/235.63; median 201.88/184.67/201.64/186.27; high 278.34/255.04/340.38/318.00. Receipt-only fastest for all three selected blocks. High overlap still loses 14.25% runtime with both enabled, so repeated immediate reduction paths alone are not sufficient to predict reuse benefit. Do not treat absence of rejected fixtures in these selected blocks as a correctness failure; earlier controlled matrices include rejection controls.

## Operational comparison

[Phase 9 run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/53162117599): 13 days with check evidence, 9 publication evidence, 15 metadata, 28 markers, 152 first-parent steps. Six older batch-artifact lanes unavailable. Scheduled execution irregular. The observed counts are lower bounds, not complete denominators. A separate descriptive before/after comparison uses full UTC days excluding merge day, only observed values, explicit coverage and concurrent markers. No causal PR attribution, population rates or pooled daily medians. A defensible causal evaluation needs matched workflow type, workload composition, revision, runner allocation, and complete coverage or credible sampling weights. Recommend staggered opt-in or controlled canary, compare accepted revisions per runner-minute and P50/P95; retain correctness audit and rollback gates.

## Maintainer action

Review receipt changes and cache compaction first, retain opt-in prerequisite reuse, do not deploy the changed commit-graph routing. Reproduce pinned fixtures using linked workflows. Collect matched operational evidence before assigning production savings. No external issue or PR posted by this report.
