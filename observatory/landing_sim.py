"""Calibrated event-clock model of both landing architectures. Offline, no Git, no network.

Simulated seconds only. Policy code is shared with the real Git benchmark (landing_policy).
Exogenous inputs (other writers' pushes, periods in which GitHub answers no push, checked
batches or check durations) are drawn first and are identical for every architecture.
"""

import heapq
import itertools
import math
import random
import zlib
from collections import deque, namedtuple
from dataclasses import dataclass, replace

from .landing_policy import Rules, Tally, landing

View = namedtuple("View", "tip lane_at merger_at touched landed")
LANE, MERGER = "lane", "merger"


def touches(push, batch, p):
    """Did this push change something the plan of this batch read? One fixed draw per pair, the same
    for every architecture and for the real Git benchmark."""
    return zlib.crc32(f"{push}/{batch}".encode()) / 2**32 < p


def claim_home(lane, i, machines):
    """The shard that takes the i-th claim of a site lane when the shards land them too."""
    return (lane + 7 * i) % machines


class Clock:
    """Smallest useful process kernel: generators yield a delay or an Event."""

    def __init__(self):
        self.now, self.heap, self.ids = 0.0, [], itertools.count()

    def at(self, t, call, *args):
        heapq.heappush(self.heap, (t, next(self.ids), call, args))

    def spawn(self, gen):
        self.step(gen, None)

    def step(self, gen, value):
        try:
            want = gen.send(value)
        except StopIteration:
            return
        if isinstance(want, Event):
            want.waiting.append(gen)
        else:
            self.at(self.now + max(0.0, want), self.step, gen, None)

    def run(self, until):
        while self.heap and self.heap[0][0] <= until:
            self.now, _, call, args = heapq.heappop(self.heap)
            call(*args)
        self.now = until


class Event:
    def __init__(self, clock):
        self.clock, self.waiting = clock, []

    def fire(self):
        waiting, self.waiting = self.waiting, []
        for gen in waiting:
            self.clock.at(self.clock.now, self.clock.step, gen, None)


@dataclass(frozen=True)
class Times:
    """Service times in seconds. Lists are resampled observations, see calibration/model.json."""

    read: tuple  # a successful read of main
    push: tuple  # last read of main answered -> GitHub's answer to a push that got through
    notice: tuple  # the same, for a push refused because main had moved before it was sent
    plan_base: tuple  # first plan of a group, silent refused reads included
    replan: tuple  # the plan made again after main touched what it read
    plan_member: float = 0.0  # per member; no dependence on size was visible in the logs
    probe: float = 2.0
    handoff: float = 2.0  # one checked batch stored with the publisher
    lane_lag: float = 11.0  # an outside lane's commit is this much older than its push


@dataclass(frozen=True)
class World:
    external: tuple  # (time, kind) of every other writer's push, sorted
    touch: float = 0.0  # chance that one push touches what the plan of one batch read
    hangs: tuple = ()  # (start, end): GitHub answers no push
    read_refusal: float = 0.0
    write_refusal: float = 0.0
    write_hang: float = 0.0  # a push that hangs outside those periods
    blackouts: tuple = ()  # (start, end): every read and push refused
    lost_answer: float = 0.0
    outage: tuple = ()  # (start, end): the publisher, or shard 0, is down
    lanes: tuple = ()  # per outside site lane: times at which a claim is ready to land
    touch_claims: bool = False  # site claims too? Not observed; the Git benchmark's claims read nothing


class Main:
    def __init__(self, clock, world, seed):
        self.clock, self.seed, self.touch, self.claims = clock, seed, world.touch, world.touch_claims
        self.pushes = []  # (time, kind, commit time, writer, name)
        for i, (t, kind) in enumerate(world.external):
            clock.at(t, self.add, kind, t, "external", f"{seed}:x{i}")

    def add(self, kind, made, writer, name):
        self.pushes.append((self.clock.now, kind, made, writer, name))

    def touched(self, members, seen, upto):
        return [b for b in members if (self.claims or not isinstance(b, tuple)) and any(touches(p[4], b, self.touch) for p in self.pushes[seen:upto])]

    def newest(self, kind, upto):
        for i in range(upto - 1, max(-1, upto - 200), -1):
            if self.pushes[i][1] == kind:
                return self.pushes[i][2]
        return None


