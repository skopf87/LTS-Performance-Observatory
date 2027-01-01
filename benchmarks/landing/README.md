# Local landing lab

[Maintainer report](../../docs/LANDING-RECOVERY.md) · [Raw trials](trials.csv) · [Workflow-budget summary](workflow-summary.csv) · [Timed controls](wall.csv) · [Pinned code probes](probes.txt)

The benchmark starts after every synthetic member has passed its check. It measures **one landing turn**. All Git traffic during experiments stays on loopback or in a temporary directory. The server binds to 127.0.0.1 on an ephemeral port. No checkout of upstream, API credentials, GitHub service, cron, or hosted load test is needed. The tools use standard Python 3.12 and Git with git-http-backend. The optional source probes additionally require Bash, GNU timeout and ordinary Unix utilities. The original run used Python 3.12.16 and Git 2.56.1.

## Reproduce

From the repository root, use a fresh destination. The full run launches thousands of Git commands. Choose fewer workers on a small machine. Clock times vary with machine and load.

```sh
out=$(mktemp -d)
python -m observatory.landing_lab "$out/trials.csv" --jobs 8
python -m observatory.landing_summary "$out"
python -m observatory.landing_budget "$out"
python -m observatory.landing_wall > "$out/wall.csv"
python -m unittest discover -s tests -v
```

The wall controls sleep for real, concurrently for the three windows. Tests check committed CSVs and run a small loopback smoke test. They do not start the full campaign. The final source includes configurable replay of the batch read budget. Its default remains identical to the primary matrix.

Optional source check with an **already available** directory of four pinned tool files. The probe verifies each SHA-256 before executing selected functions and statements.

```sh
python -u -m observatory.landing_contract /local/path/to/tools > "$out/probes.txt" 2>&1
```

