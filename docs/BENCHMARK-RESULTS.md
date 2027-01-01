# Independent benchmark results

Date: 2026-12-31. Actual-code and Lean baseline: `5ba4fba9a1fb1114bb0c3d78f2c9ddc8853343e5`. Lean v4.33.1; Formal Conjectures `9097e2f90e66d2f6244209cb1c07f7120d17ec53`; Mathlib `0df444a360eaa60ab8c11dca51a86af692955474`.

## Evidence levels

- Synthetic mechanism: local model of an optimization, not original PR code.
- Actual code fixture: original or explicitly adapted source, controlled inputs; external operations may be mocked.
- Real dependency/toolchain: pinned real software with controlled proofs.
- Production: representative operational measurements, not yet established.

## Results ready for maintainer discussion

### #329372 — Mathlib metadata

Real Mathlib: Git metadata 601,033,711 → 29,236,744 bytes; compressed .git-only archive 590,750,130 → 28,506,011 bytes (95.17% reduction). One pair. Local extraction 0.7222 → 0.0382 s. Compaction 7.47 s. Pinned revision preserved; all 8,993 Lake build jobs up to date. No full cache or hosted transfer measurement. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249).

### #407911 + #407913 — receipt history and filtering

Five repetitions per configuration; 2,500 synthetic Git commits, 52,500 receipts, 200 claims. Actual original patches. External claim/Git checks mocked.

| Variant | Median s | P95 s | Median paired reduction |
|---|---:|---:|---:|
| Baseline | 9.4475 | 9.4679 | — |
| History only | 5.1700 | 5.2078 | 45.27% |
| Filter only | 5.2869 | 5.3172 | 43.96% |
| Both | 0.8249 | 0.8373 | 91.29% |

All receipt bytes and decisions matched. Combined bootstrap interval 91.12–91.59%, conditional on five fixture pairs, not production uncertainty. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52982482317). Separate isolated filtering: 14.384 → 0.675 s with 150,000 receipts, duplicate conflict refusal preserved; [receipt job](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52978114695/job/164030302259).

### #344302 — prerequisite reuse

Merged, opt-in at pinned baseline. Actual upstream store, bwrap sandbox, kernel replay and two-module controlled chain; three paired builds. Cold 10.508 s, warm 3.340 s (68.21% paired reduction). Cache fill including replay 32.459 s, subsequent overlay 0.259 s. Valid fixtures compiled, invalid ones rejected, identical axiom reports. Approximate break-even five warm-equivalent checks assuming similar build savings, no additional auditing costs; not an observed production threshold. Direct Lake/Lean test, not full check.sh pipeline. 48/48 mock correctness tests also passed. [Real Lean](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249), [correctness](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984074841).

### #311061 — commit graph

50,000-commit fixture: 6.486 s baseline, 6.596 s original shallow patch, 1.676 s complete treeless alternative (73.87% paired reduction). Git returned 0 but created no graph in the genuinely shallow case. Complete history adds older ancestors; actual batch_heads.py describe/files decisions changed. Do not deploy alternative unchanged. Network transfer costs, merge-ref/cached routes, production semantics not validated. [Diagnostic](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52978874559), [routing](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52981757805).

## Remaining findings

- #401590: baseline and patched integration suite plus additional mixed delta test passed. Whole-suite median 4.584 → 4.702 s; three pairs, no reliable performance gain. Fixed delays and small workloads. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52982482317).
- #188728: large synthetic index workloads showed ~99% reduction; original patch integration pending. [Scaling](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52974112117).
- #162891: existing upstream selective staging uses actual Lean import parser with full-copy fallback. 10,002 → 2 files; 0.582 → 0.579 s medians, five pairs, paired reduction −0.57%, inconclusive. Source bytes matched. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52984971249).
- #161905: current prepare() already rejects duplicates before full staging. Reconstructed eager-copy baseline vs existing current behavior, 40,000 files, five pairs, 0.5501 → 0.0693 s, 87.36% paired reduction; identical rejection verdict. Not an additional available gain on current upstream. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52986340612).
- #164271: old patch incompatible. Adapted opt-in fetch function, 8,000 refs, 85 simulated seconds/chunk; first return 1,700 → 85 simulated seconds with 7,600 remaining. Disabled and census outputs identical. No actual network or worker-loop throughput measured. [Run](https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52986340612).

## Interpretation

No cumulative speedup is established. Results are fixture-specific, and small sample bootstrap intervals are descriptive. All source and workflows are retained in this repo; historical Actions artifacts may expire. See the roadmap for representative combined and production measurement.

## Combined and historical evaluation

See [maintainer evaluation](MAINTAINER-EVALUATION.md) for verified phases 8.5–8.7, replay selection and operational coverage. Phase 8.8 real-toolchain results pending at publication.
