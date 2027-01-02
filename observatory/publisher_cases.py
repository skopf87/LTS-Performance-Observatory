"""Arms and cases shared by the simulation and the real Git benchmark."""

from dataclasses import asdict, replace

from .landing_policy import Rules
from .landing_sim import LANE, touches

UPSTREAM = Rules()

# The architecture is the only intended difference inside a pair; every other knob is named.
ARMS = {
    "distributed": ("distributed", dict(rules=UPSTREAM)),
    "distributed_keep": ("distributed", dict(rules=replace(UPSTREAM, keep=True))),
    "distributed_split": ("distributed", dict(rules=replace(UPSTREAM, keep=True, split=True))),
    # The control for everything a publisher gains by landing the site claims: the shards take them.
    "distributed_all": ("distributed", dict(rules=replace(UPSTREAM, keep=True), absorb=True)),
    "distributed_all_split": ("distributed", dict(rules=replace(UPSTREAM, keep=True, split=True), absorb=True)),
    "single_serial": ("single", dict(rules=UPSTREAM)),
    # Upstream's own group limits, planning beside the landing: no group larger than ever observed.
    "single_cap12": ("single", dict(rules=UPSTREAM, planners=4)),
    "single": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300), planners=4)),
    "single_split": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300, split=True), planners=4)),
    "single_all": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300), planners=4, absorb=True)),
    # Proposed for a pilot: as single_all, but a touched batch leaves the group instead of stopping it.
    "single_all_split": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300, split=True), planners=4, absorb=True)),
}


def same_machines(architecture, plan):
    """The publisher needs a machine of its own: with N in all, N - 1 are left for checking."""
    if architecture == "distributed":
        return plan
    if plan.machines < 2:
        raise ValueError("a separate publisher needs a second machine")
    n = plan.machines - 1
    return replace(plan, machines=n, arrivals=tuple((t, m % n, b) for t, m, b in plan.arrivals), checks=plan.checks[:n])


def bench_spec(plan, world, times, arm, seed, scale, recheck, case=""):
    """The simulation's inputs, turned into the input of publisher_bench.bench."""
    architecture, options = ARMS[arm] if isinstance(arm, str) else arm
    plan = same_machines(architecture, plan)
    external = [
        (t, kind, [b for at, _, b in plan.arrivals if at <= t and touches(f"{seed}:x{i}", b, world.touch)])
        for i, (t, kind) in enumerate(world.external) if t < plan.horizon
    ]
    lanes, n = [], 10_000_000
    for claims in world.lanes:
        lanes.append([(t, n + i) for i, t in enumerate(claims) if t < plan.horizon])
        n += 100_000
    rules = options["rules"]
    return architecture, dict(
        machines=plan.machines, horizon=plan.horizon, arrivals=[list(a) for a in plan.arrivals], external=external, lanes=lanes,
        world=dict(
            touch=world.touch, blackouts=world.blackouts, hangs=world.hangs, read_refusal=world.read_refusal, write_refusal=world.write_refusal,
            write_hang=world.write_hang, lost_answer=world.lost_answer, outage=world.outage,
        ),
        times=asdict(times), rules=asdict(rules), planners=options.get("planners", 0), absorb=options.get("absorb", False), scale=scale, seed=seed, recheck=recheck, case=case,
    )


__all__ = ["ARMS", "LANE", "UPSTREAM", "bench_spec", "same_machines"]
