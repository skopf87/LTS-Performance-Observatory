"""Model inputs derived from the reference run only, and worlds for replay and experiments.

Nothing here is fitted to a landing rate. Each input is a resampled observation or an
explicit assumption; `derive` writes both, labelled, to calibration/model.json. The second
run (53168461729) supplies only its own outside pushes, hang periods and checked batches
when it is used as a holdout; every service time stays the reference run's.
"""

import argparse
import json
import math
import random
import statistics
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from .landing_sim import LANE, MERGER, Plan, Times, World, poisson

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/publisher/calibration"
REFERENCE, HOLDOUT = 53157679363, 53168461729
GMR_FETCH_SECONDS = 300  # upstream's default cut
RACES = ("fetch_first", "cannot_lock_ref")
LANDING = {"main_moved", "planned_again", "yield", "gap", "refused", "rest_read", "group_result"}


def load(run):
    d = json.loads((DATA / f"landing-{run}.json").read_text())
    shards = defaultdict(list)
    for job in d["jobs"]:
        for e in job["events"]:
            if not e["type"].startswith("site_"):
                shards[job["shard"]].append(e)
    for es in shards.values():
        es.sort(key=lambda e: e["t"])
    return dict(shards)


def pushes():
    return json.loads((DATA / "main-pushes.json").read_text())["pushes"]


def window(shards):
    """First checked batch to last landing event of the run."""
    ts = [e["t"] for es in shards.values() for e in es if e["type"] in LANDING or e["type"] == "checked"]
    return min(ts), max(ts)


def hang_periods(shards, rows, least=300):
    """Stretches of at least `least` s without any successful Git push to main by anyone,
    during which one of this run's pushes hung until its 150 s cut."""
    a, b = window(shards)
    ok = [a] + sorted(r["t"] for r in rows if r["kind"] == "push" and a <= r["t"] <= b) + [b]
    hung = [e["t"] - 150 for es in shards.values() for e in es if e["type"] == "refused" and e["class"] == "empty"]
    return [(x, y) for x, y in zip(ok, ok[1:]) if y - x >= least and any(x <= h < y for h in hung)]


def first_plans(shards, rows):
    """(at least, at most) seconds from the main a group was first planned on to the message that
    its chain was made again. The plan began while that commit was main's tip: after its push
    and before the next one. Time since the last check is no measure: another check ran in it."""
    rows = sorted(rows, key=lambda r: r["t"])
    at = {r["after"][:10]: i for i, r in enumerate(rows)}
    out = []
    for es in shards.values():
        fresh = False
        for e in es:
            if e["type"] == "checked":
                fresh = True
            elif e["type"] in LANDING:
                i = at.get(e.get("base"))
                if fresh and i is not None and i + 1 < len(rows):
                    out.append([round(e["t"] - rows[i + 1]["t"]), round(e["t"] - rows[i]["t"])])
                fresh = False
    return sorted(out)


def touch_per_member(shards):
    """p with mean(1 - (1 - p)^size) over all "main moved" messages equal to the observed share of
    groups planned again. An upper bound: one message may stand for several pushes."""
    sizes, hits, waiting = [], 0, []
    for es in shards.values():
        waiting = []
        for e in es:
            if e["type"] == "main_moved":
                waiting.append(e["touching"])
            elif e["type"] == "group_result":
                sizes += [max(1, e["size"])] * len(waiting)
                hits += sum(waiting)
                waiting = []
    low, high = 0.0, 1.0
    for _ in range(50):
        p = (low + high) / 2
        if sum(1 - (1 - p) ** n for n in sizes) < hits:
            low = p
        else:
            high = p
    return p


