# December 30 historical observation (v0.2)

## Source collection and reconciliation

On December 31, 2026 the connected GitHub integration retrieved 14 rolling `bcensus` archives from confirmed upstream `main` batch-check runs. It also retrieved a real `bv-10` shard for schema inspection, six additional individual checker logs and five additional exact batch PR publications. The historical seed uses the 14 census archives, not the exploratory shard. The archive inventory includes the run ID, artifact ID, trigger, original compressed size, SHA-256, first and last recorded verdict and selected source excerpts. The large originals are omitted from this release. Replay with `PYTHONPATH=. python data/build_history.py`; use `--archives /path` with the original named downloads to regenerate the excerpts.

The 14 archives overlap and include some records outside the selected day. For batch verdict counts, only 2026-12-30 00:00:00 UTC inclusive to 2026-12-31 00:00:00 UTC exclusive is imported. Individual logs and publication data preserve their actual event timestamps. Batch event identity is PR, full head SHA, source timestamp, verdict, and merge SHA. Definitive proof revisions are separately deduplicated by PR, head and path. `done.tsv` path marks are only used when PR and full SHA match. A record without exact file path evidence is not inferred to be a proof from its target kind, PR title or acceptance. A reported rejection is not automatically a mathematically false proof. Fault records do not represent every retry. A later recheck after publication cannot be used to calculate pre-publication latency. Missing remote records do not establish zero remote activity.

## Observed results for the selected day

- 1,554 distinct batch verdict records: 1,024 accepted, 501 rejected, 29 fault. All 24 hours contain at least one observation. This is not a completeness guarantee; rolling retention and gaps between snapshots can omit records.
- 1,016 batch records lack exact file classification. 541 identified unique definitive proof revisions, 537 accepted, including seven selected individual check logs; 14 selected main publication records (11 additions, three modifications).
- 13 exact-head acceptance-to-publication links, selected publication cohort. One confirmed publication could not be linked to an earlier observed acceptance.
- Seven individual checker durations in the selected day: median 18.33 s, P95 80.908 s. Across all nine individual checks including two preceding-day records: median 20.52 s, P95 138.544 s.
- Median acceptance-to-publication 5,940.912 s, P95 22,079.345 s, n=13. Median PR creation-to-publication 10,475 s, P95 27,469.2 s, n=13. PR creation is a proxy for original filing, not necessarily the submission time of the exact head after edits.
- The selected individual samples are biased towards accepted/merged work. The observed identified proof revisions are not a denominator for a platform acceptance or fault rate. No aggregate production throughput, utilization, queue size or cost rate is claimed.

## Validation and release boundary

28/28 local regression tests passed when `LTS_REAL_CENSUS_ZIP` points to the original 27.8 MB census archive. Includes actual archive replay, overlap deduplication, malicious/untrusted run and run ID mismatch refusal, atomic rejection of corrupt JSONL, and expanded archive cap. The default suite can run 27 tests plus one explicit skip without the original archive. Chromium rendered the dashboard using its self-contained HTML in memory (file URL navigation was restricted by the environment). Desktop 1440 px and mobile 393 px viewports passed 24-hour counts, all-data totals, custom time windows, reset, filtered CSV export and page overflow checks. A mobile overflow found during testing was corrected.

Live raw REST call from the runtime: one bounded attempt failed DNS resolution before obtaining a response. Connector retrieval of actual artifacts and logs succeeded; that does not prove direct REST adapter networking in a hosted runner. `skopf87/LTS-Performance-Observatory` returned 404; the GitHub connector cannot create repositories. The manual read-only Actions workflow is supplied but has not run on GitHub. No production writes, deployments, or benchmark workloads were performed. Publication completeness and remote/site lane reconciliation remain open.
