# Phase 8.5.1 — fixture diagnosis

Initial matrix run: https://github.com/skopf87/LTS-Performance-Observatory/actions/runs/52988897536

All 48 original checks matched expected outcomes, but reuse unexpectedly fell back on indices 4–7 in every scenario. The pinned upstream proof_checkout.py lint_prerequisites loop recognizes reduction hypotheses matching H[1-4] only. Our fixture generated H1 through H8, so H5–H8 did not resolve the parent reduction. This is a fixture defect, not evidence of an upstream store defect. The original measurements remain archived but must not be used to estimate corrected cache utilization.

Correction: generate H1–H4 repeatedly, modeling repeated submissions to valid paths. Verify all paths with the actual pinned upstream resolver before measuring. Treat any unexpected missing source as a blocked benchmark. Keep the actual store, kernel audit, ordinary Lake trace checks and invalid-proof controls unchanged. Run two paired serial workloads in alternating order; clear the store between arms. Keep first-fill cost in the total. Move private build staging to the same filesystem as the Lean project.

Acceptance: identical valid/invalid verdicts and axiom reports, no missing-source fallback, explicit cache hit/build counts, individual pair timings and fixture throughput. Two pairs are descriptive only. Repeated paths are not distinct published proofs; no production throughput claim.
