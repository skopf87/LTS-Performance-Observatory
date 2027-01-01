# When checked PRs wait or need another check

**Recommendation.** Pilot a resumable handoff after a confirmed push refusal. Keep the attempted tip and verified inputs outside the writer slot, then validate them against fresh state. The most useful distinction is between a stale merge chain and a stale proof check. A competing writer can invalidate the first while leaving every checked input intact.

## Findings for maintainers

- **An all-transport outage and a write-only outage behaved differently.** Under a 300 s outage that prevented reads, the batch model waited through the outage in all 20 schedules (median 377 s). With reads available and pushes refused for the same duration, all 20 batch groups stopped at 250 virtual seconds, after 20 failed pushes each. The pinned direct batch loop independently reproduced the limit. Increasing the read budget alone cannot solve the second case.
- **Which file changed mattered more for rechecks than who won the race.** With four members and 30% competing pushes, batch encountered nine actual race losses across 20 groups. Unrelated changes caused nine extra chain builds and zero repeat checks. Changing dependencies on the same schedule caused nine repeat checks. The upstream rebase helper also accepted an unrelated edit and declined a changed prerequisite. The count of repeat checks follows the synthetic input contract.
- **Transport refusal alone invalidated zero synthetic receipts.** Ending a turn without persistence can still waste the whole group. In the 300 s write scenario, 20 four-member batch groups left 80 current receipts exposed to cold restart. That is a conditional cost, not a count of lost production verdicts. All dropped-response controls confirmed their commit without a second push.
- **Long backoff trades fewer requests for slower recovery.** Across twenty four-member groups in the 300 s write case, both alternative strategies landed every group. Backoff used 300 HTTP requests versus 380 for extended and built 20 chains versus 180. Median wait was 404 versus 360 s. Extended alone failed every all-transport 300 s case because its read retries ran out at 95 s. Neither is a universal replacement.
- **A longer budget can hide an expensive tail.** Combined 30% produced 18/20 landings for shared and 20/20 for each other policy. Batch had a 563 s p95 and one 1,448 s wait. The conservative 600 s read budget stopped that seed at 504 s before its next sleep. Replaying under the workflow's 1,800 s default recovered it in all three sizes. A real job deadline could still interrupt it.

## Evidence boundary

This is a fault-injection experiment, not an estimate of GitHub incident frequency or end-to-end proofs per hour. We ran 4,320 primary local Git trials (18 conditions × 20 paired seeds × 3 sizes × 4 strategies), three read-budget replacements, three real-time controls and targeted probes of pinned upstream code. All primary and replacement trials passed tree, parent, atomicity and event checks. The tables use the 1,800 s batch read ceiling. The full matrix uses modeled controllers with actual Git and HTTP responses. The code probes below check selected real branches independently.

The clock starts when the group is checked and ready. Collection delay, time waiting for the writer slot, other writers' throughput, optional fallbacks and subsequent turns are excluded. In baseline shared runs the median local work was 287, 345 and 513 ms for one, four and twelve members, respectively, with 6, 12 and 28 top-level Git operations per group. These timings include concurrent lab load and no virtual sleep. No actual Lean jobs ran. The grouping and scenarios are controlled stress tests, not samples from the production queue.

## Matched outcomes

Each cell shows **groups landed out of 20 / p95 virtual seconds waited among successes** at four members. A dash means no landing in that turn. Size 1 and size 12 have the same schedules and group outcomes by design. They change how many checks are exposed and how much local work each rebuild takes. Zero means no scheduled sleep. A low p95 with pending groups can hide the worst outcomes.

| Condition | Shared | Batch | Extended | Backoff |
|---|---:|---:|---:|---:|
| No faults | 20 / 0 | 20 / 0 | 20 / 0 | 20 / 0 |
| Fetch 10% | 20 / 5 | 20 / 67 | 20 / 5 | 20 / 11 |
| Fetch 30% | 20 / 10 | 20 / 355 | 20 / 10 | 20 / 30 |
| Push 10% | 20 / 10 | 20 / 10 | 20 / 10 | 20 / 11 |
| Push 30% | 20 / 30 | 20 / 25 | 20 / 30 | 20 / 33 |
| All 60 s | 0 / — | 20 / 90 | 20 / 60 | 20 / 80 |
| All 180 s | 0 / — | 20 / 250 | 0 / — | 20 / 288 |
| All 300 s | 0 / — | 20 / 413 | 0 / — | 20 / 411 |
| Write 60 s | 20 / 60 | 20 / 60 | 20 / 60 | 20 / 80 |
| Write 180 s | 0 / — | 20 / 195 | 20 / 210 | 20 / 288 |
| Write 300 s | 0 / — | 0 / — | 20 / 360 | 20 / 411 |
| Unrelated race 10% | 20 / 0 | 20 / 2 | 20 / 0 | 20 / 0 |
| Unrelated race 30% | 19 / 0 | 20 / 2 | 20 / 0 | 20 / 0 |
| Unrelated race 70% | 15 / 0 | 20 / 12 | 20 / 0 | 20 / 0 |
| Dependency race 30% | 19 / 0 | 20 / 2 | 20 / 0 | 20 / 0 |
| Combined 10% | 20 / 10 | 20 / 82 | 20 / 10 | 20 / 13 |
| Combined 30% | 18 / 50 | 20 / 563 | 20 / 50 | 20 / 189 |
| Dropped push reply | 20 / 0 | 20 / 0 | 20 / 0 | 20 / 0 |

