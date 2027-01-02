import tempfile
import unittest
from pathlib import Path

from observatory.publisher_recovery import campaign, run_scenario
from observatory.publisher_store import Corrupt, Fenced, Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "q.db"
        self.store = Store(self.path, create=True)
        self.addCleanup(self.store.close)

    def submit(self, pr=1, head="h1", **kw):
        return self.store.submit(pr, head, "p", "pb", "d", "db1", "c", 1.0, **kw)

    def test_submit_is_idempotent_and_oldest_first(self):
        self.assertTrue(self.submit(2, "b"))
        self.assertTrue(self.submit(1, "a"))
        self.assertFalse(self.submit(2, "b"))
        self.assertEqual([r["pr"] for r in self.store.ready(9, 5.0)], [2, 1])
        self.assertEqual(self.store.ready(9, 0.5), [])

    def test_interrupted_submit_leaves_nothing(self):
        def boom():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.submit(before_commit=boom)
        self.assertEqual(self.store.batches(), [])

    def test_stale_epoch_is_fenced_on_every_mutation(self):
        self.submit()
        old = self.store.acquire("a", 0, 10)
        self.assertIsNone(self.store.acquire("b", 5, 10))
        new = self.store.acquire("b", 11, 10)
        self.assertGreater(new, old)
        for call in (
            lambda: self.store.renew(old, 12, 10),
            lambda: self.store.begin_attempt(old, "x", "y", [1], 12),
            lambda: self.store.mark_unknown(old, 1),
            lambda: self.store.unresolved(old),
            lambda: self.store.resolve(old, 1, True, 12),
            lambda: self.store.adopt(old, 1, "y", 12),
            lambda: self.store.mark_recheck(old, 1),
            lambda: self.store.complete_recheck(old, 1, "db2", 12),
        ):
            with self.assertRaises(Fenced):
                call()
        self.assertEqual(self.store.counts()["ready"], 1)

    def test_begin_attempt_is_atomic(self):
        self.submit()
        epoch = self.store.acquire("a", 0, 10)
        with self.assertRaises(ValueError):
            self.store.begin_attempt(epoch, "x", "y", [1, 99], 1)
        self.assertEqual(self.store.counts()["ready"], 1)
        self.assertEqual(self.store.unresolved(epoch), [])

    def test_refused_returns_to_ready_and_recheck_replaces_evidence(self):
        self.submit()
        epoch = self.store.acquire("a", 0, 10)
        attempt = self.store.begin_attempt(epoch, "x", "y", [1], 1)
        self.store.resolve(epoch, attempt, False, 2)
        self.store.mark_recheck(epoch, 1)
        self.assertEqual(self.store.ready(9, 9), [])
        self.store.complete_recheck(epoch, 1, "db2", 3)
        row = self.store.ready(9, 9)[0]
        self.assertEqual((row["dep_blob"], row["checked_at"]), ("db2", 3))

    def test_damaged_queue_is_never_replaced(self):
        missing = self.path.with_name("missing.db")
        with self.assertRaises(Corrupt):
            Store(missing)
        self.assertFalse(missing.exists())
        empty = self.path.with_name("empty.db")
        empty.touch()
        with self.assertRaises(Corrupt):
            Store(empty)
        with self.assertRaises(FileExistsError):
            Store(empty, create=True)


class RecoveryTests(unittest.TestCase):
    def ok(self, name, **expected):
        result = run_scenario(name, 6)
        self.assertEqual(result["violations"], [], name)
        self.assertEqual(result["published"], 6, name)
        for key, value in expected.items():
            self.assertEqual(result[key], value, (name, key))
        return result

    def test_kill_after_record_and_after_push(self):
        self.ok("kill_after_record", kills=1)
        self.ok("kill_after_push", kills=1)

    def test_in_flight_push_applied_late_is_not_republished(self):
        self.ok("kill_in_flight_applied_late", kills=1, duplicates=0)

    def test_dependency_change_rechecks_only_affected(self):
        self.ok("dependency_change", rechecks=2)

    def test_paused_publisher_is_fenced(self):
        self.ok("paused_publisher_resumes_first", old_publisher_exit=4)

    def test_checker_killed_inside_submit(self):
        self.ok("checker_kill_in_submit", rows_after_kill=0, kills=1)

    def test_truncated_queue_fails_closed(self):
        result = run_scenario("queue_truncated", 6)
        self.assertEqual(result["violations"], [])
        self.assertEqual((result["publisher_exit"], result["pushes"]), (3, 0))

    def test_short_random_kill_campaign(self):
        summary, kills = campaign(8, seed=7)
        self.assertEqual(summary["violations"], [])
        self.assertEqual(summary["published"], summary["accepted"])
        self.assertGreater(len(kills), 0)


class NegativeControls(unittest.TestCase):
    """Each unsafe publisher must be caught by the independent audit."""

    def caught(self, broken, name, key, **kw):
        result = run_scenario(name, 6, broken, **kw)
        self.assertTrue(result["violations"], (broken, name))
        self.assertGreater(result[key], 0, (broken, name))

    def test_tip_equality_recovery(self):
        self.caught("equality", "lost_ack_then_external", "duplicates")

    def test_blind_resubmission(self):
        self.caught("blind", "kill_after_push", "duplicates")

    def test_no_head_ancestry_guard(self):
        self.caught("no_adopt", "kill_in_flight_applied_late", "duplicates")

    def test_skipped_dependency_check(self):
        self.caught("skip_dep", "dependency_change", "stale_publications")

    def test_trusting_a_refused_push(self):
        self.caught("trust_push", "push_429", "lost")

    def test_keeping_dead_git_locks(self):
        self.caught("keep_locks", "stale_git_lock", "lost", deadline=3.0)


if __name__ == "__main__":
    unittest.main()
