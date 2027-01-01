# Security and data handling

This is a public research repository. Do not put credentials, private submissions, personal data or unrestricted logs into fixtures, issues, artifacts or commits.

- Collector authentication is optional and read-only; use environment variables or GitHub Actions secrets, not committed values.
- The collector uses bounded GET requests and strips authorization on cross-host redirects.
- Benchmarks use controlled inputs and pinned source, not arbitrary contributor proof execution. Real prerequisite builds retain upstream sandbox and replay checks.
- Historical excerpts are selected public-upstream workflow observations, including public PR IDs, commit hashes, paths, verdicts and timestamps. Coverage is incomplete.
- Public availability is not a blanket license for arbitrary redistribution. Review new sources and minimize excerpts. Original PR patches are retained for reproducibility; consult upstream licensing before reuse.
- The initial manual review inspected the current tree inventory and credential-related files and a sample archive. No credential-shaped values were found in that sample. This is not a full historical scan or privacy certification.
- The repository audit workflow checks reachable Git objects, current files and the local SQLite bytes for common secret patterns and sensitive filenames, reporting locations and rule names without printing matched values. Binary/compressed objects and custom credential formats may evade detection; workflow logs, external artifacts and unreachable server objects are outside its scope.

If you discover a possible credential, do not paste it publicly. Notify the repository owner privately through an appropriate contact method and revoke/rotate the affected credential. Deleting a file alone does not remove a secret from history.

Scheduled upstream collection and load tests must comply with [upstream access and load policy](docs/UPSTREAM-ACCESS.md).
