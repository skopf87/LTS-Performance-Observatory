"""Phase 15.8.3 and 15.8.4: screening, tuning, saturation and ablation on the calibrated model.

Every pair shares one world (seed) and one batch stream. Tuning seeds (0-99) choose the
publisher's grouping; all reported numbers use other seeds (1000 upwards).
Intervals are 95 % bootstrap intervals over seeds of the mean paired difference; they
express the spread of the model, not the error of its assumptions.
"""

import argparse
import csv
import json
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from .landing_model import DATA, HOLDOUT, REFERENCE, replay, synthetic, times
from .landing_policy import Rules
from .landing_sim import simulate
from .publisher_cases import ARMS, same_machines

OUT = DATA.parent / "results"
MAIN = ("distributed", "distributed_keep", "single_serial", "single_cap12", "single", "single_all", "single_all_split")
SPLIT = ("distributed_split", "single_split")
METRICS = (
    "arrived", "published", "batches_hour", "groups", "groups_hour", "group_mean", "reads", "reads_per_batch", "reads_per_landing",
    "pushes", "races_internal", "races_external", "hangs", "write_refusals", "read_refusals", "abandoned_groups", "lost_checks",
    "rechecks", "wait_p50", "wait_p95", "wait_p99", "restricted_wait", "restricted_p95", "landing_busy", "checker_blocked",
    "queue_end", "queue_growth_hour", "late_batches_hour", "lane_landings", "lane_wait_p50", "lane_wait_p95",
)
HOUR = 3600


def model():
    return json.loads((DATA / "model.json").read_text())


def cases():
    """name -> (world options, time options, rule changes for every arm, arms)."""
    c = {"reference_rate": (dict(rate=22), {}, {}, MAIN + SPLIT)}
    c["busy_checkers"] = (dict(rate=None), {}, {}, MAIN)
    for n in (1, 4, 10, 13, 14, 20):
        c[f"machines_{n}"] = (dict(rate=None, machines=n), {}, {}, MAIN if n > 1 else MAIN[:2])
    for g in (45, 93, 180):
        c[f"outside_{g}"] = (dict(rate=22, outside_gap=g), {}, {}, MAIN)
    for p in (0, 10, 30):
        c[f"fetch_refusal_{p}"] = (dict(rate=22, read_refusal=p / 100), {}, {}, MAIN)
        c[f"push_refusal_{p}"] = (dict(rate=22, write_refusal=p / 100), {}, {}, MAIN)
    for s in (60, 180, 300):
        c[f"blackout_{s}"] = (dict(rate=22, blackouts=((2 * HOUR, 2 * HOUR + s),)), {}, {}, MAIN)
        c[f"outage_{s}"] = (dict(rate=22, outage=(2 * HOUR, 2 * HOUR + s)), {}, {}, MAIN)
    for g in (1, 4, 8, 16, 32):
        c[f"group_max_{g}"] = (dict(rate=22), {}, dict(group_max=g), MAIN)
    for w in (0, 30, 60, 120, 300, 900):
        c[f"group_wait_{w}"] = (dict(rate=22), {}, dict(group_wait=w), MAIN)
    for r in (22, 44, 88, 176, 352, 704):
        c[f"rate_{r}"] = (dict(rate=r), {}, {}, MAIN)
    # Longer runs for the question whether a backlog settles. 64: groups no run has shown yet.
    for r in (22, 44, 66, 88, 132, 176, 352):
        c[f"long_{r}"] = (dict(rate=r, horizon=12 * HOUR), {}, {}, MAIN + (SPLIT if r == 22 else ()))
        c[f"long_{r}_max64"] = (dict(rate=r, horizon=12 * HOUR), {}, dict(group_max=64), ("single_cap12", "single", "single_all", "single_all_split"))
    # What the answer depends on.
    for f in (0.1, 0.25, 0.5, 2):
        c[f"plan_time_x{f}"] = (dict(rate=22), dict(plan_scale=f), {}, MAIN)
    for s in (5, 10, 15, 20, 30, 45, 60):
        c[f"plan_per_member_{s}"] = (dict(rate=22), dict(plan_member=s), {}, MAIN)
        c[f"long_22_member_{s}"] = (dict(rate=22, horizon=12 * HOUR), dict(plan_member=s), {}, MAIN + SPLIT)
    c["plan_holdout"] = (dict(rate=22), dict(plan_holdout=True), {}, MAIN)
    for s in (300, 1800, 7200):
        c[f"long_outage_{s}"] = (dict(rate=22, horizon=12 * HOUR, outage=(4 * HOUR, 4 * HOUR + s)), {}, {}, MAIN)
    c["no_touch"] = (dict(rate=22, touch=0.0), {}, {}, MAIN)
    c["claims_touched"] = (dict(rate=22, touch_claims=True), {}, {}, MAIN)
    c["no_hangs"] = (dict(rate=22, hangs=None, write_hang=0.0), {}, {}, MAIN)
    c["stuck_reads"] = (dict(rate=22), dict(reads="git"), {}, MAIN)
    c["lanes_fixed"] = (dict(rate=22, lanes="fixed"), {}, {}, MAIN)
    c["no_outside"] = (dict(rate=22, outside_gap=None), {}, {}, MAIN)
    c["handoff_30"] = (dict(rate=None), dict(handoff=30), {}, MAIN)
    c["short_push"] = (dict(rate=22), dict(push_max=30), {}, MAIN)
    return c


