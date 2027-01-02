"""Paired runs of the real Git benchmark, and their comparison with the model.

run:     python -m observatory.publisher_campaign run reference 2000 2001 --out rows.jsonl
collect: python -m observatory.publisher_campaign collect rows-or-job-logs... --out DIR
Every row is also printed as `ROW {json}`, so a job log alone is enough to rebuild the data.
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
from pathlib import Path

from .landing_model import synthetic, times
from .landing_sim import simulate
from .publisher_bench import bench
from .publisher_cases import ARMS, bench_spec
from .publisher_experiments import interval, model

HORIZON, SCALE = 7200, 60
BENCH_ARMS = ("distributed", "single_serial", "single_cap12", "single")
CASES = {
    "reference": dict(rate=22),
    "rate_88": dict(rate=88),
    "machines_4": dict(rate=22, machines=4),
    "refusals": dict(rate=22, read_refusal=0.1, write_refusal=0.1),
    "outage": dict(rate=22, outage=(3600, 3900), lost_answer=0.1),
    "blackout": dict(rate=22, blackouts=((3600, 3900),)),
}
COMPARED = ("published", "groups", "reads", "pushes", "races", "hangs", "restricted_wait", "lane_landings")
SAFETY = ("duplicates", "stale", "unconfirmed", "false_claims")


def setting(case, seed, m, horizon=HORIZON):
    plan, world = synthetic(seed, m, horizon=horizon, **CASES[case])
    return plan, world, times(m)


def trial(case, arm, seed, m, horizon=HORIZON, scale=SCALE):
    plan, world, t = setting(case, seed, m, horizon)
    architecture, spec = bench_spec(plan, world, t, arm, seed, scale, m["check_median_s"], case)
    return dict(bench(architecture, spec), arm=arm)


def modelled(case, arm, seed, m, horizon):
    plan, world, t = setting(case, seed, m, horizon)
    architecture, options = ARMS[arm]
    r = simulate(architecture, plan, world, t, seed, recheck_s=m["check_median_s"], **options)
    return dict(r, races=r["races_internal"] + r["races_external"])


def rows_from(paths):
    rows = {}
    for path in paths:
        for line in Path(path).read_text().splitlines():
            if "ROW {" in line:
                r = json.loads(line[line.index("ROW {") + 4:])
                rows[r["case"], r["arm"], r["seed"]] = r
    return [rows[k] for k in sorted(rows)]


def collect(rows):
    m, out = model(), {}
    for case in sorted({r["case"] for r in rows}):
        cell = {a: {r["seed"]: r for r in rows if r["case"] == case and r["arm"] == a} for a in BENCH_ARMS}
        seeds = sorted(set.intersection(*(set(v) for v in cell.values() if v)))
        out[case] = dict(seeds=seeds, arms={})
        for arm, by_seed in cell.items():
            if not by_seed:
                continue
            sim = {s: modelled(case, arm, s, m, by_seed[s]["horizon"]) for s in seeds}
            e = dict(git={}, model={}, model_minus_git={}, vs_distributed={})
            for k in COMPARED:
                real, made = [by_seed[s][k] for s in seeds], [sim[s][k] for s in seeds]
                if None in real + made:
                    continue
                e["git"][k], e["model"][k] = statistics.mean(real), statistics.mean(made)
                d = [x - y for x, y in zip(made, real)]
                e["model_minus_git"][k] = dict(mean=statistics.mean(d), ci95=interval(d))
                if arm != "distributed":
                    d = [by_seed[s][k] - cell["distributed"][s][k] for s in seeds]
                    e["vs_distributed"][k] = dict(mean=statistics.mean(d), ci95=interval(d), share_better=sum(x > 0 for x in d) / len(d))
            done = sum(by_seed[s]["published"] for s in seeds)
            e["reads_per_batch_pooled"] = sum(by_seed[s]["reads"] for s in seeds) / max(1, done)
            e["safety"] = {k: sum(by_seed[s][k] for s in seeds) for k in SAFETY}
            e["cost"] = {k: statistics.mean(by_seed[s][k] or 0 for s in seeds) for k in ("http", "bytes_in", "bytes_out", "client_cpu_s", "server_cpu_s", "peak_rss_kb", "queue_bytes", "handoff_bytes", "handoff_ms_p50", "handoff_ms_p95", "fetch_ms_p50", "push_ms_p50", "chain_ms_p50", "late_ops", "timed_ops", "rechecks", "lost_checks")}
            e["recover_ms"] = [x for s in seeds for x in by_seed[s]["recover_ms"]]
            out[case]["arms"][arm] = e
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="do", required=True)
    r = sub.add_parser("run")
    r.add_argument("case", choices=CASES)
    r.add_argument("seeds", type=int, nargs="+")
    r.add_argument("--arms", nargs="+", default=BENCH_ARMS)
    r.add_argument("--out", type=Path)
    c = sub.add_parser("collect")
    c.add_argument("paths", nargs="+")
    c.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.do == "run":
        m = model()
        where = dict(git=subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.split()[-1], python=platform.python_version(), cpus=os.cpu_count())
        for seed in a.seeds:
            for arm in a.arms:
                row = "ROW " + json.dumps(dict(trial(a.case, arm, seed, m), environment=where))
                print(row, flush=True)
                if a.out:
                    with a.out.open("a") as f:
                        f.write(row + "\n")
        return
    rows = rows_from(a.paths)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "git-trials.jsonl").write_text("".join("ROW " + json.dumps(r) + "\n" for r in rows))
    (a.out / "git.json").write_text(json.dumps(collect(rows), indent=1) + "\n")
    bad = {k: sum(r[k] for r in rows) for k in SAFETY}
    print(len(rows), "trials", bad)
    raise SystemExit(any(bad.values()))


if __name__ == "__main__":
    main()
