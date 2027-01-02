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
from multiprocessing import Pool
from pathlib import Path

from .landing_model import synthetic, times
from .landing_sim import simulate
from .publisher_bench import bench
from .publisher_cases import ARMS, bench_spec, same_machines
from .publisher_experiments import model, paired

HORIZON, SCALE = 4 * 3600, 60
DRAWS = 40  # model runs per Git trial: same arrivals, pushes and hangs, other service times and touched plans
BENCH_ARMS = ("distributed", "distributed_all", "single_cap12", "single", "single_all_split")
CASES = {
    "reference": dict(rate=22),
    "rate_88": dict(rate=88),
    "refusals": dict(rate=22, read_refusal=0.1, write_refusal=0.1),
    "outage": dict(rate=22, outage=(7200, 9000), lost_answer=0.1),
    "blackout": dict(rate=22, blackouts=((7200, 7500),)),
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


def modelled(case, arm, seed, m, horizon, draw=None):
    plan, world, t = setting(case, seed, m, horizon)
    architecture, options = ARMS[arm]
    r = simulate(architecture, same_machines(architecture, plan), world, t, seed if draw is None else seed * 1000 + draw, recheck_s=m["check_median_s"], **options)
    return dict(r, races=r["races_internal"] + r["races_external"])


def expected(job):
    """The model's mean over DRAWS runs on the input of one Git trial, and its single run with the trial's own seed.

    Two single runs on the same input differ by chance alone (a publisher's landed batches by about 17),
    so one model run against one Git run mostly compares noise.
    """
    case, arm, seed, horizon = job
    m = model()
    runs = [modelled(case, arm, seed, m, horizon, j) for j in range(DRAWS)]
    return {k: statistics.mean(r[k] for r in runs) for k in COMPARED if all(r[k] is not None for r in runs)}, modelled(case, arm, seed, m, horizon)


def rows_from(paths):
    rows = {}
    for path in paths:
        for line in Path(path).read_text().splitlines():
            if "ROW {" in line:
                r = json.loads(line[line.index("ROW {") + 4:])
                rows[r["case"], r["arm"], r["seed"]] = r
    return [rows[k] for k in sorted(rows)]


def collect(rows):
    jobs = sorted({(r["case"], r["arm"], r["seed"], r["horizon"]) for r in rows})
    with Pool() as pool:
        made_by = {j[:3]: v for j, v in zip(jobs, pool.map(expected, jobs, chunksize=1))}
    out = {}
    for case in sorted({r["case"] for r in rows}):
        cell = {a: {r["seed"]: r for r in rows if r["case"] == case and r["arm"] == a} for a in BENCH_ARMS}
        seeds = sorted(set.intersection(*(set(v) for v in cell.values() if v)))
        out[case] = dict(seeds=seeds, arms={})
        for arm, by_seed in cell.items():
            if not by_seed:
                continue
            sim, single = ({s: made_by[case, arm, s][i] for s in seeds} for i in (0, 1))
            e = dict(git={}, model={}, model_minus_git={}, one_draw_minus_git={}, vs_distributed={}, vs_all={})
            for k in COMPARED:
                real, made = [by_seed[s][k] for s in seeds], [sim[s].get(k) for s in seeds]
                if None in real + made:
                    continue
                e["git"][k], e["model"][k] = statistics.mean(real), statistics.mean(made)
                e["model_minus_git"][k] = paired({s: sim[s] for s in seeds}, by_seed, k)
                e["one_draw_minus_git"][k] = paired({s: single[s] for s in seeds}, by_seed, k)
                for name, base in (("vs_distributed", "distributed"), ("vs_all", "distributed_all")):
                    if arm not in ("distributed", base):
                        e[name][k] = paired(by_seed, cell[base], k)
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