def plan_slope(shards, rows):
    """Seconds per member in first plans under 1,000 s: least squares, and its 95 % bootstrap interval."""
    import statistics as st

    pairs, rows = [], sorted(rows, key=lambda r: r["t"])
    at = {r["after"][:10]: i for i, r in enumerate(rows)}
    for es in shards.values():
        found, fresh = None, False
        for e in es:
            if e["type"] == "checked":
                fresh = True
            elif e["type"] in LANDING:
                i = at.get(e.get("base"))
                if fresh and i is not None and i + 1 < len(rows):
                    found = e["t"] - (rows[i]["t"] + rows[i + 1]["t"]) / 2
                fresh = False
                if e["type"] == "group_result":
                    if found is not None and found < 1000:
                        pairs.append((e["size"], found))
                    found = None
    rng, draws = random.Random(0), []
    fit = lambda ps: st.linear_regression(*zip(*ps)).slope
    while len(draws) < 2000:
        sample = rng.choices(pairs, k=len(pairs))
        if len({x for x, _ in sample}) > 1:
            draws.append(fit(sample))
    draws.sort()
    return dict(groups=len(pairs), sizes=sorted(x for x, _ in pairs), seconds_per_member=round(fit(pairs), 1), ci95=[round(draws[50], 1), round(draws[1949], 1)])


def lane_share(shards, rows, share):
    """Site lanes among all changes of main that were not our groups: API merges are never theirs."""
    a, b = window(shards)
    rows = [r for r in rows if a <= r["t"] <= b]
    own = [e["t"] for es in shards.values() for e in es if e["type"] == "group_result" and e["merged"]]
    mine = {min((r for r in rows if r["kind"] == "push"), key=lambda r: abs(r["t"] - t))["after"] for t in own}
    others = [r for r in rows if r["after"] not in mine]
    lanes = sum(1 if r["class"] == "site" else share if r["class"] is None else 0 for r in others if r["kind"] == "push")
    return lanes / len(others)


def derive(run=REFERENCE):
    shards, rows = load(run), pushes()
    a, b = window(shards)
    reread, took, notice, replan, work = [], [], [], [], []
    moved = replanned = 0
    for es in shards.values():
        for x, y in zip(es, es[1:]):
            d = y["t"] - x["t"]
            if x["type"] == "refused" and x["class"] in RACES and y["type"] == "main_moved":
                reread.append(round(max(1.0, d - 4), 1))  # less the 1-3 s pause and the look at main
            if x["type"] == "main_moved" and d <= 145:
                if (y["type"] == "group_result" and y["merged"]) or (y["type"] == "refused" and y["class"] == "cannot_lock_ref"):
                    took.append(round(d, 1))
                if y["type"] == "refused" and y["class"] == "fetch_first":
                    notice.append(round(d, 1))
            if x["type"] == "main_moved" and x["touching"]:
                replan.append(d)
            moved += x["type"] == "main_moved"
            replanned += x["type"] == "main_moved" and bool(x.get("touching"))
        landing, previous, since, spent, began = False, None, None, 0.0, None
        for e in es:
            if e["type"] in LANDING and not landing:
                landing, began = True, previous["t"] if previous else e["t"]
            if e["type"] == "group_result":
                landing = False
                spent += e["t"] - began
            if e["type"] == "checked":
                if since is not None:
                    work.append(round(max(1.0, e["t"] - since - spent)))
                since, spent = e["t"], 0.0
            previous = e
    jobs = json.loads((DATA / f"landing-{run}.json").read_text())["jobs"]
    active = accepted = 0
    for job in jobs:
        es = shards.get(job["shard"], [])
        began = next((e["t"] for e in es if e["type"] == "config"), None)
        if began is None:
            continue
        end, busy, start, previous = min(job["completed"], began + 200 * 60), 0.0, None, began
        for e in es:
            if e["type"] in LANDING and start is None:
                start = previous
            if e["type"] == "group_result":
                busy += max(0.0, min(e["t"], end) - min(start, end))
                start = None
            previous = e["t"]
        active += end - began - busy
        accepted += sum(e["type"] == "checked" for e in es)
    refused = [e for es in shards.values() for e in es if e["type"] == "refused"]
    landed = [e for es in shards.values() for e in es if e["type"] == "group_result" and e["merged"]]
    periods = hang_periods(shards, rows)
    outside = [e for e in refused + landed if not any(x <= e["t"] - (150 if e.get("class") == "empty" else 0) < y for x, y in periods)]
    hang_p = sum(e.get("class") == "empty" for e in outside) / len(outside)
    known = [r["class"] for r in rows if r["kind"] == "push" and r["class"] in ("site", "numbered", "other")]
    durations = []
    for es in shards.values():
        begun = {}
        for e in es:
            if e["type"] == "check_start":
                begun[e["pr"]] = e["t"]
            if e["type"] == "checked" and e["pr"] in begun:
                durations.append(e["t"] - begun[e["pr"]])
    plans = first_plans(shards, rows)
    usual = statistics.median(reread)
    return dict(
        run=run, window=[a, b],
        observed_resampled=dict(
            read=sorted(reread), push=sorted(took), notice=sorted(notice), work=sorted(work),
        ),
        reconstructed=dict(
            plan_bounds=plans, plan=[round(max(1.0, (x + y) / 2 - 2 * usual)) for x, y in plans], plan_slope=plan_slope(shards, rows),
            replan=sorted(round(max(1.0, d - usual), 1) for d in replan),
            hang_periods=[[round(x - a), round(y - a)] for x, y in periods], hang_share_outside=round(hang_p, 4),
            touch_share=round(replanned / moved, 4), touch_per_member=round(touch_per_member(shards), 4), 
            # Among Git pushes of a known kind, and among all outside changes, API merges included.
            lane_share_of_pushes=round(known.count("site") / len(known), 4), lane_share=round(lane_share(shards, rows, known.count("site") / len(known)), 4),
            write_refusal=round(sum(e["class"] in ("http_429", "http_5xx") for e in refused) / (len(refused) + len(landed)), 4),
        ),
        work_per_batch_s=round(active / accepted),
        check_median_s=round(statistics.median(durations)),
        assumed=dict(
            probe_s=2, handoff_s=2, lane_lag_s=11, read_refusal=0.0,
            notes=[
                "probe_s: one ls-remote; its duration is not logged",
                "handoff_s: storing one checked batch centrally; measured locally, network part unknown",
                "lane_lag_s: median of 24 outside [site] pushes, commit time to push time",
                "read: lost race to the next main_moved, all values. About 100-200 s: one refused read with its pause; over 1,000 s: a Git read that never answered",
                "read_refusal: refused reads are silent in the logs; they are inside `read` and `plan`, so the rate added in experiments comes on top",
                "plan: midpoint of plan_bounds less the two reads inside. Only groups during whose planning main moved are seen, which favours long plans; whether a central publisher would see the same is unknown",
                "replan: touching main_moved to the next message, less the usual read; an upper bound, since it may contain the next push",
                "push: read answered to push answered, landed or cannot-lock. notice: the same for fetch-first refusals",
            ],
        ),
    )


