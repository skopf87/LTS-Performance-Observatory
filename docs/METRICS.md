# Metric contract (v0.1)

| Metric | Definition and grain |
|---|---|
| Observed checked revisions | Distinct `(PR, exact head SHA, exact proof path)` with a definitive accepted/rejected result. A conflicting accepted/rejected revision is excluded and flagged. |
| Observed accepted revisions | Same grain, accepted outcome without conflict; count at first observed acceptance time. Repeated verdicts and artifact replay do not increase the count. |
| Observed proof publications | Distinct `(main commit SHA, proof path)` additions/modifications. Prefer confirmed main PR merge timestamps where available. Modified files are replacements, not new solved problems. |
| Per-hour observations | UTC clock-hour buckets containing imported events. Unobserved hours are not assumed to be zero. True platform rates are withheld until coverage is established. |
| Checker latency | Emitted `check times: ... total=` for timed definitive proof attempts, not the whole job. P50/P75/P90/P95/P99 use linear interpolation across observed attempts. Small sample percentiles are descriptive only. |
| Phase totals | Sum of reported checker phase seconds across timed definitive proof attempts. Phase rounding and missing phases may prevent exact reconciliation. `build` is prerequisite compilation; `lean` is Lean execution. |
| Job log span | Last observed timestamp minus first observed timestamp. Not actual billing time. |
| Submit to accepted | PR creation timestamp to first observed acceptance; only exact-head/path matched records, with PR creation known. This is a PR-level proxy, not time since a later revision was uploaded. |
| Accepted to published | First observed acceptance to confirmed main merge timestamp, exact PR/head/path match, nonnegative only. |
| CI job duration | API start/end or observed first/last log line, labeled by basis. Kept separate from actual proof verification. |

## Quality invariants

Unresolved file identity, ambiguous logs, unknown verdicts, conflicting verdicts, expired artifacts, failed or partial collection and unavailable platform data are not interpreted as successful checks. Infrastructure faults are not counted as mathematical rejection. Batch `kind` cannot determine whether a file is a proof. Exact evidence is required to resolve batch proof identity. No total rate or acceptance rate is reported for the selected pilot; no true utilization is inferred from log spans. Reimporting identical source evidence must not increase counts. Data may be incomplete even if an individual import succeeded.
