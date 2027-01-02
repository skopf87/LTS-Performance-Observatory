# Upstream access and load policy

Maintainer requirement, 2027-01-01. Mandatory for scheduled upstream observation.

- Scheduled upstream data collection is GitHub REST HTTPS GET only. No GraphQL, clone, fetch, ls-remote, lazy Git object fetch or other Git transport to upstream.
- Own Observatory checkout, own Actions artifact management and Pages deployment are separate; they do not read upstream Git.
- Phase 9 uses an incremental SQLite artifact, deduplicated observations and bounded first-parent REST traversal. Maximum 80 authenticated or 40 unauthenticated upstream REST calls per run; redirects and own-repository operations are separate. At the nominal twice-hourly schedule this is at most 3,840 / 1,920 upstream REST calls per day, excluding manually triggered runs. The budget is a ceiling, not a target.
- Stop on HTTP 403/429 or critically low quota; persist cooldown for at least 30 minutes and respect numeric Retry-After or exhausted-quota reset. No immediate retry. Reuse workflow listings within a pass.
- Scheduled Python process uses a process-launch audit gate and HTTPS REST/known artifact redirect scope. Offline tests reject additional scheduled workflows until explicitly reviewed. This is defense in depth, not a general OS network sandbox.
- Benchmark load, refusal injection, concurrent pushes and repeated Git operations must target local synthetic repositories only. Explicitly launched source acquisition may use bounded pinned REST/raw source or separately reviewed dependency acquisition; never schedule upstream clone/fetch. Existing historical real-toolchain experiments are not scheduled collectors and require separate review before reuse.
- Manual local history import is allowed only for already available objects; Git protocol is restricted to file, and lazy fetching disabled.
- One-off Phase 15 capture, 2027-01-02 (`observatory/upstream_once.py`): 89 REST GET requests in three explicit runs (run metadata, pinned tool files, job logs of two runs, commit list, push activity, the maintainer's public comment), no 403/429, no retry, no Git transport. The minimized extract is in `benchmarks/publisher/calibration/`; it does not need to be repeated.
- Never use upstream credentials for writes. Report request counts, missing data and cooldowns. Do not retry refusals through another credential.
