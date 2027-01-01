"""Small loopback regressions plus offline integrity checks on the full evidence."""

import csv
import unittest
from pathlib import Path

from observatory.landing_budget import effective
from observatory.landing_lab import SEEDS, hit, laboratory
from observatory.landing_summary import audit, read, summary

DATA = Path(__file__).resolve().parents[1] / "benchmarks/landing"


class LandingLabTests(unittest.TestCase):
    def test_rates(self):
        for slot in range(20):
            for rate in (10, 30, 70):
                self.assertEqual(
                    sum(hit(s, "race", slot, rate) for s in SEEDS), rate // 5
                )

    def test_loopback(self):
        with laboratory(2) as lab:
            self.assertTrue(lab.url.startswith("http://127.0.0.1:"))
            seed = next(s for s in SEEDS if hit(s, "race", 0, 30))
            for case in (
                "baseline",
                "lost_ack",
                "race30",
                "dependency30",
                "write180",
                "all60",
            ):
                a = lab.trial(case, seed, "shared")
                if case == "baseline":
                    self.assertEqual((a["landed"], a["push"], a["wait_s"]), (2, 1, 0))
                elif case == "lost_ack":
                    self.assertEqual((a["landed"], a["probe"], a["push"]), (2, 1, 1))
                elif case == "race30":
                    self.assertGreater(a["races"], 0)
                    self.assertEqual(a["rechecks"], 0)
                elif case == "dependency30":
                    self.assertEqual(a["rechecks"] + a["stale_pending"], a["races"])
                elif case == "write180":
                    self.assertEqual(
                        (a["refused"], a["wait_s"], a["landed"]), (4, 60, 0)
                    )
                else:
                    self.assertEqual((a["refused"], a["push"], a["landed"]), (10, 0, 0))
            with self.assertRaises(RuntimeError):
                lab.check(0, lab.initial["dep1"])

    def test_recorded_matrix(self):
        data = read(DATA / "trials.csv")
        audit(data)
        for group, name in [
            (data, "summary.csv"),
            (effective(DATA), "workflow-summary.csv"),
        ]:
            with (DATA / name).open() as stream:
                self.assertEqual(
                    list(csv.DictReader(stream)),
                    [{k: str(v) for k, v in entry.items()} for entry in summary(group)],
                )
        data[0]["landed"] = 0
        with self.assertRaises(RuntimeError):
            audit(data)

    def test_wall_control(self):
        with (DATA / "wall.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([int(x["window_s"]) for x in rows], [60, 180, 300])
        for row in rows:
            starts = list(map(float, row["push_start_s"].split()))
            self.assertEqual(len(starts), int(row["http429"]) + 1)
            self.assertLess(starts[-2], int(row["window_s"]))
            self.assertGreaterEqual(starts[-1], int(row["window_s"]))
            self.assertGreater(float(row["landed_s"]), starts[-1])
