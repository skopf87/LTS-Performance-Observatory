# Single publisher benchmark: data and reproduction

[Report](../../docs/SINGLE-PUBLISHER-REPORT.md) · [Dashboard page](https://skopf87.github.io/LTS-Performance-Observatory/publisher.html) · [Recovery tests](../../docs/SINGLE-PUBLISHER.md)

Everything needed to rebuild the results is in this repository. Nothing depends on Actions artifacts.

| Path | What | Kind of evidence |
|---|---|---|
| `calibration/landing-53157679363.json`, `calibration/landing-53168461729.json` | Landing events of two public workflow runs, reduced to types, times, pull request numbers and refusal classes | Historical observation |
| `calibration/main-pushes.json` | Every change of `main` in both windows: time, kind, class where known | Historical observation |
| `calibration/observations.json` | Measured and reconstructed quantities, each labelled | Historical observation and reconstruction |
| `calibration/model.json` | Inputs of the model: resampled observations, reconstructions, assumptions | Model input |
| `results/backtest.json`, `backtest-trials.csv.gz` | Both runs replayed through the model | Simulation |
| `results/tuning.csv` | Grid over group size, wait and planners, seeds 0–39 | Simulation |
| `results/cases.json`, `cases-trials.csv.gz` | All scenarios, seeds 1000–1199 | Simulation |
| `results/criteria.json` | Stop rules for a pilot, 200 simulated days per design | Simulation |
| `results/git-trials.jsonl`, `git.json` | Paired runs with real Git processes, seeds 2000–2011 | Local Git measurement |
| `recovery/` | Process kills and refusals against the durable queue | Local Git measurement |
| `trace-53157679363.json` | Input of the first replay (`observatory/publisher_replay.py`), kept unchanged | Historical observation |

## Reproduce

Python 3.12 or newer and Git with `git-http-backend`, no other packages. All servers bind to 127.0.0.1.

```sh
python -m observatory.landing_calibration --help              # observations.json
python -m observatory.landing_model --check                   # model.json is what the code derives
python -m observatory.publisher_experiments backtest          # about 10 s on 4 cores
python -m observatory.publisher_experiments tune --seeds 40   # about 1 min
python -m observatory.publisher_experiments cases             # about 15 min
python -m observatory.publisher_experiments criteria          # about 1 min
python -m observatory.publisher_campaign run reference 2000 --out rows.jsonl   # 20 min: 5 arms, 4 min each
python -m observatory.publisher_campaign collect rows.jsonl --out /tmp/git
python -m observatory.publisher_recovery /tmp/recovery --random 300
python -m observatory.publisher_page --check                  # tables, figures and page match the data
python -m unittest discover -s tests
```

The simulation is deterministic: the same seed gives the same row. Real Git runs depend on process scheduling, so single rows differ between machines; compare means over seeds. Compressed `.csv.gz` files may differ in bytes between zlib versions; compare their content. The whole Git campaign is the manual workflow `phase15-git.yml`. Each row is printed in its job log as `ROW {json}`, and `collect` accepts such logs.

The historical extract came from one bounded capture of 89 REST requests (see [access policy](../../docs/UPSTREAM-ACCESS.md)). Do not repeat it for reproduction.
