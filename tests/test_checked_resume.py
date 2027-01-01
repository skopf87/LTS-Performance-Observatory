import unittest
from dataclasses import replace
from observatory.checked_resume import Review, Receipts, Turn


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.r = Review(
            1, "head", "file", (("dep", "1"),), "cat", "flag", "policy", "lean"
        )
        self.s = Receipts(":memory:")
        self.addCleanup(self.s.db.close)
        self.s.validate(self.r, 0, lambda r: True)

    def test_closure(self):
        for k in (
            "head",
            "proof",
            "dependencies",
            "catalogue",
            "flags",
            "policy",
            "toolchain",
        ):
            changed = replace(
                self.r, **{k: (("dep", "2"),) if k == "dependencies" else "other"}
            )
            with self.assertRaises(ValueError):
                self.s.validate(changed, 1, lambda r: False)
            self.assertEqual(self.s.validate(self.r, 1, lambda r: True), "checked")
        with self.assertRaises(ValueError):
            self.s.validate(replace(self.r, dependencies=()), 2, lambda r: True)

    def test_expiry(self):
        self.assertEqual(self.s.validate(self.r, 599, None), "reused")
        self.assertEqual(self.s.validate(self.r, 600, lambda r: True), "checked")
        self.assertEqual(self.s.validate(self.r, 500, lambda r: True), "checked")

    def test_unknown(self):
        t = Turn(0, 600).defer(1, "unknown", tip="candidate")
        self.assertEqual(t.decision(6), "reconcile")
        self.assertEqual(t.decision(6, tip_in_main=True), "already landed")
        self.assertEqual(t.decision(6, tip_in_main=False), "hold")
        self.assertEqual(
            t.decision(
                6, tip_in_main=False, current=True, reserved=True, inputs_valid=True
            ),
            "prepare on fresh main",
        )

    def test_retry(self):
        t = Turn(0, 600).defer(0, "fetch429")
        self.assertEqual(t.ready, 60)
        t = t.defer(60, "push429", 300)
        self.assertEqual(t.decision(359), "release")
        self.assertEqual(t.decision(360), "hold")
        self.assertEqual(t.decision(600), "expired")
        with self.assertRaises(ValueError):
            t.defer(360, "policy")
