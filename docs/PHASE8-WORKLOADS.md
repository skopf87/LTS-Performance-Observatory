# Phase 8.3–8.5

8.3: combined serial component fixture 7.787 → 0.827 s (89.36% paired reduction), 5 pairs; import 8 reports, zero warnings. Runs 52988388064 and 52988580480.

8.4–8.5: three independent real-toolchain jobs with 8 submissions per arm, including two deliberately invalid proofs. Unrelated groups (8 unique), mixed (4 of 8 share one chain), shared (8 same chain). Actual upstream prerequisite overlay with sandbox and kernel replay. Include cache creation, copy, build and proof time, validate verdict and axiom equality. Report actual observed cache module hits and fixture throughput, not production throughput. Baseline first, one pair per scenario: order bias and uncertainty remain. No worker concurrency yet; 20/50-submission workloads deferred until pilot results justify cost.
