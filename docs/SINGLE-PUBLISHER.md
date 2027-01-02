# Phase 15 — single publisher trace replay

> **Status.** This page documents the first replay (phases 15.1 to 15.6) and the recovery tests (15.7). The calibrated comparison and its conclusions are in the [maintainer report](SINGLE-PUBLISHER-REPORT.md). The first replay's numbers are superseded, for the reasons under "Corrections".

## Corrections to the first replay

- **The 91 s floor is not the landing gap.** Upstream it is the earliest time at which the merger reads main again after its own push. Landing shards wait 100 s (merger active) or 150 s after the newest `[batch]` or `[site]` commit. The replay applied 91 s to every writer, and before the read.
- **Groups and waits were not upstream's.** It used 8 batches and 300 s. Both runs printed 12 and 900 s.
- **Missing:** planning time, pushes that hang until the 150 s limit, the merger's turn, site lanes, the limit of 20 attempts and 5 plans, and the checks a shard loses or does not make while it lands.
- **Consequence:** 9.10 against 4.66 group landings per hour and 902 s against 331 s of waiting must not be quoted as an effect of a single publisher.
- The observed counts of the run (163 attempts, 18 landed, 145 refused, 89 refusals about main, 102 messages for 99 pull requests) were checked again against the trace and are right.

## Recovery tests with real process kills (phase 15.7)

`observatory/publisher_recovery.py` runs checkers and the publisher as separate processes around a durable SQLite queue and a local Git server, and kills them with SIGKILL.

- **28 fixed scenarios**: normal operation, competing pushes, changed dependencies, HTTP 429 on reads and writes, lost answers, restarts before and after a push and before its result is stored, backlog after a restart, a stale Git lock, checkers killed before, during and after the handoff, and a second publisher with an old lease.
- **300 random runs, 641 kills**: 1,800 of 1,800 accepted batches published exactly once, none on an outdated check. Recovery took 1.1 s (median), 2.6 s (P95), 4.1 s (maximum), on local disk.
- **Six broken variants** of the publisher are caught by the same audit, so the audit can fail.
- **A defect was found and fixed:** a push that reached main after recovery had judged it missing was published a second time. The publisher now looks for the batch's head in main's history before it plans.
- **Not covered:** power loss, a lost disk, and a real Lean check. The checker is synthetic.

Data: [`benchmarks/publisher/recovery/`](../benchmarks/publisher/recovery/). Run it with `python -m observatory.publisher_recovery /tmp/recovery --random 300`.

# First replay, as written at the time

Maintainer asked to skip withdrawn PR 432784 and compare one lander with distributed publishing. Source run 53157679363: all 14 batch job logs were read once through REST, with minimized public event fields retained in benchmarks/publisher/trace-53157679363.json. Observed 145 refusal lines, 18 group results with merged=1, 89 main-related refusals, 72 of those near another shard's push answer (absolute 20 s), 102 checked messages / 99 unique PR IDs. Group result merged=0 is not a successful push, even if its reported member count is nonzero. 68 reported members in successful groups; not exact distinct proof files. Span of extracted events 4.507 h, not necessarily common worker uptime. Historical rate not the maintainer's modeled 6.9/h. Job 9 cancelled. Shard 0 has no checked arrivals.

First counterfactual: fixed historical checked arrivals, deduplicated by PR (head identity unavailable), no feedback from landing to checking. Simulated external writers, exponential gap mean 93 s; actual external commit trace not available. The 218 main-moved messages are observations, not unique external pushes. Compare distributed vs single writer with identical arrival times, paired external schedules, same group size and timeout, 91 s floor, service time sensitivity, transient read/write refusals, outage and group variants. This is an event model, not actual Git. The floor is applied before the fresh read, to all successful writes including external; actual upstream gap and merger yield logic require separate calibration. Random refusal draws are per attempt and can diverge as strategies change. Queue retains checked work in both arms (optimistic distributed baseline); no rechecks or validation of exact proof/dependency identities. Outage is central-only; volatile active group returns to queue. No actual durable store yet. 99 unique arrivals are conditional on historical blocking and not an independent estimate of checker capacity. Results must not be used as predicted production throughput or compared directly to maintainer's simulated 6.9/h.

13 scenarios x 20 seeds x 2 arms = 520 trials. No upstream calls in replay. Run python -m observatory.publisher_replay benchmarks/publisher/trace-53157679363.json /tmp/publisher-results. Next: calibrate service/gap/yield from actual log evidence, independent trace, test local Git CAS and actual durable handoff with Phase 12/13 components; check external writer attribution and group/file counts. No production changes.

## First replay results
Run 53277651319 succeeded (520 trials). Reference medians distributed/single: 99/99 published, reads 185.5/28.5, collisions 146/8, restricted mean wait 902.321/331.476 s. Group landings/hour 9.096/4.659 (different group packing, not lower batch throughput). Not calibrated to reported 6.9/h; fixed arrivals, simulated external timeline and service, optimistic retention in both arms. No causal production claim. Raw artifact 18456888931. At service 120 s median distributed publishes 84.5 vs single 99; group size 1 both publish 66. These are sensitivity results only.

## Local handoff control
Six real loopback Git scenarios: normal, external unrelated race, dependency change, HTTP 429 write refusal, lost acknowledgement followed by another external write, and restart before push. SQLite persists planned tip and synthetic check identities before send; a fresh connection reconciles by ancestry, not equality. Failed attempts return to ready; changed dependency triggers synthetic recheck. Verify all four payloads present, no duplicate send after ambiguous acknowledgement, no lost queue entries. Sequential crash/reopen control, not process-kill or multi-writer/fencing test; no actual Lean, no production transport. Results pending workflow verification. Next: calibrate from historical logs and compare multiple real local clients under shared trace; independent trace validation and maintainer report still open.
