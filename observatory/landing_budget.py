"""Replay only trials stopped by the conservative 600s batch read ceiling."""

import csv
import sys
from pathlib import Path

from .landing_lab import laboratory, require
from .landing_summary import audit, read, summary


def normalize(folder):
    rows = read(folder / "trials.csv")
    audit(rows)
    extra = []
    for i, trial in enumerate(rows):
        if trial["reason"] != "read_budget":
            continue
        require(trial["policy"] == "batch", trial)
        with laboratory(trial["size"]) as lab:
            result = lab.trial(trial["case"], trial["seed"], "batch", read_budget=1800)
            require(result["trace"].startswith(trial["trace"]), result)
            extra.append(result)
            rows[i] = result
    with (folder / "budget1800.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(extra)
    print(len(extra), "local replays of read-budget stops")


def effective(folder):
    rows = read(folder / "trials.csv")
    key = lambda t: (t["case"], t["seed"], t["size"])
    extra = {key(t): t for t in read(folder / "budget1800.csv")}
    for i, trial in enumerate(rows):
        if trial["reason"] == "read_budget":
            replacement = extra.pop(key(trial))
            require(replacement["trace"].startswith(trial["trace"]), trial)
            rows[i] = replacement
    require(not extra, "unmatched overrides")
    audit(rows)
    return rows


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    normalize(folder)
    metrics = list(summary(effective(folder)))
    with (folder / "workflow-summary.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=metrics[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(metrics)
