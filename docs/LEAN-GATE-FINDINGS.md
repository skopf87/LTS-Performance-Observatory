# Lean gate findings (pinned 5ba4fba9a1fb1114bb0c3d78f2c9ddc8853343e5)

- #162891: checker already implements selective staging using Lean.Elab.parseImports via tools/oma_stage.lean, with full-copy fallback for parser errors/collisions. Do not replace it with old regex parser. Measure current selective vs forced full staging, including fallback, using real Lean.
- #161905: current prepare() already rejects duplicates before hard-linking tools/data and the complete library fallback. Preserve ls-tree/defer semantics, credit/source header checks and proposal staging. Benchmark existing behavior against reconstructed pre-optimization mechanism, not old patch.
- #164271: patch stale; current fetch_batch_refs has bounded timeouts, worker/census filters, variable chunk size and fallback. Requires a fresh design and worker scheduling equivalence test before porting.
- #344302: first mock suite 43/48 passed, five missing-file errors. Add tools/batch_pr.sh, tools/site_batch.sh and two workflow YAML files; rerun.
- #329372: patch applies. Test exact compaction block on a synthetic Git package; real Lake readiness/restore still required.
