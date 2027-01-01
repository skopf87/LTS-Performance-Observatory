"""Audit the recorded traces before reporting any aggregate."""

import csv
import math
import statistics
import sys
from itertools import product
from pathlib import Path

from .landing_lab import CASES, POLICIES, SEEDS, SIZES, require


def read(path):
    with path.open() as stream:
        return [
            {
                k: (
                    v
                    if k in ("case", "policy", "trace", "reason")
                    else float(v)
                    if k == "wall_ms"
                    else int(v)
                    if v
                    else None
                )
                for k, v in row.items()
            }
            for row in csv.DictReader(stream)
        ]


def audit(rows):
    seen = set()
    outcomes = {}
    for row in rows:
        case, policy, n, seed = key = tuple(
            row[k] for k in ("case", "policy", "size", "seed")
        )
        require(key not in seen, key)
        seen.add(key)
        ok = row["reason"] == "landed"
        faults = row["trace"].split()
        types = "".join(x[0] for x in faults)
        times = [int(x[1:]) for x in faults]
        elapsed = row["wait_s"]
        require(times == sorted(times) and all(0 <= t <= elapsed for t in times), key)
        require(row["wall_ms"] > 0 and row["landed"] == n * ok, key)
        require(row["refused"] == types.count("F") + types.count("P"), key)
        require(row["races"] == types.count("R"), key)
        require(row["push"] == types.count("P") + types.count("R") + ok, key)
        require(
            row["probe"]
            == (row["push"] - ok if policy == "batch" else 0) + types.count("A"),
            key,
        )
        require(row["http"] >= sum(row[k] for k in ("fetch", "push", "probe")), key)
        require(
            row["recovery_s"] == (elapsed - times[-1] if ok and times else None), key
        )
        require(not ok or row["stale_pending"] == 0, key)
        expected = row["races"] if case.startswith(("dependency", "combined")) else 0
        require(row["rechecks"] + row["stale_pending"] == expected, key)
        require(row["invalidated"] == min(n, row["rechecks"]), key)
        require(
            row["git_ops"] >= row["push"] + row["fetch"] + row["probe"] + row["races"],
            key,
        )
        if case == "baseline":
            require(ok and elapsed == 0 and not faults and row["push"] == 1, key)
        if case == "lost_ack":
            require(ok and types == "A" and row["probe"] == row["push"] == 1, key)
        window = CASES[case][3]
        if window:
            require(all(t < window for t in times), key)
            require(not ok or elapsed >= window, key)
        require(
            row["after_window_s"] == (elapsed - window if ok and window else None), key
        )
        # Repeated sizes must not be treated as independent fault streams.
        result = (row["trace"], row["reason"], elapsed, row["push"], row["fetch"])
        require(outcomes.setdefault((case, policy, seed), result) == result, key)
    require(
        seen == set(product(CASES, POLICIES, SIZES, SEEDS)),
        "missing or unexpected rows",
    )
    for case, (rf, rp, rr, _, _) in CASES.items():
        first = [
            r["trace"][:1]
            for r in rows
            if r["case"] == case and r["policy"] == "shared" and r["size"] == 1
        ]
        if case.startswith(("fetch", "push", "race", "dependency")):
            require(
                first.count("F") == rf // 5
                and first.count("P") == rp // 5
                and first.count("R") == rr // 5,
                case,
            )


def percentile(values, frac):
    return sorted(values)[math.ceil(len(values) * frac) - 1] if values else ""


def summary(rows):
    for case, policy, n in product(CASES, POLICIES, SIZES):
        group = [
            r for r in rows if (r["case"], r["policy"], r["size"]) == (case, policy, n)
        ]
        good = [r for r in group if r["landed"]]
        waits = [r["wait_s"] for r in good]
        pending = [r for r in group if not r["landed"]]
        recovery = [r["recovery_s"] for r in good if r["recovery_s"] is not None]
        overshoot = [
            r["after_window_s"] for r in good if r["after_window_s"] is not None
        ]
        yield dict(
            case=case,
            policy=policy,
            size=n,
            groups=len(group),
            landed_groups=len(good),
            landed_prs=len(good) * n,
            pending_prs=len(pending) * n,
            wait_median_s=statistics.median(waits) if waits else "",
            wait_p95_s=percentile(waits, 0.95),
            stop_median_s=statistics.median(r["wait_s"] for r in pending)
            if pending
            else "",
            recovery_median_s=statistics.median(recovery) if recovery else "",
            overshoot_median_s=statistics.median(overshoot) if overshoot else "",
            wall_median_ms=round(statistics.median(r["wall_ms"] for r in group), 3),
            cold_restart_extra=sum(n - r["stale_pending"] for r in pending),
            **{
                k: sum(r[k] for r in group)
                for k in (
                    "fetch",
                    "push",
                    "probe",
                    "git_ops",
                    "http",
                    "refused",
                    "races",
                    "builds",
                    "invalidated",
                    "rechecks",
                    "stale_pending",
                )
            },
        )


def main(folder):
    rows = read(folder / "trials.csv")
    audit(rows)
    metrics = list(summary(rows))
    with (folder / "summary.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=metrics[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(metrics)
    print(len(rows), "validated trials;", len(metrics), "summary rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
