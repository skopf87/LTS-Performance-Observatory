"""Optional real-time cross-check for the write-only blackout experiment (~7 min)."""

import csv
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from .landing_lab import laboratory, require


def probe(seconds):
    with laboratory(4) as lab:
        files = lab.initial.copy()
        tip = lab.base
        for i, (name, blob) in enumerate(lab.proofs.items()):
            lab.check(i, files[f"dep{i}"])
            files[name] = blob
            tip = lab.commit(files, name, tip, lab.heads[i])
        lab.refusals = lab.dropped = lab.http = 0
        rng = random.Random(0)
        times = []
        start = time.monotonic()
        for i in range(10):
            response = lab.network(
                False,
                "fetch",
                "-q",
                "--no-tags",
                lab.url,
                "+refs/heads/main:refs/lab/live",
            )
            require(
                not response.returncode
                and lab.git("rev-parse", "refs/lab/live") == lab.base,
                "unexpected base",
            )
            elapsed = time.monotonic() - start
            times.append(round(elapsed, 3))
            denied = elapsed < seconds
            response = lab.network(
                denied, "push", "-q", lab.url, tip + ":refs/heads/main"
            )
            if not denied:
                require(response.returncode == 0, response.stderr)
                break
            time.sleep(min(120, 10 * 2**i) + rng.randrange(6))
        total = time.monotonic() - start
        require(
            lab.git("rev-parse", "main", repo=lab.remote) == tip
            and lab.files(tip, lab.remote) == files
            and lab.refusals == len(times) - 1,
            times,
        )
        return [
            seconds,
            lab.refusals,
            " ".join(map(str, times)),
            round(total, 3),
            round(total - seconds, 3),
        ]


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(
            ["window_s", "http429", "push_start_s", "landed_s", "after_window_s"]
        )
        for row in pool.map(probe, [60, 180, 300]):
            out.writerow(row)
            sys.stdout.flush()