def inside(periods, t):
    return any(a <= t < b for a, b in periods)


class Driver:
    """Executes one landing generator on the event clock."""

    def __init__(self, clock, main, world, times, rng, name, deadline=None):
        self.clock, self.main, self.world, self.deadline = clock, main, world, deadline
        self.times, self.rng, self.name = times, rng, name

    def run(self, members, rules, tally, landed, crash_at=None, planned_at=None):
        """Returns True (on main), False (given up) or "crashed" (the machine died at crash_at)."""
        main, world, rng, times = self.main, self.world, self.rng, self.times
        began = self.clock.now
        seen, tip_made = planned_at, None
        on_main = False
        gen = landing(members, rules, rng, tally, lambda: self.clock.now, planned_at is not None)
        value = None
        while True:
            if crash_at is not None and began <= crash_at <= self.clock.now:
                return True if on_main else "crashed"  # a landed push is found by ancestry
            try:
                op = gen.send(value)
            except StopIteration as stop:
                return stop.value
            value = None
            if op[0] == "sleep":
                yield op[1]
            elif op[0] == "read":
                if inside(world.blackouts, self.clock.now) or rng.random() < world.read_refusal:
                    yield 1.0
                    continue
                n = len(main.pushes)  # Git's first answer names the tip; objects and rebase follow
                took = rng.choice(times.read)
                if self.deadline is not None and took > 60 and self.clock.now + 60 > self.deadline:
                    value = "over"  # over 60 s means that a refusal is inside
                    continue
                yield took
                touched = main.touched(members, seen, n) if seen is not None else []
                if n != seen or tip_made is None:  # group_rebase; on an unmoved main the commits keep their time
                    tip_made = self.clock.now
                seen = n
                value = View(n, main.newest(LANE, n), main.newest(MERGER, n), touched, on_main)
            elif op[0] == "plan":
                yield rng.choice(times.replan if op[2] else times.plan_base) + times.plan_member * len(members)
                tip_made = self.clock.now
            elif op[0] == "push":
                took = min(rng.choice(times.push), rules.push_cut)
                early = min(rng.choice(times.notice), took)
                sent = self.clock.now + early  # checks before the push, then the remote's ref list
                if inside(world.hangs, sent) or rng.random() < world.write_hang:
                    # The limit is on `git push` alone, the checks before it come on top. Logs: median 154 s from
                    # "main moved", 167 s from any previous event; this gives about 162 s.
                    yield early + rules.push_cut
                    value = "hang"
                    continue
                yield early
                if len(main.pushes) == op[1].tip:
                    yield took - early
                if inside(world.blackouts, sent) or rng.random() < world.write_refusal:
                    value = "refused"
                elif len(main.pushes) != op[1].tip:
                    other = {p[3] for p in main.pushes[op[1].tip:]}
                    value = "race_external" if any(str(w).startswith("external") for w in other) else "race_internal"
                else:
                    main.add(LANE, tip_made, self.name, f"{main.seed}:{members[0]}")
                    landed(members)
                    on_main = True
                    value = "lost" if rng.random() < world.lost_answer else "ok"
            elif op[0] == "probe":
                yield times.probe
                value = on_main


@dataclass(frozen=True)
class Plan:
    """What the checkers do. Either fixed arrivals or checkers that always have work."""

    machines: int
    horizon: float
    arrivals: tuple = ()  # (time, machine, batch id): the batch is checked at that time
    checks: tuple = ()  # per machine: ((duration, passed), ...), taken one after another
    stop_checking: float = math.inf
    deadlines: tuple = ()  # per machine: a read of main refused after this time ends its landing


def percentile(values, q):
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)] if values else None


