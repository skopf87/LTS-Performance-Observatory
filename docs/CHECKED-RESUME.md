# Phase 13 · Reusing checked work after a refusal

This local prototype separates evidence for a successful check from authority to write to main. It does not change the upstream merger, scheduled collector or deployment. The acceptance store is private to the trusted checker. Never use a database supplied by a contributor.

## Recovery

- Store only successful checks. Match PR number, exact head and proof, complete sorted dependency manifest, catalogue, review flags, policy and toolchain. Any change causes another check. Missing identifiers or ambiguous dependency keys fail closed. Hits do not reset the 600-second lifetime. A backwards clock triggers another check.
- Release the writer slot during a wait. Fetch refusal delays start at 60 seconds and increase to 180. Push refusal delays increase by 10 seconds up to 120. Honor a longer numeric Retry-After. A race needs a new plan. Never extend the original deadline.
- For an ambiguous response, retain the attempted tip and require an independent main ancestry check. A proven landing must not be sent twice. Require fresh PR eligibility, reservation and checked inputs before preparing a new chain. The state machine returns decisions only. The caller implements scheduling, reconciliation, and final compare-and-swap.

## Lean control

Run `python -m observatory.resume_bench > benchmarks/resume.csv` with Lean 4.33.1 on PATH. The measured Linux build was 819816b2e0a3bf405af45ae5c7af2491d8f5bee6. Run `python -m unittest discover -s tests` for offline regression tests. No Lean download or benchmark is triggered by CI.

Each of three repetitions starts with eight successful standalone Lean checks in a fresh SQLite file. Close the store, simulate a confirmed rejection with a 300-second cooldown, then compare a fresh in-memory store with a copy of the original persisted receipts. Alternate arm order by repetition. The timer includes restoring receipts and launching Lean but excludes initial checks, simulated waiting and actual Git writes. Each changed fixture modifies the value of its own local definition. All proofs remain valid.

| Changed members | Cold checks | Resumed checks | Cold median (s) | Resume median (s) |
|---:|---:|---:|---:|---:|
| 0 | 8 | 0 | 3.425796 | 0.002298 |
| 1 | 8 | 1 | 3.358428 | 0.375608 |
| 8 | 8 | 8 | 3.395378 | 3.278859 |

[Raw timings](../benchmarks/resume.csv). Small generated proofs are dominated by process startup. Three repeats cannot establish a production speedup. Full invalidation avoids no calls. The prototype assumes trusted complete manifests, single-writer storage and immutable snapshots. Production integration still requires deriving those manifests from actual checker inputs, binding branch policy and base-sensitive inputs, persisting scheduler state and testing competing writers under real queue deadlines.
