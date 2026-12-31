# Source audit and provenance

Retrieved through the connected GitHub integration on 31 December 2026. Links are to original public evidence; no upstream code was executed.

| Source | Role | Limitation |
|---|---|---|
| [Proof checker workflow](https://github.com/lefttosolve2/open-math-agents/blob/main/.github/workflows/check-proof.yml) | `check-proof #PR`, individual `check` job, emitted final verdict and checker phase timings | A run can be skipped, retried, incomplete, or not represent a trusted merged result. |
| [Batch checker workflow](https://github.com/lefttosolve2/open-math-agents/blob/main/.github/workflows/batch-check.yml) and [batch checker](https://github.com/lefttosolve2/open-math-agents/blob/main/tools/batch_check.sh) | `bv-*` and `bcensus` artifacts; `verdicts.jsonl` PR/head/merge/verdict/t; `done.tsv` optional exact proof path | Rows can be replayed across artifacts; target kind is not file kind; artifacts can expire; shard and lane completeness not established. |
| [Main branch commits](https://github.com/lefttosolve2/open-math-agents/commits/main/) | File additions and modifications on first-parent history | Git commit time is a proxy; local history may be incomplete. |
| [CI workflow run 52734229521](https://github.com/lefttosolve2/open-math-agents/actions/runs/52734229521) | 13 non-skipped infrastructure jobs, observed first/last timestamp spans | Not proof workloads or billing minutes; one selected run. |

## Proof pilot

| PR | Job source | Check total | File action |
|---|---|---:|---|
| [417713](https://github.com/lefttosolve2/open-math-agents/pull/417713) | [163653575529](https://github.com/lefttosolve2/open-math-agents/actions/runs/52864336171/job/163653575529) | 16.63 s | Added |
| [417712](https://github.com/lefttosolve2/open-math-agents/pull/417712) | [163653390635](https://github.com/lefttosolve2/open-math-agents/actions/runs/52864280562/job/163653390635) | 13.84 s | Modified |
| [417696](https://github.com/lefttosolve2/open-math-agents/pull/417696) | [163652124638](https://github.com/lefttosolve2/open-math-agents/actions/runs/52863909640/job/163652124638) | 20.52 s | Added |

The three PRs were selected from ten recent merged PRs queried for 30 December 2026 because these three had proof paths and corresponding successful individual checker jobs. Exact head hashes, main merge commit hashes, timestamps and selected log lines are in `data/pilot.json` and `data/excerpts/`. The CI job sample contains the first and last observed timestamp for every non-skipped job from the selected run in `data/ci_jobs.json`. It is independent of the three proof records.

## Known missing data

Platform-wide verifier and merger totals; rejected/faulted attempts outside the pilot; continuous batch artifact history; exact direct publication time for Git-only events; external checker coverage; worker saturation; queue depth; API/runner cost. Do not use the pilot as a denominator for a platform-wide rate, error rate or regression claim.
