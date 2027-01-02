import csv
import gzip
import json
import random
import subprocess
import sys
import unittest
from dataclasses import replace

from observatory import landing_model, landing_sim, publisher_campaign, publisher_experiments, publisher_page
from observatory.landing_policy import Rules, Tally, landing
from observatory.landing_sim import LANE, Plan, Times, View, World, simulate
from observatory.publisher_cases import ARMS, bench_spec
from observatory.publisher_bench import bench

FAST = Times(read=(5,), push=(20,), notice=(8,), plan_base=(60,), replan=(10,))


def arrivals(n, machines=3, gap=60):
    return tuple((gap * (i + 1), i % machines, i) for i in range(n))


class Policy(unittest.TestCase):
    def play(self, answers, rules=Rules(), views=None):
        """Drives one landing by hand; returns (result, tally, log of operations)."""
        t, log, tally = [0.0], [], Tally()
        gen = landing([1, 2], rules, random.Random(1), tally, lambda: t[0])
        answers, value = iter(answers), None
        while True:
            try:
                op = gen.send(value)
            except StopIteration as stop:
                return stop.value, tally, log
            log.append(op[0])
            value = None
            if op[0] == "sleep":
                t[0] += op[1]
            elif op[0] == "read":
                t[0] += 5
                value = views(t[0]) if views else View("x", None, None, False, False)
            elif op[0] == "push":
                value = next(answers)
            elif op[0] == "probe":
                value = False

    def test_twenty_attempts_then_given_up(self):
        ok, tally, _ = self.play(["race_internal"] * 50)
        self.assertFalse(ok)
        self.assertEqual((tally.pushes, tally.abandoned_groups), (20, 1))

    def test_waits_for_the_gap_are_not_attempts(self):
        ok, tally, log = self.play(["ok"], views=lambda now: View("x", 100.0, None, False, False))
        self.assertTrue(ok)
        self.assertEqual(tally.pushes, 1)
        self.assertGreater(tally.gap_wait, 200)  # until 150 s after that commit

    def test_a_late_push_is_found_by_ancestry(self):
        seen = []

        def views(now):
            seen.append(now)
            return View("x", None, None, False, len(seen) > 2)

        ok, tally, _ = self.play(["hang"], views=views)
        self.assertTrue(ok)
        self.assertEqual((tally.pushes, tally.landings), (1, 1))

    def test_refused_reads_end_with_the_budget(self):
        ok, tally, _ = self.play([], views=lambda now: None)
        self.assertFalse(ok)
        self.assertLessEqual(tally.reads, 20)