def stored():
    """The model file: everything from the reference run, plus one labelled sensitivity input."""
    return dict(derive(), sensitivity_only=dict(holdout_plan=derive(HOLDOUT)["reconstructed"]["plan"]))


def times(model, reads="rest", **change):
    """reads="git": as in the reference run. "rest": upstream's .github/lanes-main-rest is on, as in
    the holdout run and since: a read by Git is cut after 300 s and main is then read through REST."""
    o, r, a = model["observed_resampled"], model["reconstructed"], model["assumed"]
    usual = statistics.median(o["read"])
    read = tuple(min(x, GMR_FETCH_SECONDS + usual) for x in o["read"]) if reads == "rest" else tuple(o["read"])
    base = dict(read=read, push=tuple(o["push"]), notice=tuple(o["notice"]), plan_base=tuple(r["plan"]), replan=tuple(r["replan"]), probe=a["probe_s"], handoff=a["handoff_s"], lane_lag=a["lane_lag_s"])
    return Times(**{**base, **change})


def replay(run, seed, model, lanes="reactive"):
    """The run's own checked batches and everybody else's pushes at their real times.

    lanes="reactive": outside [site] pushes become claims that are ready 150 s (gap plus one
    attempt) before the real push and then land by the same rules as our groups, because the
    real lanes wait for the same gap. "fixed": they hit main at their recorded second.
    """
    shards, rows = load(run), pushes()
    a, b = window(shards)
    rng = random.Random(f"replay:{run}:{seed}")
    own = [e["t"] for es in shards.values() for e in es if e["type"] == "group_result" and e["merged"]]
    outside = []
    rows = [r for r in rows if a <= r["t"] <= b]
    mine = {min((r for r in rows if r["kind"] == "push"), key=lambda r: abs(r["t"] - t))["after"] for t in own}
    for r in rows:
        if r["after"] in mine:
            continue
        if r["kind"] == "pr_merge" or r["class"] in ("numbered", "other"):
            kind = MERGER
        elif r["class"] == "site":
            kind = LANE
        else:
            kind = LANE if rng.random() < model["reconstructed"]["lane_share_of_pushes"] else MERGER
        outside.append((r["t"] - a, kind))
    arrivals, seen = [], set()
    for m, es in shards.items():
        for e in es:
            if e["type"] == "checked" and e["pr"] not in seen:
                seen.add(e["pr"])
                arrivals.append((e["t"] - a, m, e["pr"]))
    hangs = tuple((x - a, y - a) for x, y in hang_periods(shards, rows))
    world = World(tuple(sorted(outside)), touch=model["reconstructed"]["touch_per_member"], hangs=hangs, write_hang=model["reconstructed"]["hang_share_outside"], write_refusal=model["reconstructed"]["write_refusal"])
    if lanes == "reactive":
        world = react(world, rng)
    # The loop ends 200 minutes after its start; 1,200 s later a refused read ends the landing at once.
    begin = {m: min((e["t"] for e in es if e["type"] == "config"), default=a) for m, es in shards.items()}
    ends = tuple(begin.get(m, a) + 200 * 60 + 1200 - a for m in range(14))
    # Where REST reads stand in for a refused Git read (holdout), there is no such refusal.
    return Plan(14, b - a, arrivals=tuple(sorted(arrivals)), deadlines=ends if run == REFERENCE else ()), world


