"""Arms and cases shared by the simulation and the real Git benchmark."""

from dataclasses import asdict, replace

from .landing_policy import Rules
from .landing_sim import LANE

UPSTREAM = Rules()

# The architecture is the only intended difference inside a pair; every other knob is named.
ARMS = {
    "distributed": ("distributed", dict(rules=UPSTREAM)),
    "distributed_keep": ("distributed", dict(rules=replace(UPSTREAM, keep=True))),
    "single_serial": ("single", dict(rules=UPSTREAM)),
    # Upstream's own group limits, planning beside the landing: no group larger than ever observed.
    "single_cap12": ("single", dict(rules=UPSTREAM, planners=4)),
    "single": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300), planners=4)),
    "single_all": ("single", dict(rules=replace(UPSTREAM, group_max=32, group_wait=300), planners=4, absorb=True)),
}


def bench_spec(plan, world, times, arm, seed, scale, recheck, case=""):
    """The simulation's inputs, turned into the input of publisher_bench.bench."""
    import random

    architecture, options = ARMS[arm] if isinstance(arm, str) else arm
    pick = random.Random(f"touch:{seed}")
    ids = [b for _, _, b in plan.arrivals]
    external = [(t, kind, pick.choice(ids) if touches and ids else None) for t, kind, touches in world.external if t < plan.horizon]
    lanes, n = [], 10_000_000
    for claims in world.lanes:
        lanes.append([(t, n + i) for i, t in enumerate(claims) if t < plan.horizon])
        n += 100_000
    rules = options["rules"]
    return architecture, dict(
        machines=plan.machines, horizon=plan.horizon, arrivals=[list(a) for a in plan.arrivals], external=external, lanes=lanes,
        world=dict(
            blackouts=world.blackouts, hangs=world.hangs, read_refusal=world.read_refusal, write_refusal=world.write_refusal,
            write_hang=world.write_hang, lost_answer=world.lost_answer, outage=world.outage,
        ),
        times=asdict(times), rules=asdict(rules), planners=options.get("planners", 0), scale=scale, seed=seed, recheck=recheck, case=case,
    )


__all__ = ["ARMS", "LANE", "UPSTREAM", "bench_spec"]