class Model(unittest.TestCase):
    def test_model_file_is_current(self):
        stored = json.loads((landing_model.DATA / "model.json").read_text())
        self.assertEqual(stored, json.loads(json.dumps(landing_model.stored())))

    def test_same_seed_same_world_for_both_arms(self):
        m = publisher_experiments.model()
        self.assertEqual(landing_model.synthetic(5, m, rate=22), landing_model.synthetic(5, m, rate=22))

    def test_every_batch_is_accounted_for(self):
        m = publisher_experiments.model()
        for rate in (22, 176, None):
            plan, world = landing_model.synthetic(3, m, rate=rate, outage=(7200, 7500), lost_answer=0.2)
            for arm, (architecture, options) in ARMS.items():
                with self.subTest(arm=arm, rate=rate):
                    r = simulate(architecture, plan, world, landing_model.times(m), 3, **options)
                    self.assertEqual(r["arrived"], r["published"] + r["pending"])
                    self.assertLessEqual(r["groups"], r["pushes"])
                    self.assertEqual(r["pushes"], r["groups"] + sum(r[k] for k in ("races_internal", "races_external", "hangs", "write_refusals")) + self.open(r))
                    if architecture == "single":
                        self.assertEqual((r["lost_checks"], r["races_internal"]), (0, 0))

    def open(self, r):
        left = r["pushes"] - r["groups"] - sum(r[k] for k in ("races_internal", "races_external", "hangs", "write_refusals"))
        self.assertIn(left, range(0, 15))  # unanswered when the time budget ended
        return left

    def test_a_crash_while_a_group_waits_loses_only_memory(self):
        plan = Plan(2, 6 * 3600, arrivals=((100.0, 0, 1), (4000.0, 1, 2), (9000.0, 0, 3)))
        world = World((), outage=(500, 800))
        r = simulate("distributed", plan, world, FAST, 1)
        self.assertEqual((r["published"], r["lost_checks"]), (3, 1))
        r = simulate("single", plan, world, FAST, 1, planners=2)
        self.assertEqual((r["published"], r["lost_checks"]), (3, 0))

    def test_a_group_given_up_by_the_publisher_is_planned_again_at_full_cost(self):
        slow = replace(FAST, plan_base=(1000,))
        plan = Plan(1, 6000, arrivals=((0.0, 0, 1), (0.0, 0, 2)))
        pushes = tuple((30.0 * i, "other") for i in range(1, 200))
        r = simulate("single", plan, World(pushes, touch=1.0), slow, 1, planners=1)
        self.assertEqual(r["published"], 0)
        self.assertIn(r["abandoned_groups"], range(2, 6))  # one full plan of 1,000 s before each

    def test_commits_keep_their_time_while_main_does_not_move(self):
        # The gap of everybody else counts from the commit, which upstream makes again only on a new main.
        clock = landing_sim.Clock()
        main = landing_sim.Main(clock, World(()), 1)
        main.add(LANE, 0.0, "other", "x")
        driver = landing_sim.Driver(clock, main, World(()), FAST, random.Random(1), "me")
        clock.spawn(driver.run([1], Rules(), Tally(), lambda members: None, None, 1))
        clock.run(1000)
        pushed, _, made, *_ = main.pushes[-1]
        self.assertEqual(made, 5)  # the end of the first read, not of the one after the gap
        self.assertGreater(pushed, 150)

    def test_an_unanswered_push_lasts_its_checks_and_the_full_limit(self):
        # Logs: 151-186 s, median 167 s. The 150 s of `timeout` hold for `git push` alone.
        clock = landing_sim.Clock()
        world = World((), hangs=((10, 20),))  # open when the push is sent (5 + 8 s), not when its checks begin
        main = landing_sim.Main(clock, world, 1)
        tally = Tally()
        clock.spawn(landing_sim.Driver(clock, main, world, FAST, random.Random(1), "me").run([1], Rules(), tally, lambda members: None, None, 0))
        clock.run(5 + 8 + 149)
        self.assertEqual((tally.pushes, tally.probes), (1, 0))
        clock.run(5 + 8 + 151)
        self.assertEqual((tally.hangs, tally.probes), (0, 1))

    def test_the_replay_keeps_each_runs_own_periods_without_answers(self):
        m = publisher_experiments.model()
        for run in (53157679363, 53168461729):
            _, world = landing_model.replay(run, 1, m)
            self.assertTrue(world.hangs and all(a < b for a, b in world.hangs))
            self.assertIs(world.touch_claims, False)

    def test_synthetic_worlds_hold_as_many_site_claims_as_were_observed(self):
        # Between the two runs' reconstructed 10.0 and 7.9 per hour and a tenth more; API merges are no lanes.
        m = publisher_experiments.model()
        claims = [len(c) for s in range(40) for c in landing_model.synthetic(s, m, rate=22, horizon=12 * 3600)[1].lanes]
        self.assertTrue(7.9 < sum(claims) / 40 / 12 < 11, sum(claims) / 40 / 12)

    def test_every_site_claim_lands_once_whoever_takes_it(self):
        claims = tuple((300.0 * i + 50 * k, 900.0 * i + 1700 + 50 * k) for k in range(3) for i in (1,))
        for name, (architecture, options) in ARMS.items():
            for plan in (Plan(3, 5 * 3600, arrivals=arrivals(9)), Plan(3, 5 * 3600, checks=(((300, True),) * 20,) * 3)):
                with self.subTest(arm=name, busy=bool(plan.checks)):
                    r = simulate(architecture, plan, World((), lanes=claims, outage=(1200, 1500)), FAST, 1, **options)
                    self.assertEqual(r["lane_landings"], 6)

    def test_claims_are_touched_only_when_asked(self):
        for claims, want in ((False, [1]), (True, [1, ("claim", 0, 5)])):
            clock = landing_sim.Clock()
            main = landing_sim.Main(clock, World(((1.0, LANE),), touch=1.0, touch_claims=claims), 1)
            clock.run(2)
            self.assertEqual(main.touched([1, ("claim", 0, 5)], 0, 1), want)

    def test_undisturbed_arms_publish_everything(self):
        plan = Plan(3, 4 * 3600, arrivals=arrivals(30))
        for architecture, options in ARMS.values():
            self.assertEqual(simulate(architecture, plan, World(()), FAST, 1, **options)["published"], 30)

    def test_single_checker_gives_the_publisher_no_collision_advantage(self):
        plan = Plan(1, 4 * 3600, arrivals=arrivals(30, 1))
        a = simulate("distributed", plan, World(()), FAST, 1)
        b = simulate("single", plan, World(()), replace(FAST, handoff=0), 1)
        self.assertEqual((a["published"], a["groups"], a["pushes"]), (b["published"], b["groups"], b["pushes"]))