def simulate(architecture, plan, world, times, seed=0, rules=Rules(), planners=0, recheck_s=90.0, absorb=False):
    """architecture: "distributed" or "single".

    planners (publisher only): 0 plans each group when its landing starts, as an upstream
    shard does, so planning blocks the only writer. n > 0 plans up to n groups beside the
    landing (the 14 shards together plan 14); pushes stay strictly one at a time.
    absorb: the site lanes do not land. They hand their claims to the publisher, or one by one to
    the shards, which put them into their groups.
    """
    clock = Clock()
    main = Main(clock, world, seed)
    tally = Tally()
    checked, checked_at, done, lost, rechecks = {}, {}, {}, 0, 0
    first_checked = {}
    blocked = [0.0] * plan.machines
    counter = itertools.count(1_000_000)
    lane_waits = []

    def landed(members):
        for b in members:
            if isinstance(b, tuple):
                lane_waits.append(clock.now - b[2])
                continue
            if b in done:
                raise AssertionError("published twice")
            done[b] = clock.now

    def accept(b):
        checked[b] = checked_at[b] = clock.now
        if isinstance(b, tuple):
            return
        first_checked.setdefault(b, clock.now)

    def rng_for(*key):
        return random.Random(":".join(map(str, (seed, *key))))

    crash_at, back_at = world.outage or (None, None)

    def down():
        return crash_at is not None and crash_at <= clock.now < back_at

    def forget(members, requeue):
        """A group given up without `keep`: its checks are gone and are made again."""
        nonlocal lost, rechecks
        lost += sum(not isinstance(b, tuple) for b in members)
        for b in members:
            del checked[b]
            rechecks += bool(requeue(b))

    if architecture == "distributed":
        rng = [rng_for("land", m) for m in range(plan.machines)]
        queues = [deque() for _ in range(plan.machines)]
        bells = [Event(clock) for _ in range(plan.machines)]
        inbox = [[] for _ in range(plan.machines)]

        def land(m, members):
            start = clock.now
            driver = Driver(clock, main, world, times, rng[m], m, plan.deadlines[m] if plan.deadlines else None)
            ok = yield from driver.run(members, rules, tally, landed, crash_at if m == 0 else None)
            tally.busy += clock.now - start
            blocked[m] += clock.now - start
            if m == 0 and crash_at is not None and start <= crash_at and clock.now < back_at and clock.now >= crash_at:
                yield back_at - clock.now
            return ok

        def lander(m):  # fixed arrivals: the queue is given, landing is one at a time per machine
            group = queues[m]
            while True:
                while not group:
                    yield bells[m]
                due = checked[group[0]] + rules.group_wait
                while len(group) < rules.group_max and clock.now < due:
                    clock.at(due, bells[m].fire)
                    yield bells[m]
                if m == 0 and down():
                    yield back_at - clock.now
                    continue
                if not group:  # emptied by a crash while it waited
                    continue
                members = [group.popleft() for _ in range(min(len(group), rules.group_max))]
                whole = list(members)
                ok = yield from land(m, members)
                if ok == "crashed":
                    members = whole
                group.extendleft(b for b in reversed(whole) if b not in members)
                if ok is True:
                    continue
                if rules.keep and ok is False:
                    group.extendleft(reversed(members))
                else:
                    forget(members, lambda b: again_later(m, b))

        def again_later(m, b):  # upstream's retry time counts from the start of the check
            clock.at(max(clock.now, checked_at[b] - recheck_s + rules.retry_after) + recheck_s, arrive, m, b)
            return True

        def crash():  # whatever shard 0 had checked and not landed was on its disk only
            waiting = list(queues[0])
            queues[0].clear()
            forget(waiting, lambda b: again_later(0, b))

        def arrive(m, b):
            accept(b)
            if plan.checks:  # a claim for a shard that is checking or landing: taken at its next look
                inbox[m].append(b)
                return
            queues[m].append(b)
            bells[m].fire()

        def shard(m):  # upstream's loop: check, and land in the same process once a group is due
            work = deque(plan.checks[m])
            retry, group, since = [], [], None
            took_by = {}

            def again(b):
                if isinstance(b, tuple):  # a claim waits with its lane, nothing is checked again
                    arrive(m, b)
                    return False
                heapq.heappush(retry, (max(clock.now, checked_at[b] - took_by[b] + rules.retry_after), b))
                return True

            crashed = False
            while clock.now < plan.stop_checking:
                if retry and retry[0][0] <= clock.now:
                    _, b = heapq.heappop(retry)
                    took, passed = took_by[b], True
                elif work:
                    took, passed = work.popleft()
                    b = next(counter)
                    took_by[b] = took
                else:
                    break
                began = clock.now
                yield took
                if m == 0 and not crashed and crash_at is not None and began <= crash_at < clock.now:
                    crashed = True  # unlanded checks were only on that machine's disk
                    forget(group, again)
                    group, since = [], None
                    work.appendleft((took, passed))
                    yield max(0.0, back_at - clock.now)
                    continue
                if passed:
                    accept(b)
                    group.append(b)
                    since = clock.now if since is None else since
                if inbox[m]:
                    since = min(checked[b] for b in inbox[m]) if since is None else since
                    group += inbox[m]
                    inbox[m] = []
                if group and (len(group) >= rules.group_max or clock.now - since >= rules.group_wait):
                    members, group, since = group, [], None
                    whole = list(members)
                    ok = yield from land(m, members)
                    group = [b for b in whole if b not in members]
                    since = clock.now if group else None
                    if ok is False and rules.keep:
                        group, since = whole, clock.now
                    elif ok is not True:
                        forget(members, again)
            if group:  # land_group last: a group given up now is checked again by a later run
                if (yield from land(m, group)) is not True and not rules.keep:
                    forget(group, lambda b: False)

        for m in range(plan.machines):
            clock.spawn(shard(m) if plan.checks else lander(m))
        if crash_at is not None and not plan.checks:
            clock.at(crash_at, crash)
    else:
        queue, bell = deque(), Event(clock)
        rng = rng_for("land", "publisher")
        ready, ready_bell = deque(), Event(clock)  # planned groups: (members, main version)

        def arrive(m, b):
            accept(b)
            queue.append(b)
            bell.fire()

        def due_group():
            while True:
                while not queue:
                    yield bell
                due = checked[queue[0]] + rules.group_wait
                while queue and len(queue) < rules.group_max and clock.now < due:
                    clock.at(due, bell.fire)
                    yield bell
                if queue:
                    return [queue.popleft() for _ in range(min(len(queue), rules.group_max))]

        def crash():  # plans were in memory, the queue was not
            while ready:
                queue.extendleft(reversed(ready.pop()[0]))

        if crash_at is not None:
            clock.at(crash_at, crash)

        def planner(k):
            draw = rng_for("plan", k)
            while True:
                if down():
                    yield back_at - clock.now
                members = yield from due_group()
                if down():
                    queue.extendleft(reversed(members))
                    continue
                began = clock.now
                version = len(main.pushes)
                tally.reads += 1
                yield draw.choice(times.read)
                yield draw.choice(times.plan_base) + times.plan_member * len(members)
                if crash_at is not None and began <= crash_at <= clock.now:
                    queue.extendleft(reversed(members))
                    bell.fire()
                    continue
                ready.append((members, version))
                ready_bell.fire()

        def publisher():
            driver = Driver(clock, main, world, times, rng, "publisher")
            while True:
                if down():
                    yield back_at - clock.now
                version = None
                if planners:
                    while not ready:
                        yield ready_bell
                    if down():
                        continue
                    members, version = ready.popleft()
                    while ready and len(members) + len(ready[0][0]) <= rules.group_max:
                        more, old = ready.popleft()
                        members, version = members + more, min(version, old)
                else:
                    members = yield from due_group()
                    if down():
                        queue.extendleft(reversed(members))
                        continue
                start, whole = clock.now, list(members)
                ok = yield from driver.run(members, rules, tally, landed, crash_at, version)
                tally.busy += clock.now - start
                if len(members) < len(whole):
                    queue.extendleft(b for b in reversed(whole) if b not in members)
                    bell.fire()
                if ok is not True:  # persistent: nothing is checked again, but the plan is made anew
                    queue.extendleft(reversed(members))
                    bell.fire()

        def shard(m):
            for took, passed in plan.checks[m]:
                if clock.now >= plan.stop_checking:
                    return
                yield took
                if passed:
                    b = next(counter)
                    blocked[m] += times.handoff
                    yield times.handoff
                    arrive(m, b)

        clock.spawn(publisher())
        for k in range(planners):
            clock.spawn(planner(k))
        if plan.checks:
            for m in range(plan.machines):
                clock.spawn(shard(m))
    # Outside site lanes react to main as our own writers do: same gap, same turn, same retries.
    lane_tally = Tally()

    def site_lane(k, claims):
        driver = Driver(clock, main, world, times, rng_for("lane", k), f"external-lane-{k}")
        for ready in claims:
            if ready > clock.now:
                yield ready - clock.now
            while True:
                if (yield from driver.run([("claim", k, ready)], rules, lane_tally, lambda ms: None, None, len(main.pushes))):
                    lane_waits.append(clock.now - ready)
                    break

    for k, claims in enumerate(world.lanes):
        if absorb:
            for i, t in enumerate(claims):
                clock.at(t + times.handoff, arrive, claim_home(k, i, plan.machines), ("claim", k, t))
        else:
            clock.spawn(site_lane(k, claims))
    for t, m, b in plan.arrivals:
        if architecture == "distributed":
            clock.at(t, arrive, m % plan.machines, b)
        else:
            clock.at(t + times.handoff, arrive, m, b)
            first_checked[b] = t
    clock.run(plan.horizon)
    h = plan.horizon
    waits = [done[b] - first_checked[b] for b in done]
    everything = [min(done.get(b, h), h) - t for b, t in first_checked.items() if t <= h]
    hours = h / 3600
    reads = tally.reads
    return dict(
        arrived=len(first_checked), published=len(done), pending=len(first_checked) - len(done),
        groups=tally.landings, groups_hour=tally.landings / hours, batches_hour=len(done) / hours,
        group_mean=len(done) / tally.landings if tally.landings else None,
        reads=reads, reads_per_batch=reads / len(done) if done else None,
        reads_per_landing=reads / tally.landings if tally.landings else None,
        pushes=tally.pushes, races_internal=tally.races_internal, races_external=tally.races_external,
        hangs=tally.hangs, write_refusals=tally.write_refusals, read_refusals=tally.read_refusals,
        abandoned_groups=tally.abandoned_groups, lost_checks=lost, rechecks=rechecks,
        wait_p50=percentile(waits, 0.5), wait_p95=percentile(waits, 0.95), wait_p99=percentile(waits, 0.99),
        restricted_wait=sum(everything) / len(everything) if everything else None,
        restricted_p95=percentile(everything, 0.95),
        landing_busy=tally.busy / (h * (plan.machines if architecture == "distributed" else 1)),
        checker_blocked=sum(blocked) / (h * plan.machines),
        lane_landings=len(lane_waits), lane_reads=lane_tally.reads, lane_pushes=lane_tally.pushes,
        lane_wait_p50=percentile(lane_waits, 0.5), lane_wait_p95=percentile(lane_waits, 0.95),
        queue_end=len(first_checked) - len(done),
        backlog_hourly=[sum(t <= 3600 * i for t in first_checked.values()) - sum(t <= 3600 * i for t in done.values()) for i in range(1, int(hours) + 1)],
        # Second half only, free of the empty start: does the backlog still grow, and how much gets through?
        queue_growth_hour=(sum(t > h / 2 for t in first_checked.values()) - sum(t > h / 2 for t in done.values())) / (hours / 2),
        late_batches_hour=sum(t > h / 2 for t in done.values()) / (hours / 2),
    )


def poisson(rng, gap, horizon):
    t, out = rng.expovariate(1 / gap), []
    while t < horizon:
        out.append(t)
        t += rng.expovariate(1 / gap)
    return out