def react(world, rng, count=7, ahead=150):
    claims = [[] for _ in range(count)]
    for t, kind in world.external:
        if kind == LANE:
            claims[rng.randrange(count)].append(max(0.0, t - ahead))
    return replace(world, external=tuple(e for e in world.external if e[1] != LANE), lanes=tuple(map(tuple, claims)))


def synthetic(seed, model, *, machines=14, horizon=4 * 3600, outside_gap=93.0, rate=None, hangs="periods", lanes="reactive", lane_share=None, **world):
    """Random world. rate: checked batches per hour in total; None: checkers always have work."""
    rng = lambda what: random.Random(f"{what}:{seed}")
    r, o = model["reconstructed"], rng("outside")
    share = r["lane_share"] if lane_share is None else lane_share
    outside = tuple(
        (t, LANE if o.random() < share else MERGER)
        for t in poisson(rng("outside-times"), outside_gap, horizon)
    ) if outside_gap else ()
    if hangs == "periods":  # same number and lengths per hour as the reference run, random places
        h, periods = rng("hangs"), []
        span = (model["window"][1] - model["window"][0])
        for start in range(0, math.ceil(horizon), math.ceil(span)):
            block = min(span, horizon - start)
            for x, y in r["hang_periods"]:
                if h.random() < min(1, block / span):
                    at = start + h.uniform(0, max(1, block - (y - x)))
                    periods.append((at, at + y - x))
        world = dict(hangs=tuple(sorted(periods)), write_hang=r["hang_share_outside"], write_refusal=r["write_refusal"]) | world
    w = World(outside, **{"touch": r["touch_per_member"], **world})
    if lanes == "reactive":
        w = react(w, rng("lanes"))
    if rate is not None:
        m = rng("machine")
        arrivals = tuple((t, m.randrange(machines), i) for i, t in enumerate(poisson(rng("arrivals"), 3600 / rate, horizon)))
        return Plan(machines, horizon, arrivals=arrivals), w
    # Gaps between accepted batches leave out start-up, empty passes and site claims. Stretch them
    # to the run's whole non-landing time per accepted batch, or the checkers would look too fast.
    work = model["observed_resampled"]["work"]
    stretch = model["work_per_batch_s"] / statistics.mean(work)
    checks = []
    for m in range(machines):
        g = rng(f"work-{m}")
        checks.append(tuple((g.choice(work) * stretch, True) for _ in range(int(horizon / statistics.mean(work) * 4) + 20)))
    return Plan(machines, horizon, checks=tuple(checks)), w


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the stored file instead of writing it")
    made = stored()
    path = DATA / "model.json"
    if parser.parse_args().check:
        raise SystemExit(0 if json.loads(path.read_text()) == json.loads(json.dumps(made)) else "model.json is stale")
    path.write_text(json.dumps(made, indent=1) + "\n")
    print(json.dumps(made["reconstructed"], indent=1))