class Results(unittest.TestCase):
    def test_page_figures_and_report_tables_match_the_stored_results(self):
        for path, body in publisher_page.outputs().items():
            with self.subTest(path=path.name):
                self.assertTrue(path.read_text() == body, "run python -m observatory.publisher_page")

    def test_stored_trials_are_what_the_code_gives(self):
        with gzip.open(publisher_experiments.OUT / "cases-trials.csv.gz", "rt", newline="") as f:
            rows = [r for i, r in enumerate(csv.DictReader(f)) if i % 4001 == 0]
        for row in rows:
            made = publisher_experiments.one((row["case"], row["arm"], int(row["seed"])))
            for k in ("published", "groups", "reads", "pushes", "restricted_wait"):
                self.assertAlmostEqual(float(row[k]), made[k], 2, (row["case"], row["arm"], row["seed"], k))


class RealGit(unittest.TestCase):
    """Small runs with real processes; the campaign itself runs in its own workflow."""

    def spec(self, arm, **world):
        external = tuple((100.0 * i + 40, LANE if i % 2 else "merger") for i in range(12))
        plan = Plan(3, 1500, arrivals=arrivals(12))
        rules = replace(ARMS[arm][1]["rules"], group_wait=120, gap=20, gap_idle=30, yield_cap=15)
        arm = (ARMS[arm][0], dict(ARMS[arm][1], rules=rules))
        return bench_spec(plan, World(external, touch=0.1, lanes=((200.0, 700.0),), **world), FAST, arm, 1, 100, 20)

    def test_both_architectures_publish_each_batch_once(self):
        for arm, world in (("distributed", dict(outage=(250, 500))), ("single", dict(outage=(500, 700), lost_answer=0.3)), ("single_all_split", dict(write_refusal=0.2, read_refusal=0.2)), ("distributed_split", {}), ("distributed_all", dict(outage=(250, 500)))):
            with self.subTest(arm=arm):
                r = bench(*self.spec(arm, **world))
                self.assertEqual([r[k] for k in publisher_campaign.SAFETY], [0, 0, 0, 0])
                self.assertGreater(r["published"], 0)
                self.assertEqual(r["arrived"], 12)
                self.assertLessEqual(r["lane_landings"], 2)
                if "all" in arm:
                    self.assertGreater(r["lane_landings"], 0)

    def test_the_group_wait_counts_from_the_check_as_in_the_model(self):
        # Batch 2 is checked while batch 1 lands (900 to about 1,530 s). It is due at 1,900 s and on main
        # at about 2,530 s. Counted from the end of that landing it would miss the time budget.
        plan, times = Plan(1, 2800, arrivals=((0.0, 0, 1), (1000.0, 0, 2))), replace(FAST, plan_base=(600,))
        architecture, options = ARMS["distributed"]
        self.assertEqual(simulate(architecture, plan, World(()), times, 1, **options)["published"], 2)
        self.assertEqual(bench(*bench_spec(plan, World(()), times, "distributed", 1, 200, 20))["published"], 2)

    def test_the_audit_sees_duplicates_and_stale_checks(self):
        """Negative control: the audit must fail on a history that breaks both rules."""
        import tempfile
        from pathlib import Path

        from observatory.publisher_bench import audit, git

        with tempfile.TemporaryDirectory() as root:
            r = Path(root) / "r.git"
            git(root, "init", "-q", "--bare", "-b", "main", str(r))
            env = dict(GIT_INDEX_FILE=str(Path(root) / "i"))
            blob = lambda text: git(r, "hash-object", "-w", "--stdin", body=text.encode())
            proof, old, new = blob("proof"), blob("1:0"), blob("1:1")

            def commit(dep, message, *parents):
                git(r, "update-index", "--add", "--cacheinfo", f"100644,{proof},proofs/p1", "--cacheinfo", f"100644,{dep},deps/d1", **env)
                return git(r, "commit-tree", git(r, "write-tree", **env), *(x for p in parents for x in ("-p", p)), "-m", message)

            base = commit(old, "[start] base @-9999 by lab")
            head = commit(old, "head 1", base)
            cfg = dict(root=root, remote=str(r), batches={"1": dict(head=head, proof=proof, dep=old)})
            good = commit(old, "[batch] 1 @5.0 by m0", base, head)
            git(r, "update-ref", "refs/heads/main", good)
            seen = audit(cfg)
            self.assertEqual((seen["duplicates"], seen["stale"]), (0, 0))
            git(r, "update-ref", "refs/heads/main", commit(new, "[batch] 1 @9.0 by m1", good, head))
            seen = audit(cfg)
            self.assertEqual((seen["duplicates"], seen["stale"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
