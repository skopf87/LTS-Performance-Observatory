# LTS Performance Observatory

Read-only performance telemetry and benchmarking for [Left to Solve](https://github.com/lefttosolve2/open-math-agents).

## Import v0.2

This repository is initialized for the tested v0.2 project. The full project archive has not yet been transferred. It contains the Python collector, SQLite event store, historical evidence, dashboard, regression tests and bounded collection workflow.

To populate the repository, upload the original `LTS-Performance-Observatory-v0.2.zip` at the repository root. The archive SHA-256 is `e2fb715144ac80b30992ed2067a3256526927b5e21d9a35ab1bac55c7314df91`.

Alternatively extract the archive locally, then copy the contents of the inner `LTS-Performance-Observatory` folder into a clone of this repository, commit and push. The project's own README replaces this temporary initialization file.

## Historical pilot

The v0.2 archive includes 14 census archives' selected evidence, 1,554 distinct batch verdict records, nine selected individual proof checks, 14 confirmed proof publications and 13 CI job observations. These are bounded observations, not complete platform throughput. The archive passed 28 offline regression tests before publication; hosted collection and full coverage remain to be verified.

No upstream writes or production benchmarks are performed by this project.