Shared and batch are scoped models of separate paths. Extended raises the attempt budget and increases push delays linearly. Backoff adds capped exponential pauses with jitter and keeps unchanged chains. These policies vary multiple factors. Their differences do not isolate a causal effect of jitter.

## Requests, recovery and rechecks

Totals across 20 groups of four per condition. Reads count fetches plus confirmation probes. Writer pushes by the competing actor are excluded from the push column. Recovery is median virtual seconds from the **last** fault to success, conditional on both a fault and a landing. A deferred group has no measured recovery time.

| Condition | Policy | Reads | Pushes | HTTP 429 | Races | Chains built | Checks repeated | Recovery (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| No faults | shared | 20 | 20 | 0 | 0 | 20 | 0 | — |
| No faults | batch | 40 | 20 | 0 | 0 | 20 | 0 | — |
| No faults | extended | 20 | 20 | 0 | 0 | 20 | 0 | — |
| No faults | backoff | 20 | 20 | 0 | 0 | 20 | 0 | — |
| All 300 s | shared | 200 | 0 | 200 | 0 | 0 | 0 | — |
| All 300 s | batch | 100 | 20 | 60 | 0 | 20 | 0 | 162.0 |
| All 300 s | extended | 400 | 0 | 400 | 0 | 0 | 0 | — |
| All 300 s | backoff | 140 | 20 | 120 | 0 | 20 | 0 | 121.5 |
| Write 300 s | shared | 80 | 80 | 80 | 0 | 80 | 0 | — |
| Write 300 s | batch | 820 | 400 | 400 | 0 | 20 | 0 | — |
| Write 300 s | extended | 180 | 180 | 160 | 0 | 180 | 0 | 80.0 |
| Write 300 s | backoff | 140 | 140 | 120 | 0 | 20 | 0 | 121.5 |
| Unrelated race 30% | shared | 28 | 28 | 0 | 9 | 28 | 0 | 0 |
| Unrelated race 30% | batch | 58 | 29 | 0 | 9 | 29 | 0 | 2.0 |
| Unrelated race 30% | extended | 29 | 29 | 0 | 9 | 29 | 0 | 0.0 |
| Unrelated race 30% | backoff | 29 | 29 | 0 | 9 | 29 | 0 | 0.0 |
| Dependency race 30% | shared | 28 | 28 | 0 | 9 | 28 | 8 | 0 |
| Dependency race 30% | batch | 67 | 29 | 0 | 9 | 29 | 9 | 2.0 |
| Dependency race 30% | extended | 29 | 29 | 0 | 9 | 29 | 9 | 0.0 |
| Dependency race 30% | backoff | 29 | 29 | 0 | 9 | 29 | 9 | 0.0 |
| Combined 30% | shared | 65 | 43 | 36 | 11 | 43 | 10 | 5.0 |
| Combined 30% | batch | 137 | 45 | 50 | 11 | 31 | 11 | 41.0 |
| Combined 30% | extended | 69 | 45 | 38 | 11 | 45 | 11 | 5.0 |
| Combined 30% | backoff | 69 | 45 | 38 | 11 | 31 | 11 | 11.0 |
| Dropped push reply | shared | 40 | 20 | 0 | 0 | 20 | 0 | 0.0 |
| Dropped push reply | batch | 60 | 20 | 0 | 0 | 20 | 0 | 0.0 |
| Dropped push reply | extended | 40 | 20 | 0 | 0 | 20 | 0 | 0.0 |
| Dropped push reply | backoff | 40 | 20 | 0 | 0 | 20 | 0 | 0.0 |

## Real-time control

A separate run used actual sleeps and HTTP refusals for the backoff write strategy with four members, seed 0. The virtual runs isolate scheduling. These three wall measurements include Git and localhost overhead and illustrate the cost of missing the recovery edge.

| Write outage (s) | 429 responses | Checked to landed (s) | Delay past recovery (s) |
|---:|---:|---:|---:|
| 60 | 3 | 77.383 | 17.383 |
| 180 | 5 | 283.489 | 103.489 |
| 300 | 6 | 406.731 | 106.731 |

The server gave no reopening hint. In a separate pinned read-helper probe with a numeric Retry-After visible in the error file, the first waits were 60–88, 180–208 and 300–328 s respectively over 20 seeds. This demonstrates parsing and a lower bound when the hint reaches that helper. It does not show that Git exposes the header, or that the push path consumes it.

## What the actual merger does

The local experiment is pinned to [open-math-agents at ec85cf1](https://github.com/lefttosolve2/open-math-agents/tree/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba). It does not infer active feature flags from defaults.

1. **Shared writer.** In [git_merge.sh, lines 2401–2432](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/git_merge.sh#L2401-L2432), a race can restore the writer clock and rebuild immediately. After three retries it can requeue. A push 429 may first engage API or REST fallback. With both off and clock restoration available, the pauses are 10, 20 and 30 seconds. Another 429 then returns DEFER. These branches were executed with controlled status strings. Our fetch path models the ordinary five-second retry at [lines 2253–2262](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/git_merge.sh#L2253-L2262). Thin reads or API-only confirmation can instead hand off immediately. A group leaving this turn is not proof of a discarded check.
2. **Eligibility can expire before transport recovers.** [request_can_wait](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/git_merge.sh#L1520-L1527) has a strict 1,200-second inequality. Under the source defaults, the reserved terms total 565 s (90 + 60 + 5 + 90 + 150 + 30 + 120 + 20). Request age plus remaining writer gap must be **below 635 s**, in addition to marker checks. With a 280 s gap, ages 354 and 355 s fell on opposite sides in a direct function probe. This is a request-age test for a new turn, not a universal proof expiration time. Unread groups can get additional chances subject to age and state. The [intake flag](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/git_merge.sh#L26-L43) distinguishes uncertain heads from transport failures after confirmation.
3. **REST.** [rest_merge.py, series](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/rest_merge.py#L196-L332) re-reads the PR and main. The pinned function with a stub API stopped on a single 429. Repeated 405 or 409 produced two PUT attempts then DEFER. A 503 followed by a confirmed matching merge returned OK. An unconfirmed 502 deferred after four lookups with 2, 4, 6 and 8 s waits. This is branch coverage, not a live REST benchmark. Do not retry an uncertain write as if it were a definite rejection.
4. **Batch.** The [workflow defaults](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/.github/workflows/batch-pr.yml#L1415-L1428) allow eight members, a 300 s collection wait and 1,800 s of refused reads within the deadline. The [direct landing loop](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/batch_pr.sh#L623-L739) has a distinct 20-attempt limit. The group can rebase when [watched inputs](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/batch_lib.sh#L3180-L3224) remain intact. A touched prerequisite forces replanning. That is not itself a Lean rerun. [Keep-on-unread](https://github.com/lefttosolve2/open-math-agents/blob/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba/tools/batch_pr.sh#L767-L786) defaults off. Even when enabled, the exit-11 path tested here requires that main was never read. A push-only outage misses that condition.

## Independent cross-checks

The [probe log](../benchmarks/landing/probes.txt) covers selected original source, including the eight-member batch loop (lines 634–739) with a real local HTTP push. Prebuilt member plans, reads of open state, publisher switch, reservations, writer gates and sleeps were controlled. The test stops before late reconciliation, reporting and credit. It reproduced one successful baseline push, one accepted push with the reply dropped, and a competing writer followed by a successful second attempt. A separate direct group_rebase test preserved the second parent after an unrelated edit and declined reuse after a changed prerequisite.

For the push-only outage the batch loop attempted at 0, 10, 25, 45, 50, 60, 75, 95, 100, 110, 125, 145, 150, 160, 175, 195, 200, 210, 225 and 245 virtual seconds. The final five-second wait took the loop to 250 s. The 60 s and 180 s windows landed on attempts 6 and 16. The 300 s window ended the turn unlanded. Actual command time and any writer waits can shift these boundaries.

**Checked work at recovery.** In the eight-member 300 s probe, a cold restart discarded eight still-current synthetic receipts. Retaining checked heads plus matching dependencies reduced the next check count from eight to zero with no input change, and from eight to one with one dependency change. This counterfactual executes the synthetic validators only. The production quantity of lost Lean checks is unknown. A safe implementation must also verify current PR state, base and head, all prerequisite and catalogue inputs, review flags, policy, reservations and toolchain. An incomplete fingerprint must fail closed.

## Recommendation for a bounded pilot

1. Record reason, attempt, checked age, remaining eligibility, last confirmed head and outcome by group and member. Separate a chain rebuild, a queue handoff, a cache hit and an actual checker invocation. Count worker time occupied while waiting.
2. Test a resumable handoff for a confirmed write refusal after a successful read. Release the writer slot while waiting. Honor any server cooldown, retain an expiring record of the exact attempted tip and member inputs, and revalidate before a new turn. Check the attempted tip and ancestry first after an uncertain write. Never force-push. Preserve hard stops for policy, permission and correctness failures.
3. Compare against unchanged behavior with paired scenarios. Gate on no stale acceptances, duplicate credits or overwritten commits. Evaluate matched landing rate, completed and censored waits, requests per landed PR, other writers' waiting time, and actual checker calls. Avoid raising all retry limits together. A long in-lock retry can cost other groups a turn. A failed read and a confirmed failed write need separate budgets.

[Reproduction, metric definitions and caveats](../benchmarks/landing/README.md) · [Raw trials](../benchmarks/landing/trials.csv) · [Workflow-budget summary](../benchmarks/landing/workflow-summary.csv) · [Real-time controls](../benchmarks/landing/wall.csv)
