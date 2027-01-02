"""Landing behaviour of both architectures, written once and run by two drivers.

A landing is a generator that yields operations (sleep, read, plan, push, probe) and
receives their results. `landing_sim` executes them on an event clock,
`publisher_bench` executes the same generator with real Git processes. Neither driver
can therefore give one architecture a different retry rule.

The rules follow the upstream tools at commit 63d60e44 (tools/batch_pr.sh --land-group,
lines 623-800, and tools/batch_lib.sh gap_wait_for, merger_yield_for, git_wait), which
is the commit that run 53157679363 used:

* read main, plan the group, read main again, then merger's turn, push gap, push;
* waits for the turn and for the gap are not attempts; everything else is, 20 at most;
* a lost race is retried after 1-3 s, any other refusal after 5-20 s, a push is cut
  after 150 s, and main is looked at once after every failed push;
* a refused read waits 60-90 s, then 120-180 s, within a budget of 1,800 s;
* the gap (100 s while the merger is active, else 150 s) counts from the newest [batch]
  or [site] commit on main, whoever made it, so every waiting machine wakes at once.

The often quoted 91 s is not this gap. Upstream it is the earliest time at which the
merger reads main again after its own push (tools/merger_spacing.sh) and the lower
bound of its failed-push clock. No landing shard waits for it.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Rules:
    """Upstream limits. Values marked (run) were printed in the logs of both runs."""

    group_max: int = 12  # BATCH_GROUP_MAX (run)
    group_wait: float = 900  # BATCH_GROUP_WAIT (run)
    attempts: int = 20
    plans: int = 5  # BATCH_GROUP_PLANS default
    gap: float = 100  # .github/lanes-push-gap while the merger's newest group is under 600 s old
    gap_idle: float = 150  # BATCH_PUSH_GAP otherwise. Both confirmed from the logs, see landing_calibration
    yield_cap: float = 120  # BATCH_LAND_YIELD_CAP (run)
    yield_slice: float = 15  # BATCH_MERGER_SLICE default
    yield_for: float = 600  # BATCH_MERGER_YIELD default
    opening: float = 45  # BATCH_MERGER_OPEN default
    push_cut: float = 150
    read_budget: float = 1800  # BATCH_LAND_REFUSED_SECONDS (run)
    keep: bool = False  # a group that did not land keeps its checks (not upstream's default)
    split: bool = False  # only touched members leave a planned group; upstream plans the whole group again
    retry_after: float = 1200  # BATCH_RETRY_MINUTES: a batch left open is taken again


@dataclass
class Tally:
    reads: int = 0
    read_refusals: int = 0
    probes: int = 0
    pushes: int = 0
    races_internal: int = 0
    races_external: int = 0
    hangs: int = 0
    write_refusals: int = 0
    lost_answers: int = 0
    landings: int = 0
    abandoned_groups: int = 0
    plans: int = 0
    gap_wait: float = 0
    yield_wait: float = 0
    refused_wait: float = 0
    plan_time: float = 0
    busy: float = 0
    landed_sizes: list = field(default_factory=list)


def landing(members, rules, rng, tally, clock, planned=False):
    """Land one group. Returns True when it is on main, False when it was given up.

    `planned`: the group was planned before (a publisher that plans ahead); it is still made
    again when main touched what the plan read. `clock()` is the driver's time. Operations and their results:
      ("sleep", seconds)
      ("read",)        -> None when refused, "over" when refused past the job's deadline, else a view with .tip, .lane_at (newest
                          batch/site commit time), .merger_at, .touched (members whose plan no longer holds) and
                          .landed (an earlier push of this landing is in main's history)
      ("plan", members, again)  again: made before, on an older main
      ("push", view)   -> "ok" | "race_internal" | "race_external" | "hang" | "refused" | "lost"
      ("probe",)       -> True when our tip is on main
    """
    attempts = plans = refused_in_row = 0
    refused_wait = 0.0
    yield_from = None
    last_look = None
    seen_merger = None
    open_until = -1.0
    if planned:
        plans = 1
    while attempts < rules.attempts:
        attempts += 1
        look = clock()
        tally.reads += 1
        view = yield ("read",)
        if view == "over":  # refused after the loop's deadline: given up at once
            break
        if view is None:
            tally.read_refusals += 1
            refused_in_row += 1
            low = 60 if refused_in_row == 1 else 120
            pause = low + rng.random() * low / 2
            refused_wait += pause
            tally.refused_wait += pause
            if refused_wait > rules.read_budget:
                break
            yield ("sleep", pause)
            continue
        refused_in_row = 0
        if view.landed:  # upstream's group_took_late: by ancestry, others may have pushed since
            tally.landings += 1
            tally.landed_sizes.append(len(members))
            return True
        if planned and view.touched:
            if rules.split and len(view.touched) < len(members):
                members[:] = [b for b in members if b not in view.touched]  # the caller takes them back
            else:
                planned = False
        if not planned:
            plans += 1
            if plans > rules.plans:
                break
            tally.plans += 1
            started = clock()
            yield ("plan", members, plans > 1)
            tally.plan_time += clock() - started
            planned = True
            if plans == 1:
                attempts -= 1
            continue
        # The merger's turn: pushes only just after a new merger group was seen, or once
        # this landing has waited `yield_cap` in all.
        now = clock()
        if view.merger_at is not None and now - view.merger_at < rules.yield_for:
            if seen_merger != view.merger_at:
                fresh = last_look is not None and look - last_look <= rules.yield_slice + 30
                open_until = last_look + rules.opening if fresh and seen_merger is not None else -1.0
                seen_merger = view.merger_at
            last_look = look
            if yield_from is None and now >= open_until:
                yield_from = now
            if now >= open_until and now - yield_from < rules.yield_cap:  # wall time since the first yield
                yield ("sleep", rules.yield_slice)
                tally.yield_wait += clock() - now
                attempts -= 1
                continue
        last_look = look
        merging = view.merger_at is not None and clock() - view.merger_at < rules.yield_for
        gap = rules.gap if merging else rules.gap_idle
        wait = 0.0 if view.lane_at is None else min(gap, view.lane_at + gap - clock())
        if wait > 0:
            tally.gap_wait += wait
            attempts -= 1
            yield ("sleep", wait)
            continue
        tally.pushes += 1
        answer = yield ("push", view)
        if answer == "ok":
            tally.landings += 1
            tally.landed_sizes.append(len(members))
            return True
        if answer == "lost":
            tally.lost_answers += 1
        tally.reads += 1
        tally.probes += 1
        if (yield ("probe",)):
            tally.landings += 1
            tally.landed_sizes.append(len(members))
            return True
        if answer in ("race_internal", "race_external"):
            setattr(tally, "races_" + answer[5:], getattr(tally, "races_" + answer[5:]) + 1)
            yield ("sleep", 1 + 2 * rng.random())
        else:
            if answer == "hang":
                tally.hangs += 1
            elif answer == "refused":
                tally.write_refusals += 1
            yield ("sleep", 5 + 5 * (attempts % 4))
    tally.abandoned_groups += 1
    return False