def service(m, change):
    change = dict(change)
    scale, limit = change.pop("plan_scale", 1), change.pop("push_max", None)
    other = change.pop("plan_holdout", False)
    t = times(m, **change)
    if other:
        t = replace(t, plan_base=tuple(m["sensitivity_only"]["holdout_plan"]))
    if limit:
        t = replace(t, push=tuple(x for x in t.push if x <= limit), notice=tuple(x for x in t.notice if x <= limit))
    return replace(t, plan_base=tuple(x * scale for x in t.plan_base), replan=tuple(x * scale for x in t.replan))


def one(job):
    name, arm, seed = job
    m = model()
    if name.startswith("replay_"):
        plan, world = replay(int(name[7:]), seed, m)
        t, change = times(m, reads="git" if name == f"replay_{REFERENCE}" else "rest"), {}
    else:
        options, service_change, change, _ = cases()[name]
        plan, world = synthetic(seed, m, **options)
        plan = same_machines(ARMS[arm][0], plan)
        t = service(m, service_change)
    architecture, o = ARMS[arm]
    o = dict(o, rules=replace(o["rules"], **change))
    return dict(case=name, arm=arm, seed=seed, **{k: v for k, v in simulate(architecture, plan, world, t, seed, recheck_s=m["check_median_s"], **o).items() if k in METRICS})


def grid_job(job):
    rate, planners, size, wait, seed = job
    m = model()
    plan, world = synthetic(seed, m, rate=rate)
    r = simulate("single", plan, world, times(m), seed, Rules(group_max=size, group_wait=wait), planners, m["check_median_s"])
    return dict(rate=rate, planners=planners, group_max=size, group_wait=wait, seed=seed, published=r["published"], restricted_wait=r["restricted_wait"], reads_per_batch=r["reads_per_batch"], landing_busy=r["landing_busy"])


def interval(values, seed=0, rounds=1000):
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(rounds))
    return [means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]]


LESS_IS_BETTER = {"reads", "pushes", "races", "hangs", "restricted_wait", "lost_checks"}


def paired(one, other, key):
    """Mean difference over common seeds. share_better: seeds in which `one` is better, ties not counted."""
    d = [one[s][key] - other[s][key] for s in one if s in other and one[s][key] is not None and other[s][key] is not None]
    sign = -1 if key in LESS_IS_BETTER else 1
    return dict(mean=statistics.mean(d), ci95=interval(d), share_better=sum(sign * x > 0 for x in d) / len(d))


def mean(rows, key):
    values = [r[key] for r in rows if r[key] is not None]
    return statistics.mean(values) if values else None


def summarise(rows):
    """Per case and arm: means, spread, and paired differences from the distributed arm."""
    table = {}
    for r in rows:
        table.setdefault(r["case"], {}).setdefault(r["arm"], {})[r["seed"]] = r
    out = {}
    for case, arms in table.items():
        out[case] = {}
        for arm, by_seed in arms.items():
            rs = list(by_seed.values())
            e = {k: mean(rs, k) for k in METRICS}
            published = sorted(r["published"] for r in rs)
            e["published_p5_p95"] = [published[int(0.05 * len(rs))], published[int(0.95 * len(rs)) - 1]]
            groups = sorted(r["groups"] for r in rs)
            e["groups_p5_p95"] = [groups[int(0.05 * len(rs))], groups[int(0.95 * len(rs)) - 1]]
            e["reads_per_batch_pooled"] = sum(r["reads"] for r in rs) / max(1, sum(r["published"] for r in rs))
            e["seeds"] = len(rs)
            for name, base in (("vs_distributed", "distributed"), ("vs_keep", "distributed_keep")):
                if arm not in (base, "distributed") and base in arms:
                    e[name] = {k: paired(by_seed, arms[base], k) for k in ("published", "reads", "restricted_wait", "groups", "lost_checks", "lane_landings", "late_batches_hour")}
            out[case][arm] = e
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("part", choices=("backtest", "tune", "cases"))
    p.add_argument("--seeds", type=int, default=200)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.jobs) as pool:
        if a.part == "tune":
            jobs = [(r, n, g, w, s) for r in (22, 44, 88, 176) for n in (0, 1, 2, 4, 8) for g in (1, 4, 8, 12, 16, 32, 64) for w in (0, 60, 120, 300, 900) for s in range(min(a.seeds, 100))]
            rows = list(pool.map(grid_job, jobs, chunksize=200))
            cells = {}
            for r in rows:
                cells.setdefault((r["rate"], r["planners"], r["group_max"], r["group_wait"]), []).append(r)
            table = [dict(zip(("rate", "planners", "group_max", "group_wait"), k)) | {x: round(mean(v, x), 3) for x in ("published", "restricted_wait", "reads_per_batch", "landing_busy")} for k, v in cells.items()]
            with (a.out / "tuning.csv").open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
                w.writeheader()
                w.writerows(table)
            for rate in (22, 44, 88, 176):
                print(rate, sorted((t for t in table if t["rate"] == rate), key=lambda t: -t["published"])[:4])
            return
        names = [f"replay_{REFERENCE}", f"replay_{HOLDOUT}"] if a.part == "backtest" else list(cases())
        jobs = [(n, arm, 1000 + s) for n in names for s in range(a.seeds) for arm in (MAIN if a.part == "backtest" else cases()[n][3])]
        rows = list(pool.map(one, jobs, chunksize=50))
    with (a.out / f"{a.part}-trials.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case", "arm", "seed", *METRICS], lineterminator="\n")
        w.writeheader()
        w.writerows({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()} for r in rows)
    (a.out / f"{a.part}.json").write_text(json.dumps(summarise(rows), indent=1) + "\n")
    print(a.part, len(rows), "trials")


if __name__ == "__main__":
    main()