Source revision [ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba](https://github.com/lefttosolve2/open-math-agents/tree/ec85cf171b6fcf6d853e79bcdd827b3f50b2c5ba). Acquisition for this study used one GitHub connector lookup of main and five pinned file reads (the four tools and batch-pr.yml). No upstream Git transport, writes or refusal retries. These are connector calls, not a count of the connector's underlying API requests. The batch workflow file SHA-256 was 954251e97a844675c6039c8fe9bed3d78f27bd4018ce8860ea7f16112a2357c6.

## What ran

- A temporary bare Git repository, client and HTTP server per seed and size. Each trial resets main to the same commit, retaining the object stores. The synthetic PR heads have a common base. The client creates one two-parent commit per member. The group lands through one normal fast-forward push. A separate local push to the same server repository wins a race at the controlled point after planning but before the measured push. The losing push must produce a real Git rejection. These are deterministic interleavings. They do not simulate lock contention during packet transfer.
- The server sends an actual HTTP 429 on selected discovery requests without a Retry-After header. The all-transport outage blocks the first fetch and subsequent reads until expiry. The write outage leaves reads available. In lost_ack the server completes receive-pack and closes the connection before replying. The client must confirm the exact tip before declaring success. Observation probes are always available. No other error type is silently counted as a scheduled refusal.
- For each ordinal and channel, a seeded permutation of 20 slots assigns 2, 6 or 14 slots for 10%, 30% or 70%. The first isolated operation therefore has the exact target exposure. Later operations are conditional on retrying. In combined scenarios a denied push takes precedence over a competing writer. The rates are **per opportunity**, not guaranteed realized fractions. A new fetch after planning in batch consumes a read slot. Identical event streams across group sizes are repeated workloads, not independent samples. Policies run in fixed order. Do not rank local CPU performance using these timings.
- Unrelated races change an unrelated path. Dependency and combined races rotate through member dependencies. Each receipt represents a fixed PR head and one dependency blob. The checker reads the head payload and validates the dependency index and version. A modified version invalidates the corresponding synthetic receipt even when the new input passes. No Lean compilation, real dependency closure, code review, external queue, or production verdict cache is modeled.
- Every trial audits the remote tree, first-parent count, second parents, final dependency versions on success, and no partial writes on failure. The harness stops on a mismatched outcome. Traces are also checked separately for coverage, event accounting, timing, invalidations, and cross-size consistency.

## Policies

| Label | Modeled rules |
|---|---|
| shared | Simplified shared-writer path, 10 rounds. Ordinary group fetch failure waits 5 s between attempts. Successful clock restoration, immediate rebuild for up to three races. Push 429 waits 10, 20, 30 s, then defers on the fourth. Optional API/REST paths off. The simulator ends at the turn boundary. |
| batch | Direct batch path, 20 attempts, initial plan followed by reread, up to 5 plans on touched inputs. Fetch refusal waits 60–90 s then 120–180 s with seeded jitter. After a push failure, probe main, then wait 1–3 s for a race or 5 + 5 × (attempt mod 4) seconds otherwise. An unchanged plan is retained. The final failed push also waits. |
| extended | Experimental shared-like control with up to 20 attempts and 600 s virtual waiting, 5 s between read failures, linear push waits increasing by 10 s to 120 s. Rebuild every time. |
| backoff | Experimental 20-attempt, 600 s wait budget, separate consecutive read and push delays of 10, 20, 40, 80, 120 s capped before adding 0–5 s seeded jitter. Reuse an unchanged plan. Like extended, immediately rebuild on an unrelated race. |

The primary batch sweep uses the conservative 600 s total refusal-wait cap. The pinned **workflow** defaults to 1,800 s for the batch loop. Only trials that reached the earlier cap can differ. The budget replay runs each affected case again using 1,800 s, verifies its event prefix, and writes the replacements to [budget1800.csv](budget1800.csv). The [primary summary](summary.csv) retains the original results. The [workflow summary](workflow-summary.csv) substitutes only those replacements. The alternative strategies' 600 s bounds are experimental. Real eligibility depends on request age, remaining deadline, reservations and writer spacing.

## Reading the CSVs

- Each trial has one case, seed, size and policy. All members start checked at logical time zero. All land together or remain pending. A pending group is right-censored at that turn, with no imputed next-turn time. Group size 12 is a stress case above the workflow default of eight.
- **wait_s** is simulated sleep through landing or stopping. **wall_ms** is elapsed local execution from the first attempt through the last decision, excluding setup, initial checks, sleeps and audit. No simulated time passes during local Git work. The separate wall.csv controls measure real elapsed time including sleeps for one seed, four members and write-only backoff. The first push is timed after a successful read. Reuse requires the exact same base.
- **fetch, push, probe** count client commands. **races** counts additional successful local writer pushes. **git_ops** counts all top-level Git invocations issued by the harness during the timed trial including local plumbing and competing-writer work, excluding server-side subprocesses. **http** counts requests, **refused** actual 429 responses. **builds** counts group chain construction, not proof checks.
- **invalidated** counts distinct initial receipts replaced on reread. **rechecks** counts actual synthetic repeat checks, including repeated changes to a member. **stale_pending** counts currently invalid receipts at the turn boundary that were not yet rechecked. A failed landing alone invalidates none. **cold_restart_extra** in the summary is the number of additional checks if every unlanded group discards every still-current receipt at restart, relative to preserving valid receipts. This is a counterfactual, not observed production loss.
- Trace letters F, P, R, A are fetch 429, push 429, race and lost acknowledgment at the indicated virtual second. **recovery_s** starts at the last fault on successful affected trials. **after_window_s** starts at the exact end of a continuous refusal window. Zero virtual delay is possible with real Git work. Missing values are empty.
- Summaries use totals for operation and receipt counts. Wait median and nearest-rank p95 use landed groups only. Stop median uses pending groups only. Recovery and overshoot medians exclude unavailable values. Local wall median includes all groups. Each summary row covers 20 seeds. No pooled inference across sizes or claim of production incidence.
